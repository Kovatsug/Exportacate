"""Integridade do banco: CHECKs, unicidade de pomar, indices e FKs RESTRICT

Revision ID: b7d3f9c21a04
Revises: 6625e26bd78c
Create Date: 2026-11-28

Objetivo
--------
Esta revision e ADITIVA: nao altera nem apaga migrations ja aplicadas. Ela
reforca as invariantes que a API ja valida na camada de servico, para que o
banco recuse dados invalidos mesmo quando a escrita vier de fora da API:

- CHECKs de positividade (areas, pesos, quantidades, valores) e de faixa
  (percentual de defeitos) e de dominio fechado (enums).
- UNIQUE em `pomar (fazenda_id, variedade)`: a API ja tratava esse par como
  chave natural e devolvia 409 CONFLICT; agora o banco tambem recusa duplicatas.
- FKs das tabelas de associacao passam de CASCADE para RESTRICT: o vinculo de
  rastreabilidade (lote -> embalagem, pedido -> embarque) nunca e apagado em
  silencio.
- Indices de apoio as consultas por `variedade` e pela chave estrangeira
  inversa das tabelas de associacao.

Nota sobre SQLite
-----------------
O SQLite nao suporta `ALTER TABLE ... ADD CONSTRAINT` nem remover FKs. Por
isso as restricoes das tabelas de entidade sao aplicadas em `batch_alter_table`
(reconstrucao automatica) e as duas tabelas de associacao sao reconstruidas
explicitamente, preservando os dados existentes.
"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "b7d3f9c21a04"
down_revision = "6625e26bd78c"
branch_labels = None
depends_on = None


# --------------------------------------------------------------------------
# Tabelas de entidade: CHECKs, UNIQUE e indices
# --------------------------------------------------------------------------
def upgrade() -> None:
    # Lotes: peso sempre positivo.
    with op.batch_alter_table("lote_colheita") as batch_op:
        batch_op.create_check_constraint(
            "ck_lote_colheita_quantidade_kg_positivo",
            "quantidade_kg > 0",
        )
    op.create_index("ix_lote_colheita_variedad", "lote_colheita", ["variedade"], unique=False)

    # Pomares: area positiva e uma unica pomar por variedade dentro da fazenda.
    with op.batch_alter_table("pomar") as batch_op:
        batch_op.create_check_constraint(
            "ck_pomar_area_hectares_positivo",
            "area_hectares > 0",
        )
        batch_op.create_unique_constraint(
            "uq_pomar_fazenda_variedad",
            ["fazenda_id", "variedade"],
        )
    op.create_index("ix_pomar_variedad", "pomar", ["variedade"], unique=False)

    # Inspecoes: percentual de defeitos na faixa [0, 100] e resultado fechado.
    with op.batch_alter_table("inspecao_qualidade") as batch_op:
        batch_op.create_check_constraint(
            "ck_inspecao_qualidade_percentual_defeitos_faixa",
            "percentual_defeitos >= 0 AND percentual_defeitos <= 100",
        )
        batch_op.create_check_constraint(
            "ck_inspecao_qualidade_resultado_enum",
            "resultado IN ('APROVADO', 'REPROVADO')",
        )

    # Enums: dominio fechado em todas as colunas de enumeracao.
    with op.batch_alter_table("funcionario") as batch_op:
        batch_op.create_check_constraint(
            "ck_funcionario_cargo_enum",
            "cargo IN ('INSPECTOR', 'RESPONSAVEL_EMBARQUE', 'OUTRO')",
        )

    with op.batch_alter_table("embalagem") as batch_op:
        batch_op.create_check_constraint(
            "ck_embalagem_tipo_enum",
            "tipo IN ('CAIXA', 'PALETE')",
        )
        batch_op.create_check_constraint(
            "ck_embalagem_peso_total_kg_nao_negativo",
            "peso_total_kg >= 0",
        )

    with op.batch_alter_table("embarque") as batch_op:
        batch_op.create_check_constraint(
            "ck_embarque_status_enum",
            "status IN ('PREPARACAO', 'EM_TRANSITO', 'ENTREGUE', 'CANCELADO')",
        )

    with op.batch_alter_table("documento_exportacao") as batch_op:
        batch_op.create_check_constraint(
            "ck_documento_exportacao_tipo_enum",
            "tipo IN ('CERTIFICADO_FITOSSANITARIO', 'INVOICE', 'NOTA_FISCAL')",
        )

    with op.batch_alter_table("pagamento") as batch_op:
        batch_op.create_check_constraint(
            "ck_pagamento_status_enum",
            "status IN ('PENDENTE', 'PAGO', 'ATRASADO')",
        )
        batch_op.create_check_constraint(
            "ck_pagamento_valor_positivo",
            "valor > 0",
        )

    with op.batch_alter_table("pedido") as batch_op:
        batch_op.create_check_constraint(
            "ck_pedido_quantidade_solicitada_kg_positivo",
            "quantidade_solicitada_kg > 0",
        )
        batch_op.create_check_constraint(
            "ck_pedido_preco_acordado_por_kg_positivo",
            "preco_acordado_por_kg > 0",
        )

    # Tabelas de associacao: FKs RESTRICT, CHECK de quantidade e indice inverso.
    _recriar_lote_embalagem(ondelete="RESTRICT", com_check=True)
    _recriar_embarque_pedido(ondelete="RESTRICT", com_check=True)
    op.create_index(
        "ix_lote_embalagem_embalagem_id",
        "lote_embalagem",
        ["embalagem_id"],
        unique=False,
    )
    op.create_index(
        "ix_embarque_pedido_pedido_id",
        "embarque_pedido",
        ["pedido_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_embarque_pedido_pedido_id", table_name="embarque_pedido")
    op.drop_index("ix_lote_embalagem_embalagem_id", table_name="lote_embalagem")

    # A reconstrucao remove os CHECKs e devolve as FKs para CASCADE.
    _recriar_lote_embalagem(ondelete="CASCADE", com_check=False)
    _recriar_embarque_pedido(ondelete="CASCADE", com_check=False)

    with op.batch_alter_table("pedido") as batch_op:
        batch_op.drop_constraint("ck_pedido_preco_acordado_por_kg_positivo", type_="check")
        batch_op.drop_constraint("ck_pedido_quantidade_solicitada_kg_positivo", type_="check")

    with op.batch_alter_table("pagamento") as batch_op:
        batch_op.drop_constraint("ck_pagamento_valor_positivo", type_="check")
        batch_op.drop_constraint("ck_pagamento_status_enum", type_="check")

    with op.batch_alter_table("documento_exportacao") as batch_op:
        batch_op.drop_constraint("ck_documento_exportacao_tipo_enum", type_="check")

    with op.batch_alter_table("embarque") as batch_op:
        batch_op.drop_constraint("ck_embarque_status_enum", type_="check")

    with op.batch_alter_table("embalagem") as batch_op:
        batch_op.drop_constraint("ck_embalagem_peso_total_kg_nao_negativo", type_="check")
        batch_op.drop_constraint("ck_embalagem_tipo_enum", type_="check")

    with op.batch_alter_table("funcionario") as batch_op:
        batch_op.drop_constraint("ck_funcionario_cargo_enum", type_="check")

    with op.batch_alter_table("inspecao_qualidade") as batch_op:
        batch_op.drop_constraint("ck_inspecao_qualidade_resultado_enum", type_="check")
        batch_op.drop_constraint(
            "ck_inspecao_qualidade_percentual_defeitos_faixa",
            type_="check",
        )

    op.drop_index("ix_pomar_variedad", table_name="pomar")
    with op.batch_alter_table("pomar") as batch_op:
        batch_op.drop_constraint("uq_pomar_fazenda_variedad", type_="unique")
        batch_op.drop_constraint("ck_pomar_area_hectares_positivo", type_="check")

    op.drop_index("ix_lote_colheita_variedad", table_name="lote_colheita")
    with op.batch_alter_table("lote_colheita") as batch_op:
        batch_op.drop_constraint(
            "ck_lote_colheita_quantidade_kg_positivo",
            type_="check",
        )


# --------------------------------------------------------------------------
# Reconstrucao das tabelas de associacao (necessaria no SQLite)
# --------------------------------------------------------------------------
def _liberar_indice(tabela: str, nome: str) -> None:
    """Libera o nome de uma constraint `UNIQUE` (necessario no PostgreSQL).

    No PostgreSQL, os nomes de **indice** — e, portanto, os das constraints
    `UNIQUE` — sao unicos por *schema*. O `CREATE TABLE <tabela>_novo` falha
    com `DuplicateTable` quando a tabela antiga (que sera descartada logo em
    seguida) ja tem um indice com o mesmo nome. A constraint e dropada (o
    indice que a sustenta vai junto); no SQLite os nomes sao livres (por
    tabela) e nada precisa ser liberado.
    """
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(sa.text(f'ALTER TABLE "{tabela}" DROP CONSTRAINT IF EXISTS "{nome}"'))


def _renomear_indice_pk(tabela: str) -> None:
    """Renomeia a chave primaria para `<tabela>_pkey` (PostgreSQL).

    O `RENAME TABLE` do PostgreSQL nao renomeia constraints nem indices: sem
    isto, a chave primaria ficaria com o nome da tabela temporaria
    (`<tabela>_novo_pkey`). O nome real e consultado em `pg_constraint`
    porque o PostgreSQL pode ter acrescido um sufixo numerico (o nome
    `<tabela>_pkey` da tabela antiga ainda estava em uso no momento do
    `CREATE TABLE`).
    """
    if op.get_bind().dialect.name != "postgresql":
        return
    nome = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT c.conname FROM pg_constraint c "
                "JOIN pg_class t ON t.oid = c.conrelid "
                "JOIN pg_namespace n ON n.oid = t.relnamespace "
                "WHERE n.nspname = current_schema() AND t.relname = :tabela "
                "AND c.contype = 'p'"
            ),
            {"tabela": tabela},
        )
        .scalar()
    )
    if nome and nome != f"{tabela}_pkey":
        op.execute(sa.text(f'ALTER TABLE "{tabela}" RENAME CONSTRAINT "{nome}" TO "{tabela}_pkey"'))


def _recriar_lote_embalagem(*, ondelete: str, com_check: bool) -> None:
    """Recria `lote_embalagem` preservando os dados e ajustando as FKs."""
    _liberar_indice("lote_embalagem", "uq_lote_embalagem")
    op.create_table(
        "lote_embalagem_novo",
        sa.Column("lote_id", sa.String(length=36), nullable=False),
        sa.Column("embalagem_id", sa.String(length=36), nullable=False),
        sa.Column(
            "quantidade_kg",
            sa.Numeric(12, 2),
            nullable=False,
            comment="Quantidade do lote nesta embalagem (em kg)",
        ),
        sa.ForeignKeyConstraint(
            ["lote_id"],
            ["lote_colheita.id"],
            name="fk_lote_embalagem_lote_id",
            ondelete=ondelete,
        ),
        sa.ForeignKeyConstraint(
            ["embalagem_id"],
            ["embalagem.id"],
            name="fk_lote_embalagem_embalagem_id",
            ondelete=ondelete,
        ),
        sa.PrimaryKeyConstraint("lote_id", "embalagem_id"),
        sa.UniqueConstraint("lote_id", "embalagem_id", name="uq_lote_embalagem"),
        *(
            [
                sa.CheckConstraint(
                    "quantidade_kg > 0",
                    name="ck_lote_embalagem_quantidade_kg_positivo",
                )
            ]
            if com_check
            else []
        ),
    )
    op.execute(
        "INSERT INTO lote_embalagem_novo (lote_id, embalagem_id, quantidade_kg) "
        "SELECT lote_id, embalagem_id, quantidade_kg FROM lote_embalagem"
    )
    op.drop_table("lote_embalagem")
    op.rename_table("lote_embalagem_novo", "lote_embalagem")
    _renomear_indice_pk("lote_embalagem")


def _recriar_embarque_pedido(*, ondelete: str, com_check: bool) -> None:
    """Recria `embarque_pedido` preservando os dados e ajustando as FKs."""
    _liberar_indice("embarque_pedido", "uq_embarque_pedido")
    op.create_table(
        "embarque_pedido_novo",
        sa.Column("embarque_id", sa.String(length=36), nullable=False),
        sa.Column("pedido_id", sa.String(length=36), nullable=False),
        sa.Column(
            "quantidade_atendida_kg",
            sa.Numeric(12, 2),
            nullable=False,
            comment="Quantidade do pedido atendida por este embarque (em kg)",
        ),
        sa.ForeignKeyConstraint(
            ["embarque_id"],
            ["embarque.id"],
            name="fk_embarque_pedido_embarque_id",
            ondelete=ondelete,
        ),
        sa.ForeignKeyConstraint(
            ["pedido_id"],
            ["pedido.id"],
            name="fk_embarque_pedido_pedido_id",
            ondelete=ondelete,
        ),
        sa.PrimaryKeyConstraint("embarque_id", "pedido_id"),
        sa.UniqueConstraint("embarque_id", "pedido_id", name="uq_embarque_pedido"),
        *(
            [
                sa.CheckConstraint(
                    "quantidade_atendida_kg > 0",
                    name="ck_embarque_pedido_quantidade_atendida_kg_positivo",
                )
            ]
            if com_check
            else []
        ),
    )
    op.execute(
        "INSERT INTO embarque_pedido_novo (embarque_id, pedido_id, quantidade_atendida_kg) "
        "SELECT embarque_id, pedido_id, quantidade_atendida_kg FROM embarque_pedido"
    )
    op.drop_table("embarque_pedido")
    op.rename_table("embarque_pedido_novo", "embarque_pedido")
    _renomear_indice_pk("embarque_pedido")
