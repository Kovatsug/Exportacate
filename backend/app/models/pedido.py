"""Pedido model."""

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .associations import embarque_pedido
from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .cliente_importador import ClienteImportador
    from .embarque import Embarque
    from .pagamento import Pagamento


class Pedido(Base, TimestampMixin):
    """Pedido de compra feito por um cliente importador.

    Um pedido pertence a um cliente importador.
    Um pedido pode ser atendido por vários embarques (N:N).
    Um pedido possui um pagamento (1:1).

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona do pedido.
        quantidade_solicitada_kg: Quantidade solicitada em kg.
        preco_acordado_por_kg: Preço acordado por kg (USD).
        prazo_entrega: Data limite para entrega.
        cliente_id: FK para ClienteImportador (composta com organizacao_id).
        cliente: Relacionamento N:1 com ClienteImportador.
        embarques: Relacionamento N:N com Embarque via tabela associativa.
        pagamento: Relacionamento 1:1 com Pagamento.
    """

    __tablename__ = "pedido"

    id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                primary_key=True,
                default=lambda: str(uuid.uuid4()),
            ),
        ]
    ]

    organizacao_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                nullable=False,
                index=True,
            ),
        ]
    ]

    quantidade_solicitada_kg: Mapped[
        Annotated[
            Decimal,
            mapped_column(
                Numeric(12, 2),
                nullable=False,
            ),
        ]
    ]

    preco_acordado_por_kg: Mapped[
        Annotated[
            Decimal,
            mapped_column(
                Numeric(10, 4),
                nullable=False,
                comment="Preço em USD por kg",
            ),
        ]
    ]

    prazo_entrega: Mapped[
        Annotated[
            date,
            mapped_column(
                Date,
                nullable=False,
                index=True,
            ),
        ]
    ]

    cliente_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                nullable=False,
                index=True,
            ),
        ]
    ]

    # Relacionamentos
    cliente: Mapped["ClienteImportador"] = relationship(
        "ClienteImportador",
        back_populates="pedidos",
        foreign_keys="[Pedido.cliente_id, Pedido.organizacao_id]",
    )

    # N:N com Embarque via tabela associativa
    embarques: Mapped[list["Embarque"]] = relationship(
        "Embarque",
        secondary=embarque_pedido,
        back_populates="pedidos",
        lazy="dynamic",
    )

    # 1:1 com Pagamento
    pagamento: Mapped["Pagamento | None"] = relationship(
        "Pagamento",
        back_populates="pedido",
        uselist=False,
        lazy="joined",
        foreign_keys="[Pagamento.pedido_id, Pagamento.organizacao_id]",
    )

    __table_args__ = (
        CheckConstraint(
            "quantidade_solicitada_kg > 0",
            name="ck_pedido_quantidade_solicitada_kg_positivo",
        ),
        CheckConstraint(
            "preco_acordado_por_kg > 0",
            name="ck_pedido_preco_acordado_por_kg_positivo",
        ),
        ForeignKeyConstraint(
            ["cliente_id", "organizacao_id"],
            ["cliente_importador.id", "cliente_importador.organizacao_id"],
            name="fk_pedido_cliente_organizacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "organizacao_id", name="uq_pedido_id_organizacao"),
        Index("ix_pedido_cliente_prazo", "cliente_id", "prazo_entrega"),
        Index(
            "ix_pedido_organizacao_cliente_prazo", "organizacao_id", "cliente_id", "prazo_entrega"
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<Pedido {self.id} - Cliente: {self.cliente_id} - {self.quantidade_solicitada_kg}kg>"
        )
