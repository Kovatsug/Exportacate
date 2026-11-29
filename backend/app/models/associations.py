"""Association tables for many-to-many relationships."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Numeric,
    String,
    Table,
    UniqueConstraint,
)

from .base import Base

# Association table: LoteColheita <-> Embalagem (N:N)
# Um lote pode compor diferentes embalagens.
# Uma embalagem pode conter quantidades provenientes de diferentes lotes.
# As FKs usam RESTRICT: a API bloqueia a exclusao com 409 CONFLICT quando ha
# vinculos, e o vinculo (rastreabilidade lote -> embalagem) e historico de
# exportacao que nao deve ser apagado em silencio por um CASCADE.
lote_embalagem = Table(
    "lote_embalagem",
    Base.metadata,
    Column(
        "lote_id",
        String(36),
        ForeignKey(
            "lote_colheita.id",
            name="fk_lote_embalagem_lote_id",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    ),
    Column(
        "embalagem_id",
        String(36),
        ForeignKey(
            "embalagem.id",
            name="fk_lote_embalagem_embalagem_id",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    ),
    Column(
        "quantidade_kg",
        Numeric(12, 2),
        nullable=False,
        comment="Quantidade do lote nesta embalagem (em kg)",
    ),
    UniqueConstraint("lote_id", "embalagem_id", name="uq_lote_embalagem"),
    CheckConstraint("quantidade_kg > 0", name="ck_lote_embalagem_quantidade_kg_positivo"),
    # `lote_id` e coberto pelo indice do PRIMARY KEY (lote_id, embalagem_id);
    # `embalagem_id` precisa de indice proprio (consultas por embalagem).
    Index("ix_lote_embalagem_embalagem_id", "embalagem_id"),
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
        ForeignKey(
            "embarque.id",
            name="fk_embarque_pedido_embarque_id",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    ),
    Column(
        "pedido_id",
        String(36),
        ForeignKey(
            "pedido.id",
            name="fk_embarque_pedido_pedido_id",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    ),
    Column(
        "quantidade_atendida_kg",
        Numeric(12, 2),
        nullable=False,
        comment="Quantidade do pedido atendida por este embarque (em kg)",
    ),
    UniqueConstraint("embarque_id", "pedido_id", name="uq_embarque_pedido"),
    CheckConstraint(
        "quantidade_atendida_kg > 0",
        name="ck_embarque_pedido_quantidade_atendida_kg_positivo",
    ),
    # `embarque_id` e coberto pelo indice do PRIMARY KEY (embarque_id, pedido_id);
    # `pedido_id` precisa de indice proprio (consultas por pedido).
    Index("ix_embarque_pedido_pedido_id", "pedido_id"),
)
