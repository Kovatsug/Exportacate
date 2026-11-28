"""Association tables for many-to-many relationships."""

from sqlalchemy import Table, Column, ForeignKey, UniqueConstraint, String, Numeric

from .base import Base


# Association table: LoteColheita <-> Embalagem (N:N)
# Um lote pode compor diferentes embalagens.
# Uma embalagem pode conter quantidades provenientes de diferentes lotes.
lote_embalagem = Table(
    "lote_embalagem",
    Base.metadata,
    Column(
        "lote_id",
        String(36),
        ForeignKey("lote_colheita.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "embalagem_id",
        String(36),
        ForeignKey("embalagem.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "quantidade_kg",
        Numeric(12, 2),
        nullable=False,
        comment="Quantidade do lote nesta embalagem (em kg)",
    ),
    UniqueConstraint("lote_id", "embalagem_id", name="uq_lote_embalagem"),
)


# Association table: Embarque <-> Pedido (N:N)
# Um embarque pode atender vários pedidos.
# Um pedido pode ser atendido por vários embarques.
embarque_pedido = Table(
    "embarque_pedido",
    Base.metadata,
    Column(
        "embarque_id",
        String(36),
        ForeignKey("embarque.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "pedido_id",
        String(36),
        ForeignKey("pedido.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "quantidade_atendida_kg",
        Numeric(12, 2),
        nullable=False,
        comment="Quantidade do pedido atendida por este embarque (em kg)",
    ),
    UniqueConstraint("embarque_id", "pedido_id", name="uq_embarque_pedido"),
)
