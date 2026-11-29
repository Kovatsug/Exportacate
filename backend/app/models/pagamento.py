"""Pagamento model."""

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import CheckConstraint, Date, Enum, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin
from .enums import StatusPagamento

if TYPE_CHECKING:
    from .pedido import Pedido


class Pagamento(Base, TimestampMixin):
    """Pagamento referente a um pedido.

    Um pedido possui um pagamento (1:1).

    Atributos:
        id: Identificador único (UUID).
        valor: Valor do pagamento (USD).
        data_pagamento: Data do pagamento.
        data_vencimento: Data de vencimento.
        status: Status do pagamento (PENDENTE, PAGO, ATRASADO).
        forma_pagamento: Forma de pagamento (ex.: transferência, carta de crédito).
        observacoes: Observações sobre o pagamento.
        pedido_id: FK para Pedido (único para 1:1).
        pedido: Relacionamento 1:1 com Pedido.
    """

    __tablename__ = "pagamento"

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

    valor: Mapped[
        Annotated[
            Decimal,
            mapped_column(
                Numeric(12, 2),
                nullable=False,
            ),
        ]
    ]

    data_pagamento: Mapped[
        Annotated[
            date | None,
            mapped_column(
                Date,
                nullable=True,
            ),
        ]
    ]

    data_vencimento: Mapped[
        Annotated[
            date,
            mapped_column(
                Date,
                nullable=False,
                index=True,
            ),
        ]
    ]

    status: Mapped[
        Annotated[
            StatusPagamento,
            mapped_column(
                Enum(StatusPagamento, native_enum=False, validate_strings=True),
                nullable=False,
                default=StatusPagamento.PENDENTE,
                index=True,
            ),
        ]
    ]

    forma_pagamento: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(100),
                nullable=True,
            ),
        ]
    ]

    observacoes: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(500),
                nullable=True,
            ),
        ]
    ]

    pedido_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                ForeignKey("pedido.id", ondelete="RESTRICT"),
                nullable=False,
                unique=True,
                index=True,
            ),
        ]
    ]

    # Relacionamentos
    pedido: Mapped["Pedido"] = relationship(
        "Pedido",
        back_populates="pagamento",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDENTE', 'PAGO', 'ATRASADO')",
            name="ck_pagamento_status_enum",
        ),
        CheckConstraint("valor > 0", name="ck_pagamento_valor_positivo"),
        Index("ix_pagamento_status_vencimento", "status", "data_vencimento"),
        Index("ix_pagamento_pedido", "pedido_id"),
    )

    def __repr__(self) -> str:
        return f"<Pagamento {self.id} - Pedido: {self.pedido_id} - {self.status.value}>"
