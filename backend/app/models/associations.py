"""Association tables for many-to-many relationships."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Table,
)

from .base import Base

# Association table: LoteColheita <-> Embalagem (N:N)
# Um lote pode compor diferentes embalagens.
# Uma embalagem pode conter quantidades provenientes de diferentes lotes.
# As FKs usam RESTRICT: a API bloqueia a exclusao com 409 CONFLICT quando ha
# vinculos, e o vinculo (rastreabilidade lote -> embalagem) e historico de
# exportacao que nao deve ser apagado em silencio por um CASCADE.
#
# As FKs sao COMPOSTAS `(..., organizacao_id)`: o banco recusa, por si so, um
# vinculo entre um lote de uma organizacao e uma embalagem de outra.
lote_embalagem = Table(
    "lote_embalagem",
    Base.metadata,
    Column(
        "lote_id",
        String(36),
        primary_key=True,
    ),
    Column(
        "embalagem_id",
        String(36),
        primary_key=True,
    ),
    Column(
        "organizacao_id",
        String(36),
        nullable=False,
    ),
    Column(
        "quantidade_kg",
        Numeric(12, 2),
        nullable=False,
        comment="Quantidade do lote nesta embalagem (em kg)",
    ),
    ForeignKeyConstraint(
        ["lote_id", "organizacao_id"],
        ["lote_colheita.id", "lote_colheita.organizacao_id"],
        name="fk_lote_embalagem_lote_organizacao",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["embalagem_id", "organizacao_id"],
        ["embalagem.id", "embalagem.organizacao_id"],
        name="fk_lote_embalagem_embalagem_organizacao",
        ondelete="RESTRICT",
    ),
    # A PRIMARY KEY (lote_id, embalagem_id) ja garante a unicidade do vinculo:
    # uma constraint UNIQUE sobre as mesmas colunas seria redundante (e o
    # PostgreSQL materializa as duas como um unico indice).
    CheckConstraint("quantidade_kg > 0", name="ck_lote_embalagem_quantidade_kg_positivo"),
    # `lote_id` e coberto pelo indice do PRIMARY KEY (lote_id, embalagem_id);
    # `embalagem_id` precisa de indice proprio (consultas por embalagem).
    Index("ix_lote_embalagem_embalagem_id", "embalagem_id"),
    Index("ix_lote_embalagem_organizacao_lote", "organizacao_id", "lote_id"),
)


# Association table: Embarque <-> Pedido (N:N)
# Um embarque pode atender vários pedidos.
# Um pedido pode ser atendido por vários embarques.
# RESTRICT nas FKs: apagar um embarque/pedido com vinculos deve gerar conflito
# (409), nunca apagar em silencio o historico de "pedido atendido por embarque".
embarque_pedido = Table(
    "embarque_pedido",
    Base.metadata,
    Column(
        "embarque_id",
        String(36),
        primary_key=True,
    ),
    Column(
        "pedido_id",
        String(36),
        primary_key=True,
    ),
    Column(
        "organizacao_id",
        String(36),
        nullable=False,
    ),
    Column(
        "quantidade_atendida_kg",
        Numeric(12, 2),
        nullable=False,
        comment="Quantidade do pedido atendida por este embarque (em kg)",
    ),
    ForeignKeyConstraint(
        ["embarque_id", "organizacao_id"],
        ["embarque.id", "embarque.organizacao_id"],
        name="fk_embarque_pedido_embarque_organizacao",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["pedido_id", "organizacao_id"],
        ["pedido.id", "pedido.organizacao_id"],
        name="fk_embarque_pedido_pedido_organizacao",
        ondelete="RESTRICT",
    ),
    # A PRIMARY KEY (embarque_id, pedido_id) ja garante a unicidade do vinculo:
    # uma constraint UNIQUE sobre as mesmas colunas seria redundante (e o
    # PostgreSQL materializa as duas como um unico indice).
    CheckConstraint(
        "quantidade_atendida_kg > 0",
        name="ck_embarque_pedido_quantidade_atendida_kg_positivo",
    ),
    # `embarque_id` e coberto pelo indice do PRIMARY KEY (embarque_id, pedido_id);
    # `pedido_id` precisa de indice proprio (consultas por pedido).
    Index("ix_embarque_pedido_pedido_id", "pedido_id"),
    Index("ix_embarque_pedido_organizacao_embarque", "organizacao_id", "embarque_id"),
)
