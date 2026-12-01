"""Multi-tenancy e RBAC: organizacoes, papeis, usuarios e vinculos de acesso.

Revision ID: f3c8a1d27b40
Revises: b7d3f9c21a04
Create Date: 2026-11-29

Objetivo
--------
Esta revision transforma o schema legado (11 entidades de negocio sem tenant)
no schema multi-tenant com RBAC:

- cria as tabelas de identidade e tenancy (`organizacao`, `papel`, `usuario`,
  `usuario_organizacao`, `usuario_fazenda`, `usuario_plataforma`, `sessao`) e
  a nova entidade `inspecao_atribuicao`;
- faz o backfill: nasce uma organizacao "legado" que recebe todos os dados
  existentes e o catalogo de papeis do RBAC;
- recria as 13 tabelas de negocio (11 entidades + 2 tabelas associativas) com
  `organizacao_id`, unicidade por organizacao e FKs **compostas**
  `(pai_id, organizacao_id) -> pai(id, organizacao_id)`, que fazem o banco
  recusar vinculos entre organizacoes diferentes.

Estrategia
----------
O SQLite nao suporta `ALTER TABLE ... ADD CONSTRAINT` nem remover FKs; o
PostgreSQL, por outro lado, nao aceita `DROP TABLE` enquanto outra tabela
apontar para ela. Por isso a migration usa a estrategia portavel de
**recriar a tabela**: `CREATE TABLE <tabela>_novo` -> `INSERT ... SELECT` ->
`DROP TABLE <tabela>` -> `RENAME`. As constraints e os indices sao escritos
manualmente (nada de `reflect`), e no PostgreSQL as FKs simples do schema
legado sao removidas antes de qualquer `DROP TABLE`.

Ordem do `upgrade()`
--------------------
1. `PRAGMA foreign_keys=OFF` (somente SQLite).
2. Cria as tabelas de identidade (`organizacao`, `papel`, `usuario`,
   `usuario_organizacao`, `usuario_plataforma`, `sessao`) e seus indices.
3. Insere a organizacao legado e o catalogo de papeis.
4. Recria as 13 tabelas de negocio, dos pais para os filhos.
5. Cria `usuario_fazenda` e `inspecao_atribuicao` (dependem das FKs
   compostas de `fazenda`, `lote_colheita` e `inspecao_qualidade`, que so
   existem depois do passo 4).
6. Cria os indices finais das tabelas de negocio recriadas.
7. `PRAGMA foreign_keys=ON` (somente SQLite).
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "f3c8a1d27b40"
down_revision = "b7d3f9c21a04"
branch_labels = None
depends_on = None


# --------------------------------------------------------------------------
# Constantes do backfill
# --------------------------------------------------------------------------
#: Organizacao que recebe todos os dados legados (id deterministico).
ORGANIZACAO_LEGADO_ID = "00000000-0000-4000-8000-000000000001"
ORGANIZACAO_LEGADO_NOME = "Organização Legado"
ORGANIZACAO_LEGADO_SLUG = "organizacao-legado"

#: Literal SQL do id da organizacao legado (usado nos `INSERT ... SELECT`).
LITERAL_ORGANIZACAO_LEGADO = f"'{ORGANIZACAO_LEGADO_ID}'"

#: Catalogo de papeis do RBAC.
#:
#: Copiado de `app/auth/permissions.py::PAPEIS` (codigo, nome, nivel, escopo e
#: descricao). Os ids sao deterministicos para que a migration seja
#: reprodutivel: `00000000-0000-4000-8000-0000000000XX`, na ordem do dicionario
#: `PAPEIS` (11 a 17).
PAPEIS_CATALOGO: tuple[tuple[str, str, str, int, str, str], ...] = (
    (
        "00000000-0000-4000-8000-000000000011",
        "ADMIN_PLATAFORMA",
        "Administrador da plataforma",
        1,
        "PLATAFORMA",
        "Administracao global do SaaS: gerencia organizacoes clientes. "
        "Distinto do administrador de uma organizacao.",
    ),
    (
        "00000000-0000-4000-8000-000000000012",
        "ADMIN_ORGANIZACAO",
        "Administrador da organizacao",
        2,
        "ORGANIZACAO",
        "Gerencia usuarios, vinculos e recursos da propria organizacao. "
        "Nao acessa outras organizacoes nem pode se tornar admin da plataforma.",
    ),
    (
        "00000000-0000-4000-8000-000000000013",
        "GERENTE",
        "Gerente",
        2,
        "ORGANIZACAO",
        "Gerencia as operacoes autorizadas da organizacao, inclusive usuarios "
        "e fazendas, sem poder conceder privilegios superiores aos proprios.",
    ),
    (
        "00000000-0000-4000-8000-000000000014",
        "FUNCIONARIO",
        "Funcionario",
        2,
        "ORGANIZACAO",
        "Acesso de leitura aos dados da organizacao. O acesso a producao "
        "(fazendas, pomares, lotes e inspecoes) depende de vinculos de fazenda.",
    ),
    (
        "00000000-0000-4000-8000-000000000015",
        "GERENTE_FAZENDA",
        "Gerente da fazenda",
        3,
        "FAZENDA",
        "Gerencia a producao e as inspecoes das fazendas vinculadas.",
    ),
    (
        "00000000-0000-4000-8000-000000000016",
        "OPERADOR",
        "Operador",
        3,
        "FAZENDA",
        "Opera lotes e registra a producao das fazendas vinculadas.",
    ),
    (
        "00000000-0000-4000-8000-000000000017",
        "INSPETOR",
        "Inspetor",
        3,
        "FAZENDA",
        "Inspetor (inclusive terceirizado): registra inspecoes das fazendas "
        "vinculadas e conclui as atribuicoes recebidas.",
    ),
)

#: Ordem de recriacao das tabelas de negocio: sempre dos pais para os filhos,
#: para que as FKs compostas encontrem a UNIQUE `(id, organizacao_id)` ja
#: criada no pai.
ORDEM_TABELAS_NEGOCIO: tuple[str, ...] = (
    "fazenda",
    "cliente_importador",
    "funcionario",
    "pomar",
    "lote_colheita",
    "inspecao_qualidade",
    "embarque",
    "pedido",
    "embalagem",
    "documento_exportacao",
    "pagamento",
    "lote_embalagem",
    "embarque_pedido",
)

#: Nomes das FKs simples criadas pelo schema legado.
#:
#: A revision inicial (`6625e26bd78c`) criou as FKs sem nome explicito; no
#: PostgreSQL elas recebem o nome automatico `<tabela>_<coluna>_fkey`. As duas
#: tabelas associativas foram recriadas por `b7d3f9c21a04` com nomes
#: explicitos.
FKS_LEGADAS_POR_TABELA: dict[str, tuple[str, ...]] = {
    "cliente_importador": (),
    "fazenda": (),
    "funcionario": (),
    "pomar": ("pomar_fazenda_id_fkey",),
    "lote_colheita": ("lote_colheita_pomar_id_fkey",),
    "inspecao_qualidade": (
        "inspecao_qualidade_inspetor_id_fkey",
        "inspecao_qualidade_lote_id_fkey",
    ),
    "embalagem": ("embalagem_embarque_id_fkey",),
    "embarque": ("embarque_responsavel_id_fkey",),
    "documento_exportacao": ("documento_exportacao_embarque_id_fkey",),
    "pedido": ("pedido_cliente_id_fkey",),
    "pagamento": ("pagamento_pedido_id_fkey",),
    "lote_embalagem": (
        "fk_lote_embalagem_lote_id",
        "fk_lote_embalagem_embalagem_id",
    ),
    "embarque_pedido": (
        "fk_embarque_pedido_embarque_id",
        "fk_embarque_pedido_pedido_id",
    ),
}

#: Consulta que lista as FKs de uma tabela no PostgreSQL (rede de seguranca:
#: cobre qualquer constraint que nao esteja na lista de nomes conhecidos).
SQL_FKS_POSTGRES = sa.text(
    """
    SELECT con.conname
    FROM pg_constraint con
    WHERE con.conrelid = to_regclass(:tabela)
      AND con.contype = 'f'
    """
)


# --------------------------------------------------------------------------
# Helpers de DDL
# --------------------------------------------------------------------------
def _timestamps(legado: bool = False) -> list[sa.Column]:
    """Colunas de timestamp (`created_at` / `updated_at`)."""
    padrao = sa.text("(CURRENT_TIMESTAMP)") if legado else sa.func.now()
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=padrao, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=padrao, nullable=False),
    ]


def _enum(nome: str, *valores: str) -> sa.Enum:
    """Enum persistido como VARCHAR (igual aos models: `native_enum=False`)."""
    return sa.Enum(*valores, name=nome, native_enum=False, validate_strings=True)


def _liberar_indices(tabela: str, nomes: tuple[str, ...]) -> None:
    """Libera (no PostgreSQL) os nomes de constraint `UNIQUE` que serao recriados.

    No PostgreSQL, os nomes de **indice** — e, portanto, os das constraints
    `UNIQUE` — sao unicos por *schema*. O `CREATE TABLE <tabela>_novo` falha
    com `DuplicateTable` quando a tabela antiga (que sera descartada logo em
    seguida) ja tem um indice com o mesmo nome. No SQLite os nomes sao
    livres (por tabela) e nada precisa ser liberado.
    """
    if op.get_bind().dialect.name != "postgresql":
        return
    for nome in nomes:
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


def _recriar(spec: dict) -> None:
    """Recria uma tabela no schema final, preservando os dados existentes.

    `spec["copia"]` mapeia coluna de destino -> expressao SQL de origem (o
    nome da coluna antiga ou um literal).
    """
    nome = spec["nome"]
    temporaria = f"{nome}_novo"
    unicos = tuple(
        constraint.name
        for constraint in spec["constraints"]
        if isinstance(constraint, sa.UniqueConstraint) and constraint.name
    )
    _liberar_indices(nome, unicos)
    op.create_table(temporaria, *spec["colunas"], *spec["constraints"])
    destinos = ", ".join(spec["copia"].keys())
    origens = ", ".join(spec["copia"].values())
    op.execute(f"INSERT INTO {temporaria} ({destinos}) SELECT {origens} FROM {nome}")
    op.drop_table(nome)
    op.rename_table(temporaria, nome)
    _renomear_indice_pk(nome)


def _criar_indices(indices: tuple[tuple[str, tuple[str, ...], bool], ...], tabela: str) -> None:
    """Cria os indices de uma tabela recriada."""
    for nome, colunas, unico in indices:
        if isinstance(colunas, str):
            colunas = (colunas,)
        op.create_index(nome, tabela, list(colunas), unique=unico)


def _remover_fks_das_tabelas_de_negocio() -> None:
    """Remove as FKs das tabelas de negocio (necessario no PostgreSQL).

    Sem isso, `DROP TABLE` falharia: o PostgreSQL nao permite derrubar uma
    tabela referenciada por outra. No SQLite a operacao e dispensavel (e
    impossivel), porque o `PRAGMA foreign_keys=OFF` desliga a verificacao.
    """
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for tabela in ORDEM_TABELAS_NEGOCIO:
        for nome in FKS_LEGADAS_POR_TABELA.get(tabela, ()):
            op.execute(sa.text(f'ALTER TABLE "{tabela}" DROP CONSTRAINT IF EXISTS "{nome}"'))
        remanescentes = bind.execute(SQL_FKS_POSTGRES, {"tabela": tabela}).fetchall()
        for (nome,) in remanescentes:
            op.execute(sa.text(f'ALTER TABLE "{tabela}" DROP CONSTRAINT IF EXISTS "{nome}"'))


def _alternar_fks_sqlite(ligar: bool) -> None:
    """Liga/desliga a verificacao de FKs do SQLite (afeta apenas a conexao)."""
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return
    bind.exec_driver_sql(f"PRAGMA foreign_keys={'ON' if ligar else 'OFF'}")
    if not ligar:
        return
    # O `PRAGMA foreign_keys` e ignorado enquanto houver uma transacao
    # aberta. Como a migration insere dados (o driver pysqlite abre uma
    # transacao implicita no primeiro INSERT), o PRAGMA final so surte
    # efeito depois do COMMIT: por isso a transacao e encerrada de forma
    # explicita e o PRAGMA reaplicado.
    if int(bind.exec_driver_sql("PRAGMA foreign_keys").scalar() or 0) == 0:
        if getattr(bind.connection, "in_transaction", False):
            bind.exec_driver_sql("COMMIT")
        bind.exec_driver_sql("PRAGMA foreign_keys=ON")


# --------------------------------------------------------------------------
# Tabelas de identidade e tenancy (schema final)
# --------------------------------------------------------------------------
def _criar_tabelas_identidade() -> None:
    """Cria `organizacao`, `papel`, `usuario`, `usuario_organizacao`,
    `usuario_plataforma` e `sessao` com os indices do schema final."""
    op.create_table(
        "organizacao",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("nome", sa.String(length=150), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("documento", sa.String(length=20), nullable=True),
        sa.Column("ativo", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_organizacao_ativo_nome", "organizacao", ["ativo", "nome"], unique=False)
    op.create_index("ix_organizacao_documento", "organizacao", ["documento"], unique=False)
    op.create_index("ix_organizacao_slug", "organizacao", ["slug"], unique=True)

    op.create_table(
        "papel",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("codigo", sa.String(length=40), nullable=False),
        sa.Column("nome", sa.String(length=80), nullable=False),
        sa.Column("nivel", sa.Integer(), nullable=False),
        sa.Column("escopo", sa.String(length=20), nullable=False),
        sa.Column("descricao", sa.String(length=255), nullable=True),
        sa.Column("ativo", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_papel_codigo", "papel", ["codigo"], unique=True)
    op.create_index("ix_papel_nivel_escopo", "papel", ["nivel", "escopo"], unique=False)

    op.create_table(
        "usuario",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("nome", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=150), nullable=False),
        sa.Column("senha_hash", sa.String(length=255), nullable=False),
        sa.Column("ativo", sa.Boolean(), nullable=False),
        sa.Column("deve_trocar_senha", sa.Boolean(), nullable=False),
        sa.Column("ultimo_login_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("senha_alterada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("token_recuperacao_hash", sa.String(length=64), nullable=True),
        sa.Column("token_recuperacao_expira_em", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_usuario_ativo_nome", "usuario", ["ativo", "nome"], unique=False)
    op.create_index("ix_usuario_email", "usuario", ["email"], unique=True)
    op.create_index(
        "ix_usuario_token_recuperacao_hash",
        "usuario",
        ["token_recuperacao_hash"],
        unique=False,
    )

    op.create_table(
        "usuario_organizacao",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "usuario_id",
            sa.String(length=36),
            sa.ForeignKey("usuario.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "organizacao_id",
            sa.String(length=36),
            sa.ForeignKey("organizacao.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "papel_id",
            sa.String(length=36),
            sa.ForeignKey("papel.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("ativo", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("usuario_id", "organizacao_id", name="uq_usuario_organizacao"),
    )
    op.create_index(
        "ix_usuario_org_organizacao_papel",
        "usuario_organizacao",
        ["organizacao_id", "papel_id"],
        unique=False,
    )
    op.create_index(
        "ix_usuario_organizacao_usuario_id",
        "usuario_organizacao",
        ["usuario_id"],
        unique=False,
    )
    op.create_index(
        "ix_usuario_organizacao_organizacao_id",
        "usuario_organizacao",
        ["organizacao_id"],
        unique=False,
    )
    op.create_index(
        "ix_usuario_organizacao_papel_id",
        "usuario_organizacao",
        ["papel_id"],
        unique=False,
    )

    op.create_table(
        "usuario_plataforma",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "usuario_id",
            sa.String(length=36),
            sa.ForeignKey("usuario.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "papel_id",
            sa.String(length=36),
            sa.ForeignKey("papel.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("ativo", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_usuario_plataforma_ativo", "usuario_plataforma", ["ativo"], unique=False)
    op.create_index(
        "ix_usuario_plataforma_papel_id", "usuario_plataforma", ["papel_id"], unique=False
    )
    op.create_index(
        "ix_usuario_plataforma_usuario_id", "usuario_plataforma", ["usuario_id"], unique=True
    )

    op.create_table(
        "sessao",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "usuario_id",
            sa.String(length=36),
            sa.ForeignKey("usuario.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "organizacao_ativa_id",
            sa.String(length=36),
            sa.ForeignKey("organizacao.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("expira_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revogada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ultimo_uso_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sessao_expira_em", "sessao", ["expira_em"], unique=False)
    op.create_index(
        "ix_sessao_organizacao_ativa_id", "sessao", ["organizacao_ativa_id"], unique=False
    )
    op.create_index("ix_sessao_token_hash", "sessao", ["token_hash"], unique=True)
    op.create_index("ix_sessao_usuario_expira", "sessao", ["usuario_id", "expira_em"], unique=False)
    op.create_index("ix_sessao_usuario_id", "sessao", ["usuario_id"], unique=False)


def _criar_tabelas_vinculos() -> None:
    """Cria `usuario_fazenda` e `inspecao_atribuicao`.

    Ambas dependem das FKs compostas de `fazenda`, `lote_colheita` e
    `inspecao_qualidade`, que so existem depois da recriacao das tabelas de
    negocio.
    """
    op.create_table(
        "usuario_fazenda",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "usuario_id",
            sa.String(length=36),
            sa.ForeignKey("usuario.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "organizacao_id",
            sa.String(length=36),
            sa.ForeignKey("organizacao.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("fazenda_id", sa.String(length=36), nullable=False),
        sa.Column(
            "papel_id",
            sa.String(length=36),
            sa.ForeignKey("papel.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("ativo", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["fazenda_id", "organizacao_id"],
            ["fazenda.id", "fazenda.organizacao_id"],
            name="fk_usuario_fazenda_fazenda_organizacao",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("usuario_id", "fazenda_id", name="uq_usuario_fazenda"),
    )
    op.create_index(
        "ix_usuario_fazenda_fazenda_id", "usuario_fazenda", ["fazenda_id"], unique=False
    )
    op.create_index(
        "ix_usuario_fazenda_organizacao_fazenda",
        "usuario_fazenda",
        ["organizacao_id", "fazenda_id"],
        unique=False,
    )
    op.create_index(
        "ix_usuario_fazenda_organizacao_id",
        "usuario_fazenda",
        ["organizacao_id"],
        unique=False,
    )
    op.create_index("ix_usuario_fazenda_papel_id", "usuario_fazenda", ["papel_id"], unique=False)
    op.create_index(
        "ix_usuario_fazenda_usuario_id", "usuario_fazenda", ["usuario_id"], unique=False
    )

    op.create_table(
        "inspecao_atribuicao",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organizacao_id", sa.String(length=36), nullable=False),
        sa.Column("lote_id", sa.String(length=36), nullable=False),
        sa.Column(
            "responsavel_id",
            sa.String(length=36),
            sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "atribuida_por_id",
            sa.String(length=36),
            sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "status",
            _enum("statusatribuicao", "PENDENTE", "CONCLUIDA", "CANCELADA"),
            nullable=False,
        ),
        sa.Column("prazo", sa.Date(), nullable=True),
        sa.Column("conclusao_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("inspecao_id", sa.String(length=36), nullable=True),
        sa.Column("observacoes", sa.Text(), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["lote_id", "organizacao_id"],
            ["lote_colheita.id", "lote_colheita.organizacao_id"],
            name="fk_inspecao_atribuicao_lote_organizacao",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["inspecao_id", "organizacao_id"],
            ["inspecao_qualidade.id", "inspecao_qualidade.organizacao_id"],
            name="fk_inspecao_atribuicao_inspecao_organizacao",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "lote_id",
            "responsavel_id",
            name="uq_inspecao_atribuicao_lote_responsavel",
        ),
    )
    op.create_index(
        "ix_inspecao_atribuicao_atribuida_por_id",
        "inspecao_atribuicao",
        ["atribuida_por_id"],
        unique=False,
    )
    op.create_index(
        "ix_inspecao_atribuicao_inspecao_id",
        "inspecao_atribuicao",
        ["inspecao_id"],
        unique=True,
    )
    op.create_index(
        "ix_inspecao_atribuicao_lote_id", "inspecao_atribuicao", ["lote_id"], unique=False
    )
    op.create_index(
        "ix_inspecao_atribuicao_organizacao_id",
        "inspecao_atribuicao",
        ["organizacao_id"],
        unique=False,
    )
    op.create_index(
        "ix_inspecao_atribuicao_organizacao_status",
        "inspecao_atribuicao",
        ["organizacao_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_inspecao_atribuicao_responsavel_id",
        "inspecao_atribuicao",
        ["responsavel_id"],
        unique=False,
    )
    op.create_index(
        "ix_inspecao_atribuicao_responsavel_status",
        "inspecao_atribuicao",
        ["responsavel_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_inspecao_atribuicao_status", "inspecao_atribuicao", ["status"], unique=False
    )


# --------------------------------------------------------------------------
# Backfill: organizacao legado e catalogo de papeis
# --------------------------------------------------------------------------
def _inserir_organizacao_legado() -> None:
    """Insere a organizacao "legado" que recebe todos os dados existentes."""
    op.execute(
        sa.text(
            "INSERT INTO organizacao (id, nome, slug, documento, ativo, created_at, updated_at) "
            "VALUES (:id, :nome, :slug, NULL, :ativo, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP) "
            "ON CONFLICT DO NOTHING"
        ).bindparams(
            id=ORGANIZACAO_LEGADO_ID,
            nome=ORGANIZACAO_LEGADO_NOME,
            slug=ORGANIZACAO_LEGADO_SLUG,
            ativo=True,
        )
    )


def _inserir_catalogo_papeis() -> None:
    """Insere os 7 papeis do RBAC (idempotente)."""
    for id_papel, codigo, nome, nivel, escopo, descricao in PAPEIS_CATALOGO:
        op.execute(
            sa.text(
                "INSERT INTO papel (id, codigo, nome, nivel, escopo, descricao, ativo, "
                "created_at, updated_at) "
                "VALUES (:id, :codigo, :nome, :nivel, :escopo, :descricao, :ativo, "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP) "
                "ON CONFLICT DO NOTHING"
            ).bindparams(
                id=id_papel,
                codigo=codigo,
                nome=nome,
                nivel=nivel,
                escopo=escopo,
                descricao=descricao,
                ativo=True,
            )
        )


# --------------------------------------------------------------------------
# Schema final (multi-tenant) das tabelas de negocio
# --------------------------------------------------------------------------
def _spec_fazenda() -> dict:
    return {
        "nome": "fazenda",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column(
                "organizacao_id",
                sa.String(length=36),
                sa.ForeignKey("organizacao.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("nome", sa.String(length=150), nullable=False),
            sa.Column("localizacao", sa.String(length=255), nullable=False),
            sa.Column("produtor_responsavel", sa.String(length=150), nullable=False),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("id", "organizacao_id", name="uq_fazenda_id_organizacao"),
            sa.UniqueConstraint("organizacao_id", "nome", name="uq_fazenda_organizacao_nome"),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "nome": "nome",
            "localizacao": "localizacao",
            "produtor_responsavel": "produtor_responsavel",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_fazenda_organizacao_id", ("organizacao_id",), False),
            ("ix_fazenda_organizacao_nome", ("organizacao_id", "nome"), False),
        ),
    }


def _spec_cliente_importador() -> dict:
    return {
        "nome": "cliente_importador",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column(
                "organizacao_id",
                sa.String(length=36),
                sa.ForeignKey("organizacao.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("nome", sa.String(length=150), nullable=False),
            sa.Column("pais", sa.String(length=100), nullable=False),
            sa.Column("contato_nome", sa.String(length=150), nullable=True),
            sa.Column("contato_email", sa.String(length=150), nullable=True),
            sa.Column("contato_telefone", sa.String(length=30), nullable=True),
            sa.Column("endereco", sa.String(length=500), nullable=True),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "id", "organizacao_id", name="uq_cliente_importador_id_organizacao"
            ),
            sa.UniqueConstraint(
                "organizacao_id", "nome", name="uq_cliente_importador_organizacao_nome"
            ),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "nome": "nome",
            "pais": "pais",
            "contato_nome": "contato_nome",
            "contato_email": "contato_email",
            "contato_telefone": "contato_telefone",
            "endereco": "endereco",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_cliente_importador_nome", ("nome",), False),
            ("ix_cliente_importador_organizacao_id", ("organizacao_id",), False),
            ("ix_cliente_importador_pais", ("pais",), False),
            ("ix_cliente_organizacao_nome", ("organizacao_id", "nome"), False),
            ("ix_cliente_pais_nome", ("pais", "nome"), False),
        ),
    }


def _spec_funcionario() -> dict:
    return {
        "nome": "funcionario",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column(
                "organizacao_id",
                sa.String(length=36),
                sa.ForeignKey("organizacao.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("nome", sa.String(length=150), nullable=False),
            sa.Column(
                "cargo",
                _enum("cargofuncionario", "INSPECTOR", "RESPONSAVEL_EMBARQUE", "OUTRO"),
                nullable=False,
            ),
            sa.Column("email", sa.String(length=150), nullable=True),
            sa.Column("telefone", sa.String(length=30), nullable=True),
            sa.Column(
                "usuario_id",
                sa.String(length=36),
                sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint(
                "cargo IN ('INSPECTOR', 'RESPONSAVEL_EMBARQUE', 'OUTRO')",
                name="ck_funcionario_cargo_enum",
            ),
            sa.UniqueConstraint("id", "organizacao_id", name="uq_funcionario_id_organizacao"),
            sa.UniqueConstraint("organizacao_id", "email", name="uq_funcionario_organizacao_email"),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "nome": "nome",
            "cargo": "cargo",
            "email": "email",
            "telefone": "telefone",
            "usuario_id": "NULL",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_funcionario_cargo_nome", ("cargo", "nome"), False),
            ("ix_funcionario_email", ("email",), False),
            ("ix_funcionario_organizacao_cargo_nome", ("organizacao_id", "cargo", "nome"), False),
            ("ix_funcionario_organizacao_id", ("organizacao_id",), False),
            ("ix_funcionario_usuario_id", ("usuario_id",), True),
        ),
    }


def _spec_pomar() -> dict:
    return {
        "nome": "pomar",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column("variedade", sa.String(length=50), nullable=False),
            sa.Column("area_hectares", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("fazenda_id", sa.String(length=36), nullable=False),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint("area_hectares > 0", name="ck_pomar_area_hectares_positivo"),
            sa.ForeignKeyConstraint(
                ["fazenda_id", "organizacao_id"],
                ["fazenda.id", "fazenda.organizacao_id"],
                name="fk_pomar_fazenda_organizacao",
                ondelete="RESTRICT",
            ),
            sa.UniqueConstraint("id", "organizacao_id", name="uq_pomar_id_organizacao"),
            sa.UniqueConstraint("fazenda_id", "variedade", name="uq_pomar_fazenda_variedade"),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "variedade": "variedade",
            "area_hectares": "area_hectares",
            "fazenda_id": "fazenda_id",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_pomar_fazenda_id", ("fazenda_id",), False),
            ("ix_pomar_organizacao_fazenda", ("organizacao_id", "fazenda_id"), False),
            ("ix_pomar_organizacao_id", ("organizacao_id",), False),
            ("ix_pomar_variedade", ("variedade",), False),
        ),
    }


def _spec_lote_colheita() -> dict:
    return {
        "nome": "lote_colheita",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column("data_colheita", sa.Date(), nullable=False),
            sa.Column("quantidade_kg", sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column("variedade", sa.String(length=50), nullable=False),
            sa.Column("pomar_id", sa.String(length=36), nullable=False),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint("quantidade_kg > 0", name="ck_lote_colheita_quantidade_kg_positivo"),
            sa.ForeignKeyConstraint(
                ["pomar_id", "organizacao_id"],
                ["pomar.id", "pomar.organizacao_id"],
                name="fk_lote_colheita_pomar_organizacao",
                ondelete="RESTRICT",
            ),
            sa.UniqueConstraint("id", "organizacao_id", name="uq_lote_colheita_id_organizacao"),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "data_colheita": "data_colheita",
            "quantidade_kg": "quantidade_kg",
            "variedade": "variedade",
            "pomar_id": "pomar_id",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_lote_colheita_data_colheita", ("data_colheita",), False),
            ("ix_lote_colheita_organizacao_id", ("organizacao_id",), False),
            (
                "ix_lote_colheita_organizacao_pomar_data",
                ("organizacao_id", "pomar_id"),
                False,
            ),
            ("ix_lote_colheita_pomar_id", ("pomar_id",), False),
            ("ix_lote_colheita_variedade", ("variedade",), False),
            ("ix_lote_pomar_data", ("pomar_id", "data_colheita"), False),
        ),
    }


def _spec_inspecao_qualidade() -> dict:
    return {
        "nome": "inspecao_qualidade",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column("classificacao", sa.String(length=100), nullable=False),
            sa.Column("percentual_defeitos", sa.Numeric(precision=5, scale=2), nullable=False),
            sa.Column(
                "resultado",
                _enum("resultadoinspecao", "APROVADO", "REPROVADO"),
                nullable=False,
            ),
            sa.Column("observacoes", sa.Text(), nullable=True),
            sa.Column("data_inspecao", sa.Date(), nullable=False),
            sa.Column("lote_id", sa.String(length=36), nullable=False),
            sa.Column("inspetor_id", sa.String(length=36), nullable=False),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint(
                "percentual_defeitos >= 0 AND percentual_defeitos <= 100",
                name="ck_inspecao_qualidade_percentual_defeitos_faixa",
            ),
            sa.CheckConstraint(
                "resultado IN ('APROVADO', 'REPROVADO')",
                name="ck_inspecao_qualidade_resultado_enum",
            ),
            sa.ForeignKeyConstraint(
                ["lote_id", "organizacao_id"],
                ["lote_colheita.id", "lote_colheita.organizacao_id"],
                name="fk_inspecao_qualidade_lote_organizacao",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["inspetor_id", "organizacao_id"],
                ["funcionario.id", "funcionario.organizacao_id"],
                name="fk_inspecao_qualidade_inspetor_organizacao",
                ondelete="RESTRICT",
            ),
            sa.UniqueConstraint(
                "id", "organizacao_id", name="uq_inspecao_qualidade_id_organizacao"
            ),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "classificacao": "classificacao",
            "percentual_defeitos": "percentual_defeitos",
            "resultado": "resultado",
            "observacoes": "observacoes",
            "data_inspecao": "data_inspecao",
            "lote_id": "lote_id",
            "inspetor_id": "inspetor_id",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_inspecao_lote_data", ("lote_id", "data_inspecao"), False),
            (
                "ix_inspecao_organizacao_lote_data",
                ("organizacao_id", "lote_id", "data_inspecao"),
                False,
            ),
            ("ix_inspecao_qualidade_data_inspecao", ("data_inspecao",), False),
            ("ix_inspecao_qualidade_inspetor_id", ("inspetor_id",), False),
            ("ix_inspecao_qualidade_lote_id", ("lote_id",), False),
            ("ix_inspecao_qualidade_organizacao_id", ("organizacao_id",), False),
            ("ix_inspecao_resultado_data", ("resultado", "data_inspecao"), False),
        ),
    }


def _spec_embarque() -> dict:
    return {
        "nome": "embarque",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column("data_saida", sa.Date(), nullable=False),
            sa.Column("data_prevista_chegada", sa.Date(), nullable=True),
            sa.Column("transportadora", sa.String(length=150), nullable=False),
            sa.Column("navio_rota", sa.String(length=150), nullable=True),
            sa.Column(
                "status",
                _enum(
                    "statusembarque",
                    "PREPARACAO",
                    "EM_TRANSITO",
                    "ENTREGUE",
                    "CANCELADO",
                ),
                nullable=False,
            ),
            sa.Column("observacoes", sa.Text(), nullable=True),
            sa.Column("responsavel_id", sa.String(length=36), nullable=False),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint(
                "status IN ('PREPARACAO', 'EM_TRANSITO', 'ENTREGUE', 'CANCELADO')",
                name="ck_embarque_status_enum",
            ),
            sa.ForeignKeyConstraint(
                ["responsavel_id", "organizacao_id"],
                ["funcionario.id", "funcionario.organizacao_id"],
                name="fk_embarque_responsavel_organizacao",
                ondelete="RESTRICT",
            ),
            sa.UniqueConstraint("id", "organizacao_id", name="uq_embarque_id_organizacao"),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "data_saida": "data_saida",
            "data_prevista_chegada": "data_prevista_chegada",
            "transportadora": "transportadora",
            "navio_rota": "navio_rota",
            "status": "status",
            "observacoes": "observacoes",
            "responsavel_id": "responsavel_id",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_embarque_data_saida", ("data_saida",), False),
            ("ix_embarque_organizacao_id", ("organizacao_id",), False),
            (
                "ix_embarque_organizacao_status_data",
                ("organizacao_id", "status", "data_saida"),
                False,
            ),
            ("ix_embarque_responsavel_data", ("responsavel_id", "data_saida"), False),
            ("ix_embarque_responsavel_id", ("responsavel_id",), False),
            ("ix_embarque_status", ("status",), False),
            ("ix_embarque_status_data", ("status", "data_saida"), False),
        ),
    }


def _spec_pedido() -> dict:
    return {
        "nome": "pedido",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column(
                "quantidade_solicitada_kg", sa.Numeric(precision=12, scale=2), nullable=False
            ),
            sa.Column(
                "preco_acordado_por_kg",
                sa.Numeric(precision=10, scale=4),
                nullable=False,
                comment="Preço em USD por kg",
            ),
            sa.Column("prazo_entrega", sa.Date(), nullable=False),
            sa.Column("cliente_id", sa.String(length=36), nullable=False),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint(
                "quantidade_solicitada_kg > 0",
                name="ck_pedido_quantidade_solicitada_kg_positivo",
            ),
            sa.CheckConstraint(
                "preco_acordado_por_kg > 0",
                name="ck_pedido_preco_acordado_por_kg_positivo",
            ),
            sa.ForeignKeyConstraint(
                ["cliente_id", "organizacao_id"],
                ["cliente_importador.id", "cliente_importador.organizacao_id"],
                name="fk_pedido_cliente_organizacao",
                ondelete="RESTRICT",
            ),
            sa.UniqueConstraint("id", "organizacao_id", name="uq_pedido_id_organizacao"),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "quantidade_solicitada_kg": "quantidade_solicitada_kg",
            "preco_acordado_por_kg": "preco_acordado_por_kg",
            "prazo_entrega": "prazo_entrega",
            "cliente_id": "cliente_id",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_pedido_cliente_id", ("cliente_id",), False),
            ("ix_pedido_cliente_prazo", ("cliente_id", "prazo_entrega"), False),
            (
                "ix_pedido_organizacao_cliente_prazo",
                ("organizacao_id", "cliente_id", "prazo_entrega"),
                False,
            ),
            ("ix_pedido_organizacao_id", ("organizacao_id",), False),
            ("ix_pedido_prazo_entrega", ("prazo_entrega",), False),
        ),
    }


def _spec_embalagem() -> dict:
    return {
        "nome": "embalagem",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column("tipo", _enum("tipoembalagem", "CAIXA", "PALETE"), nullable=False),
            sa.Column("peso_total_kg", sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column(
                "quantidade_unidades",
                sa.Integer(),
                nullable=True,
                comment="Número de caixas no palete (apenas para tipo PALETE)",
            ),
            sa.Column("embarque_id", sa.String(length=36), nullable=False),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint("tipo IN ('CAIXA', 'PALETE')", name="ck_embalagem_tipo_enum"),
            sa.CheckConstraint(
                "peso_total_kg >= 0", name="ck_embalagem_peso_total_kg_nao_negativo"
            ),
            sa.ForeignKeyConstraint(
                ["embarque_id", "organizacao_id"],
                ["embarque.id", "embarque.organizacao_id"],
                name="fk_embalagem_embarque_organizacao",
                ondelete="RESTRICT",
            ),
            sa.UniqueConstraint("id", "organizacao_id", name="uq_embalagem_id_organizacao"),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "tipo": "tipo",
            "peso_total_kg": "peso_total_kg",
            "quantidade_unidades": "quantidade_unidades",
            "embarque_id": "embarque_id",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_embalagem_embarque_id", ("embarque_id",), False),
            ("ix_embalagem_embarque_tipo", ("embarque_id", "tipo"), False),
            ("ix_embalagem_organizacao_embarque", ("organizacao_id", "embarque_id"), False),
            ("ix_embalagem_organizacao_id", ("organizacao_id",), False),
        ),
    }


def _spec_documento_exportacao() -> dict:
    return {
        "nome": "documento_exportacao",
        "colunas": [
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
            *_timestamps(),
        ],
        "constraints": [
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
            sa.UniqueConstraint(
                "id", "organizacao_id", name="uq_documento_exportacao_id_organizacao"
            ),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "tipo": "tipo",
            "numero": "numero",
            "data_emissao": "data_emissao",
            "data_validade": "data_validade",
            "arquivo_url": "arquivo_url",
            "embarque_id": "embarque_id",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_documento_embarque_tipo", ("embarque_id", "tipo"), False),
            ("ix_documento_exportacao_data_emissao", ("data_emissao",), False),
            ("ix_documento_exportacao_embarque_id", ("embarque_id",), False),
            ("ix_documento_exportacao_organizacao_id", ("organizacao_id",), False),
            ("ix_documento_exportacao_tipo", ("tipo",), False),
            ("ix_documento_numero_tipo", ("numero", "tipo"), False),
            ("ix_documento_organizacao_embarque", ("organizacao_id", "embarque_id"), False),
        ),
    }


def _spec_pagamento() -> dict:
    return {
        "nome": "pagamento",
        "colunas": [
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column("valor", sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column("data_pagamento", sa.Date(), nullable=True),
            sa.Column("data_vencimento", sa.Date(), nullable=False),
            sa.Column(
                "status",
                _enum("statuspagamento", "PENDENTE", "PAGO", "ATRASADO"),
                nullable=False,
            ),
            sa.Column("forma_pagamento", sa.String(length=100), nullable=True),
            sa.Column("observacoes", sa.String(length=500), nullable=True),
            sa.Column("pedido_id", sa.String(length=36), nullable=False),
            *_timestamps(),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint(
                "status IN ('PENDENTE', 'PAGO', 'ATRASADO')",
                name="ck_pagamento_status_enum",
            ),
            sa.CheckConstraint("valor > 0", name="ck_pagamento_valor_positivo"),
            sa.ForeignKeyConstraint(
                ["pedido_id", "organizacao_id"],
                ["pedido.id", "pedido.organizacao_id"],
                name="fk_pagamento_pedido_organizacao",
                ondelete="RESTRICT",
            ),
            sa.UniqueConstraint("id", "organizacao_id", name="uq_pagamento_id_organizacao"),
        ],
        "copia": {
            "id": "id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "valor": "valor",
            "data_pagamento": "data_pagamento",
            "data_vencimento": "data_vencimento",
            "status": "status",
            "forma_pagamento": "forma_pagamento",
            "observacoes": "observacoes",
            "pedido_id": "pedido_id",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        "indices": (
            ("ix_pagamento_data_vencimento", ("data_vencimento",), False),
            ("ix_pagamento_organizacao_id", ("organizacao_id",), False),
            (
                "ix_pagamento_organizacao_status_vencimento",
                ("organizacao_id", "status", "data_vencimento"),
                False,
            ),
            ("ix_pagamento_pedido_id", ("pedido_id",), True),
            ("ix_pagamento_status", ("status",), False),
            ("ix_pagamento_status_vencimento", ("status", "data_vencimento"), False),
        ),
    }


def _spec_lote_embalagem() -> dict:
    return {
        "nome": "lote_embalagem",
        "colunas": [
            sa.Column("lote_id", sa.String(length=36), nullable=False),
            sa.Column("embalagem_id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column(
                "quantidade_kg",
                sa.Numeric(precision=12, scale=2),
                nullable=False,
                comment="Quantidade do lote nesta embalagem (em kg)",
            ),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("lote_id", "embalagem_id"),
            sa.ForeignKeyConstraint(
                ["lote_id", "organizacao_id"],
                ["lote_colheita.id", "lote_colheita.organizacao_id"],
                name="fk_lote_embalagem_lote_organizacao",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["embalagem_id", "organizacao_id"],
                ["embalagem.id", "embalagem.organizacao_id"],
                name="fk_lote_embalagem_embalagem_organizacao",
                ondelete="RESTRICT",
            ),
            # Sem `UniqueConstraint` sobre (lote_id, embalagem_id): a PRIMARY KEY
            # ja garante a unicidade e, no PostgreSQL, `CREATE TABLE` com as
            # duas materializa um unico indice — o que geraria drift entre os
            # models e o schema (constraint ausente) e conflito de nome.
            sa.CheckConstraint(
                "quantidade_kg > 0", name="ck_lote_embalagem_quantidade_kg_positivo"
            ),
        ],
        "copia": {
            "lote_id": "lote_id",
            "embalagem_id": "embalagem_id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "quantidade_kg": "quantidade_kg",
        },
        "indices": (
            ("ix_lote_embalagem_embalagem_id", ("embalagem_id",), False),
            ("ix_lote_embalagem_organizacao_lote", ("organizacao_id", "lote_id"), False),
        ),
    }


def _spec_embarque_pedido() -> dict:
    return {
        "nome": "embarque_pedido",
        "colunas": [
            sa.Column("embarque_id", sa.String(length=36), nullable=False),
            sa.Column("pedido_id", sa.String(length=36), nullable=False),
            sa.Column("organizacao_id", sa.String(length=36), nullable=False),
            sa.Column(
                "quantidade_atendida_kg",
                sa.Numeric(precision=12, scale=2),
                nullable=False,
                comment="Quantidade do pedido atendida por este embarque (em kg)",
            ),
        ],
        "constraints": [
            sa.PrimaryKeyConstraint("embarque_id", "pedido_id"),
            sa.ForeignKeyConstraint(
                ["embarque_id", "organizacao_id"],
                ["embarque.id", "embarque.organizacao_id"],
                name="fk_embarque_pedido_embarque_organizacao",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["pedido_id", "organizacao_id"],
                ["pedido.id", "pedido.organizacao_id"],
                name="fk_embarque_pedido_pedido_organizacao",
                ondelete="RESTRICT",
            ),
            # Sem `UniqueConstraint` sobre (embarque_id, pedido_id): a PRIMARY
            # KEY ja garante a unicidade (ver `_spec_lote_embalagem`).
            sa.CheckConstraint(
                "quantidade_atendida_kg > 0",
                name="ck_embarque_pedido_quantidade_atendida_kg_positivo",
            ),
        ],
        "copia": {
            "embarque_id": "embarque_id",
            "pedido_id": "pedido_id",
            "organizacao_id": LITERAL_ORGANIZACAO_LEGADO,
            "quantidade_atendida_kg": "quantidade_atendida_kg",
        },
        "indices": (
            ("ix_embarque_pedido_organizacao_embarque", ("organizacao_id", "embarque_id"), False),
            ("ix_embarque_pedido_pedido_id", ("pedido_id",), False),
        ),
    }


def _specs_negocio() -> list[dict]:
    """Specs das tabelas de negocio no schema final (na ordem de criacao)."""
    specs = {
        "fazenda": _spec_fazenda(),
        "cliente_importador": _spec_cliente_importador(),
        "funcionario": _spec_funcionario(),
        "pomar": _spec_pomar(),
        "lote_colheita": _spec_lote_colheita(),
        "inspecao_qualidade": _spec_inspecao_qualidade(),
        "embarque": _spec_embarque(),
        "pedido": _spec_pedido(),
        "embalagem": _spec_embalagem(),
        "documento_exportacao": _spec_documento_exportacao(),
        "pagamento": _spec_pagamento(),
        "lote_embalagem": _spec_lote_embalagem(),
        "embarque_pedido": _spec_embarque_pedido(),
    }
    return [specs[nome] for nome in ORDEM_TABELAS_NEGOCIO]


# --------------------------------------------------------------------------
# Schema legado (sem tenant) das tabelas de negocio, para o `downgrade`
# --------------------------------------------------------------------------
def _specs_legado() -> list[dict]:
    """Specs das tabelas de negocio no schema legado (revisao b7d3f9c21a04)."""
    specs = {
        "fazenda": {
            "nome": "fazenda",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("nome", sa.String(length=150), nullable=False),
                sa.Column("localizacao", sa.String(length=255), nullable=False),
                sa.Column("produtor_responsavel", sa.String(length=150), nullable=False),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.UniqueConstraint("nome"),
            ],
            "copia": {
                "id": "id",
                "nome": "nome",
                "localizacao": "localizacao",
                "produtor_responsavel": "produtor_responsavel",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (),
        },
        "cliente_importador": {
            "nome": "cliente_importador",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("nome", sa.String(length=150), nullable=False),
                sa.Column("pais", sa.String(length=100), nullable=False),
                sa.Column("contato_nome", sa.String(length=150), nullable=True),
                sa.Column("contato_email", sa.String(length=150), nullable=True),
                sa.Column("contato_telefone", sa.String(length=30), nullable=True),
                sa.Column("endereco", sa.String(length=500), nullable=True),
                *_timestamps(legado=True),
            ],
            "constraints": [sa.PrimaryKeyConstraint("id")],
            "copia": {
                "id": "id",
                "nome": "nome",
                "pais": "pais",
                "contato_nome": "contato_nome",
                "contato_email": "contato_email",
                "contato_telefone": "contato_telefone",
                "endereco": "endereco",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_cliente_importador_nome", ("nome",), True),
                ("ix_cliente_importador_pais", ("pais",), False),
                ("ix_cliente_pais_nome", ("pais", "nome"), False),
            ),
        },
        "funcionario": {
            "nome": "funcionario",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("nome", sa.String(length=150), nullable=False),
                sa.Column(
                    "cargo",
                    _enum("cargofuncionario", "INSPECTOR", "RESPONSAVEL_EMBARQUE", "OUTRO"),
                    nullable=False,
                ),
                sa.Column("email", sa.String(length=150), nullable=True),
                sa.Column("telefone", sa.String(length=30), nullable=True),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint(
                    "cargo IN ('INSPECTOR', 'RESPONSAVEL_EMBARQUE', 'OUTRO')",
                    name="ck_funcionario_cargo_enum",
                ),
            ],
            "copia": {
                "id": "id",
                "nome": "nome",
                "cargo": "cargo",
                "email": "email",
                "telefone": "telefone",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_funcionario_cargo_nome", ("cargo", "nome"), False),
                ("ix_funcionario_email", ("email",), True),
            ),
        },
        "pomar": {
            "nome": "pomar",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("variedade", sa.String(length=50), nullable=False),
                sa.Column("area_hectares", sa.Numeric(precision=10, scale=2), nullable=False),
                sa.Column("fazenda_id", sa.String(length=36), nullable=False),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint("area_hectares > 0", name="ck_pomar_area_hectares_positivo"),
                sa.ForeignKeyConstraint(
                    ["fazenda_id"],
                    ["fazenda.id"],
                    name="fk_pomar_fazenda_id",
                    ondelete="RESTRICT",
                ),
                sa.UniqueConstraint("fazenda_id", "variedade", name="uq_pomar_fazenda_variedad"),
            ],
            "copia": {
                "id": "id",
                "variedade": "variedade",
                "area_hectares": "area_hectares",
                "fazenda_id": "fazenda_id",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_pomar_fazenda_id", ("fazenda_id",), False),
                ("ix_pomar_variedad", ("variedade",), False),
            ),
        },
        "lote_colheita": {
            "nome": "lote_colheita",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("data_colheita", sa.Date(), nullable=False),
                sa.Column("quantidade_kg", sa.Numeric(precision=12, scale=2), nullable=False),
                sa.Column("variedade", sa.String(length=50), nullable=False),
                sa.Column("pomar_id", sa.String(length=36), nullable=False),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint(
                    "quantidade_kg > 0", name="ck_lote_colheita_quantidade_kg_positivo"
                ),
                sa.ForeignKeyConstraint(
                    ["pomar_id"],
                    ["pomar.id"],
                    name="fk_lote_colheita_pomar_id",
                    ondelete="RESTRICT",
                ),
            ],
            "copia": {
                "id": "id",
                "data_colheita": "data_colheita",
                "quantidade_kg": "quantidade_kg",
                "variedade": "variedade",
                "pomar_id": "pomar_id",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_lote_colheita_data_colheita", ("data_colheita",), False),
                ("ix_lote_colheita_pomar_id", ("pomar_id",), False),
                ("ix_lote_colheita_variedad", ("variedade",), False),
                ("ix_lote_pomar_data", ("pomar_id", "data_colheita"), False),
            ),
        },
        "inspecao_qualidade": {
            "nome": "inspecao_qualidade",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("classificacao", sa.String(length=100), nullable=False),
                sa.Column("percentual_defeitos", sa.Numeric(precision=5, scale=2), nullable=False),
                sa.Column(
                    "resultado",
                    _enum("resultadoinspecao", "APROVADO", "REPROVADO"),
                    nullable=False,
                ),
                sa.Column("observacoes", sa.Text(), nullable=True),
                sa.Column("data_inspecao", sa.Date(), nullable=False),
                sa.Column("lote_id", sa.String(length=36), nullable=False),
                sa.Column("inspetor_id", sa.String(length=36), nullable=False),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint(
                    "percentual_defeitos >= 0 AND percentual_defeitos <= 100",
                    name="ck_inspecao_qualidade_percentual_defeitos_faixa",
                ),
                sa.CheckConstraint(
                    "resultado IN ('APROVADO', 'REPROVADO')",
                    name="ck_inspecao_qualidade_resultado_enum",
                ),
                sa.ForeignKeyConstraint(
                    ["inspetor_id"],
                    ["funcionario.id"],
                    name="fk_inspecao_qualidade_inspetor_id",
                    ondelete="RESTRICT",
                ),
                sa.ForeignKeyConstraint(
                    ["lote_id"],
                    ["lote_colheita.id"],
                    name="fk_inspecao_qualidade_lote_id",
                    ondelete="RESTRICT",
                ),
            ],
            "copia": {
                "id": "id",
                "classificacao": "classificacao",
                "percentual_defeitos": "percentual_defeitos",
                "resultado": "resultado",
                "observacoes": "observacoes",
                "data_inspecao": "data_inspecao",
                "lote_id": "lote_id",
                "inspetor_id": "inspetor_id",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_inspecao_lote_data", ("lote_id", "data_inspecao"), False),
                ("ix_inspecao_qualidade_data_inspecao", ("data_inspecao",), False),
                ("ix_inspecao_qualidade_inspetor_id", ("inspetor_id",), False),
                ("ix_inspecao_qualidade_lote_id", ("lote_id",), False),
                ("ix_inspecao_resultado_data", ("resultado", "data_inspecao"), False),
            ),
        },
        "embarque": {
            "nome": "embarque",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("data_saida", sa.Date(), nullable=False),
                sa.Column("data_prevista_chegada", sa.Date(), nullable=True),
                sa.Column("transportadora", sa.String(length=150), nullable=False),
                sa.Column("navio_rota", sa.String(length=150), nullable=True),
                sa.Column(
                    "status",
                    _enum(
                        "statusembarque",
                        "PREPARACAO",
                        "EM_TRANSITO",
                        "ENTREGUE",
                        "CANCELADO",
                    ),
                    nullable=False,
                ),
                sa.Column("observacoes", sa.Text(), nullable=True),
                sa.Column("responsavel_id", sa.String(length=36), nullable=False),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint(
                    "status IN ('PREPARACAO', 'EM_TRANSITO', 'ENTREGUE', 'CANCELADO')",
                    name="ck_embarque_status_enum",
                ),
                sa.ForeignKeyConstraint(
                    ["responsavel_id"],
                    ["funcionario.id"],
                    name="fk_embarque_responsavel_id",
                    ondelete="RESTRICT",
                ),
            ],
            "copia": {
                "id": "id",
                "data_saida": "data_saida",
                "data_prevista_chegada": "data_prevista_chegada",
                "transportadora": "transportadora",
                "navio_rota": "navio_rota",
                "status": "status",
                "observacoes": "observacoes",
                "responsavel_id": "responsavel_id",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_embarque_data_saida", ("data_saida",), False),
                ("ix_embarque_responsavel_data", ("responsavel_id", "data_saida"), False),
                ("ix_embarque_responsavel_id", ("responsavel_id",), False),
                ("ix_embarque_status", ("status",), False),
                ("ix_embarque_status_data", ("status", "data_saida"), False),
            ),
        },
        "pedido": {
            "nome": "pedido",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column(
                    "quantidade_solicitada_kg", sa.Numeric(precision=12, scale=2), nullable=False
                ),
                sa.Column(
                    "preco_acordado_por_kg",
                    sa.Numeric(precision=10, scale=4),
                    nullable=False,
                    comment="Preço em USD por kg",
                ),
                sa.Column("prazo_entrega", sa.Date(), nullable=False),
                sa.Column("cliente_id", sa.String(length=36), nullable=False),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint(
                    "quantidade_solicitada_kg > 0",
                    name="ck_pedido_quantidade_solicitada_kg_positivo",
                ),
                sa.CheckConstraint(
                    "preco_acordado_por_kg > 0",
                    name="ck_pedido_preco_acordado_por_kg_positivo",
                ),
                sa.ForeignKeyConstraint(
                    ["cliente_id"],
                    ["cliente_importador.id"],
                    name="fk_pedido_cliente_id",
                    ondelete="RESTRICT",
                ),
            ],
            "copia": {
                "id": "id",
                "quantidade_solicitada_kg": "quantidade_solicitada_kg",
                "preco_acordado_por_kg": "preco_acordado_por_kg",
                "prazo_entrega": "prazo_entrega",
                "cliente_id": "cliente_id",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_pedido_cliente_id", ("cliente_id",), False),
                ("ix_pedido_cliente_prazo", ("cliente_id", "prazo_entrega"), False),
                ("ix_pedido_prazo_entrega", ("prazo_entrega",), False),
            ),
        },
        "embalagem": {
            "nome": "embalagem",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("tipo", _enum("tipoembalagem", "CAIXA", "PALETE"), nullable=False),
                sa.Column("peso_total_kg", sa.Numeric(precision=12, scale=2), nullable=False),
                sa.Column(
                    "quantidade_unidades",
                    sa.Integer(),
                    nullable=True,
                    comment="Número de caixas no palete (apenas para tipo PALETE)",
                ),
                sa.Column("embarque_id", sa.String(length=36), nullable=False),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint("tipo IN ('CAIXA', 'PALETE')", name="ck_embalagem_tipo_enum"),
                sa.CheckConstraint(
                    "peso_total_kg >= 0", name="ck_embalagem_peso_total_kg_nao_negativo"
                ),
                sa.ForeignKeyConstraint(
                    ["embarque_id"],
                    ["embarque.id"],
                    name="fk_embalagem_embarque_id",
                    ondelete="RESTRICT",
                ),
            ],
            "copia": {
                "id": "id",
                "tipo": "tipo",
                "peso_total_kg": "peso_total_kg",
                "quantidade_unidades": "quantidade_unidades",
                "embarque_id": "embarque_id",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_embalagem_embarque_id", ("embarque_id",), False),
                ("ix_embalagem_embarque_tipo", ("embarque_id", "tipo"), False),
            ),
        },
        "documento_exportacao": {
            "nome": "documento_exportacao",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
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
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint(
                    "tipo IN ('CERTIFICADO_FITOSSANITARIO', 'INVOICE', 'NOTA_FISCAL')",
                    name="ck_documento_exportacao_tipo_enum",
                ),
                sa.ForeignKeyConstraint(
                    ["embarque_id"],
                    ["embarque.id"],
                    name="fk_documento_exportacao_embarque_id",
                    ondelete="RESTRICT",
                ),
            ],
            "copia": {
                "id": "id",
                "tipo": "tipo",
                "numero": "numero",
                "data_emissao": "data_emissao",
                "data_validade": "data_validade",
                "arquivo_url": "arquivo_url",
                "embarque_id": "embarque_id",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_documento_embarque_tipo", ("embarque_id", "tipo"), False),
                ("ix_documento_exportacao_data_emissao", ("data_emissao",), False),
                ("ix_documento_exportacao_embarque_id", ("embarque_id",), False),
                ("ix_documento_exportacao_tipo", ("tipo",), False),
                ("ix_documento_numero_tipo", ("numero", "tipo"), False),
            ),
        },
        "pagamento": {
            "nome": "pagamento",
            "colunas": [
                sa.Column("id", sa.String(length=36), nullable=False),
                sa.Column("valor", sa.Numeric(precision=12, scale=2), nullable=False),
                sa.Column("data_pagamento", sa.Date(), nullable=True),
                sa.Column("data_vencimento", sa.Date(), nullable=False),
                sa.Column(
                    "status",
                    _enum("statuspagamento", "PENDENTE", "PAGO", "ATRASADO"),
                    nullable=False,
                ),
                sa.Column("forma_pagamento", sa.String(length=100), nullable=True),
                sa.Column("observacoes", sa.String(length=500), nullable=True),
                sa.Column("pedido_id", sa.String(length=36), nullable=False),
                *_timestamps(legado=True),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("id"),
                sa.CheckConstraint(
                    "status IN ('PENDENTE', 'PAGO', 'ATRASADO')",
                    name="ck_pagamento_status_enum",
                ),
                sa.CheckConstraint("valor > 0", name="ck_pagamento_valor_positivo"),
                sa.ForeignKeyConstraint(
                    ["pedido_id"],
                    ["pedido.id"],
                    name="fk_pagamento_pedido_id",
                    ondelete="RESTRICT",
                ),
            ],
            "copia": {
                "id": "id",
                "valor": "valor",
                "data_pagamento": "data_pagamento",
                "data_vencimento": "data_vencimento",
                "status": "status",
                "forma_pagamento": "forma_pagamento",
                "observacoes": "observacoes",
                "pedido_id": "pedido_id",
                "created_at": "created_at",
                "updated_at": "updated_at",
            },
            "indices": (
                ("ix_pagamento_data_vencimento", ("data_vencimento",), False),
                ("ix_pagamento_pedido", ("pedido_id",), False),
                ("ix_pagamento_pedido_id", ("pedido_id",), True),
                ("ix_pagamento_status", ("status",), False),
                ("ix_pagamento_status_vencimento", ("status", "data_vencimento"), False),
            ),
        },
        "lote_embalagem": {
            "nome": "lote_embalagem",
            "colunas": [
                sa.Column("lote_id", sa.String(length=36), nullable=False),
                sa.Column("embalagem_id", sa.String(length=36), nullable=False),
                sa.Column(
                    "quantidade_kg",
                    sa.Numeric(precision=12, scale=2),
                    nullable=False,
                    comment="Quantidade do lote nesta embalagem (em kg)",
                ),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("lote_id", "embalagem_id"),
                sa.ForeignKeyConstraint(
                    ["lote_id"],
                    ["lote_colheita.id"],
                    name="fk_lote_embalagem_lote_id",
                    ondelete="RESTRICT",
                ),
                sa.ForeignKeyConstraint(
                    ["embalagem_id"],
                    ["embalagem.id"],
                    name="fk_lote_embalagem_embalagem_id",
                    ondelete="RESTRICT",
                ),
                sa.UniqueConstraint("lote_id", "embalagem_id", name="uq_lote_embalagem"),
                sa.CheckConstraint(
                    "quantidade_kg > 0", name="ck_lote_embalagem_quantidade_kg_positivo"
                ),
            ],
            "copia": {
                "lote_id": "lote_id",
                "embalagem_id": "embalagem_id",
                "quantidade_kg": "quantidade_kg",
            },
            "indices": (("ix_lote_embalagem_embalagem_id", ("embalagem_id",), False),),
        },
        "embarque_pedido": {
            "nome": "embarque_pedido",
            "colunas": [
                sa.Column("embarque_id", sa.String(length=36), nullable=False),
                sa.Column("pedido_id", sa.String(length=36), nullable=False),
                sa.Column(
                    "quantidade_atendida_kg",
                    sa.Numeric(precision=12, scale=2),
                    nullable=False,
                    comment="Quantidade do pedido atendida por este embarque (em kg)",
                ),
            ],
            "constraints": [
                sa.PrimaryKeyConstraint("embarque_id", "pedido_id"),
                sa.ForeignKeyConstraint(
                    ["embarque_id"],
                    ["embarque.id"],
                    name="fk_embarque_pedido_embarque_id",
                    ondelete="RESTRICT",
                ),
                sa.ForeignKeyConstraint(
                    ["pedido_id"],
                    ["pedido.id"],
                    name="fk_embarque_pedido_pedido_id",
                    ondelete="RESTRICT",
                ),
                sa.UniqueConstraint("embarque_id", "pedido_id", name="uq_embarque_pedido"),
                sa.CheckConstraint(
                    "quantidade_atendida_kg > 0",
                    name="ck_embarque_pedido_quantidade_atendida_kg_positivo",
                ),
            ],
            "copia": {
                "embarque_id": "embarque_id",
                "pedido_id": "pedido_id",
                "quantidade_atendida_kg": "quantidade_atendida_kg",
            },
            "indices": (("ix_embarque_pedido_pedido_id", ("pedido_id",), False),),
        },
    }
    return [specs[nome] for nome in ORDEM_TABELAS_NEGOCIO]


# --------------------------------------------------------------------------
# upgrade / downgrade
# --------------------------------------------------------------------------
def upgrade() -> None:
    _alternar_fks_sqlite(ligar=False)

    # 1. Tabelas de identidade e tenancy.
    _criar_tabelas_identidade()

    # 2. Backfill: organizacao legado e catalogo de papeis.
    _inserir_organizacao_legado()
    _inserir_catalogo_papeis()

    # 3. Recria as tabelas de negocio (dos pais para os filhos).
    _remover_fks_das_tabelas_de_negocio()
    specs = _specs_negocio()
    for spec in specs:
        _recriar(spec)

    # 4. Tabelas que dependem das FKs compostas das tabelas de negocio.
    _criar_tabelas_vinculos()

    # 5. Indices finais das tabelas de negocio recriadas.
    for spec in specs:
        _criar_indices(spec["indices"], spec["nome"])

    _alternar_fks_sqlite(ligar=True)


def downgrade() -> None:
    _alternar_fks_sqlite(ligar=False)

    # 1. Remove as tabelas que referenciam as tabelas de negocio.
    op.drop_table("inspecao_atribuicao")
    op.drop_table("usuario_fazenda")

    # 2. Recria as tabelas de negocio no schema legado (sem tenant).
    _remover_fks_das_tabelas_de_negocio()
    specs = _specs_legado()
    for spec in specs:
        _recriar(spec)
    for spec in specs:
        _criar_indices(spec["indices"], spec["nome"])

    # 3. Remove as tabelas de identidade e tenancy.
    op.drop_table("sessao")
    op.drop_table("usuario_organizacao")
    op.drop_table("usuario_plataforma")
    op.drop_table("usuario")
    op.drop_table("papel")
    op.drop_table("organizacao")

    _alternar_fks_sqlite(ligar=True)
