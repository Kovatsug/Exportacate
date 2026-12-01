"""Unicidade do numero de documento de exportacao por organizacao e tipo.

Revision ID: c4d5e6f7a8b9
Revises: f3c8a1d27b40
Create Date: 2026-11-30

Objetivo
--------
O servico de documentos recusava (409) a criacao de um documento cujo
`(tipo, numero)` ja existisse, mas **nao havia constraint no banco**: a
verificacao e um `check-then-act` e, portanto, nao atomica. Duas
requisicoes simultaneas com o mesmo numero passavam ambas pela validacao e
gravavam **dois** documentos iguais — o que num documento de exportacao
(certificado fitossanitario, invoice, nota fiscal) quebra a
rastreabilidade e a auditoria.

Esta revision adiciona a constraint `UNIQUE (organizacao_id, tipo, numero)`,
que faz o banco recusar a duplicidade (409 pelo handler global de
`IntegrityError`) mesmo sob concorrencia.

Estrategia
----------
- PostgreSQL (e demais dialetos que suportam `ALTER TABLE ... ADD
  CONSTRAINT`): a constraint e adicionada diretamente.
- SQLite: nao suporta `ALTER TABLE ... ADD CONSTRAINT`; a tabela e
  **recriada** (`CREATE TABLE ..._novo` -> `INSERT ... SELECT` -> `DROP` ->
  `RENAME`), como nas demais migrations multi-tenant do projeto.

Antes de aplicar em producao, rode a verificacao de duplicatas (somente
leitura):

    SELECT organizacao_id, tipo, numero, COUNT(*)
    FROM documento_exportacao
    GROUP BY 1, 2, 3
    HAVING COUNT(*) > 1;

Se houver linhas, desambigue-as antes de aplicar a migration.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.sql.schema import SchemaItem

# revision identifiers, used by Alembic.
revision = "c4d5e6f7a8b9"
down_revision = "f3c8a1d27b40"
branch_labels = None
depends_on = None

NOME_TABELA = "documento_exportacao"
NOME_CONSTRAINT = "uq_documento_exportacao_organizacao_tipo_numero"


def _enum(nome: str, *valores: str) -> sa.Enum:
    """Enum persistido como VARCHAR (igual aos models: `native_enum=False`)."""
    return sa.Enum(*valores, name=nome, native_enum=False, validate_strings=True)


def _colunas() -> list[sa.Column]:
    """Colunas da tabela `documento_exportacao` (schema final)."""
    return [
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organizacao_id", sa.String(length=36), nullable=False),
        sa.Column(
            "tipo",
            _enum(
                "tipodocumentoexportacao",
                "CERTIFICADO_FITOSSANITARIO",
                "INVOICE",
                "NOTA_FISCAL",
            ),
            nullable=False,
        ),
        sa.Column("numero", sa.String(length=100), nullable=False),
        sa.Column("data_emissao", sa.Date(), nullable=False),
        sa.Column("data_validade", sa.Date(), nullable=True),
        sa.Column("arquivo_url", sa.String(length=500), nullable=True),
        sa.Column("embarque_id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def _constraints(com_unico: bool) -> list[SchemaItem]:
    """Constraints da tabela (com ou sem a unicidade do numero)."""
    constraints: list[SchemaItem] = [
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "tipo IN ('CERTIFICADO_FITOSSANITARIO', 'INVOICE', 'NOTA_FISCAL')",
            name="ck_documento_exportacao_tipo_enum",
        ),
        sa.ForeignKeyConstraint(
            ["embarque_id", "organizacao_id"],
            ["embarque.id", "embarque.organizacao_id"],
            name="fk_documento_exportacao_embarque_organizacao",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("id", "organizacao_id", name="uq_documento_exportacao_id_organizacao"),
    ]
    if com_unico:
        constraints.append(
            sa.UniqueConstraint("organizacao_id", "tipo", "numero", name=NOME_CONSTRAINT)
        )
    return constraints


def _indices() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Indices da tabela (iguais aos do schema final)."""
    return (
        ("ix_documento_embarque_tipo", ("embarque_id", "tipo")),
        ("ix_documento_exportacao_data_emissao", ("data_emissao",)),
        ("ix_documento_exportacao_embarque_id", ("embarque_id",)),
        ("ix_documento_exportacao_organizacao_id", ("organizacao_id",)),
        ("ix_documento_exportacao_tipo", ("tipo",)),
        ("ix_documento_numero_tipo", ("numero", "tipo")),
        ("ix_documento_organizacao_embarque", ("organizacao_id", "embarque_id")),
    )


def _alternar_fks_sqlite(ligar: bool) -> None:
    """Liga/desliga a verificacao de FKs do SQLite (afeta apenas a conexao)."""
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return
    bind.exec_driver_sql(f"PRAGMA foreign_keys={'ON' if ligar else 'OFF'}")
    if not ligar:
        return
    # O `PRAGMA foreign_keys` e ignorado enquanto houver uma transacao
    # aberta: a transacao e encerrada de forma explicita e o PRAGMA
    # reaplicado.
    if int(bind.exec_driver_sql("PRAGMA foreign_keys").scalar() or 0) == 0:
        if getattr(bind.connection, "in_transaction", False):
            bind.exec_driver_sql("COMMIT")
        bind.exec_driver_sql("PRAGMA foreign_keys=ON")


def _recriar(com_unico: bool) -> None:
    """Recria a tabela (necessario no SQLite), preservando os dados."""
    temporaria = f"{NOME_TABELA}_novo"
    op.create_table(temporaria, *_colunas(), *_constraints(com_unico))
    op.execute(
        f"INSERT INTO {temporaria} "
        "(id, organizacao_id, tipo, numero, data_emissao, data_validade, "
        "arquivo_url, embarque_id, created_at, updated_at) "
        f"SELECT id, organizacao_id, tipo, numero, data_emissao, data_validade, "
        f"arquivo_url, embarque_id, created_at, updated_at FROM {NOME_TABELA}"
    )
    op.drop_table(NOME_TABELA)
    op.rename_table(temporaria, NOME_TABELA)
    for nome, colunas in _indices():
        op.create_index(nome, NOME_TABELA, list(colunas), unique=False)


def upgrade() -> None:
    """Adiciona `UNIQUE (organizacao_id, tipo, numero)`."""
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        _alternar_fks_sqlite(False)
        try:
            _recriar(com_unico=True)
        finally:
            _alternar_fks_sqlite(True)
        return
    op.create_unique_constraint(NOME_CONSTRAINT, NOME_TABELA, ["organizacao_id", "tipo", "numero"])


def downgrade() -> None:
    """Remove a unicidade do numero de documento."""
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        _alternar_fks_sqlite(False)
        try:
            _recriar(com_unico=False)
        finally:
            _alternar_fks_sqlite(True)
        return
    op.drop_constraint(NOME_CONSTRAINT, NOME_TABELA, type_="unique")
