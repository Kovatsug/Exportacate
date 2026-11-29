"""Pomar model."""

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .fazenda import Fazenda
    from .lote_colheita import LoteColheita


class Pomar(Base, TimestampMixin):
    """Pomar (área de cultivo) dentro de uma fazenda.

    Atributos:
        id: Identificador único (UUID).
        variedade: Variedade de abacate (ex.: Hass, Fortuna, Breda).
        area_hectares: Área do pomar em hectares.
        fazenda_id: FK para Fazenda.
        fazenda: Relacionamento N:1 com Fazenda.
        lotes: Relacionamento 1:N com LoteColheita.
    """

    __tablename__ = "pomar"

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

    variedade: Mapped[
        Annotated[
            str,
            mapped_column(
                String(50),
                nullable=False,
            ),
        ]
    ]

    area_hectares: Mapped[
        Annotated[
            Decimal,
            mapped_column(
                Numeric(10, 2),
                nullable=False,
            ),
        ]
    ]

    fazenda_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                ForeignKey("fazenda.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        ]
    ]

    # Relacionamentos
    fazenda: Mapped["Fazenda"] = relationship(
        "Fazenda",
        back_populates="pomares",
    )

    lotes: Mapped[list["LoteColheita"]] = relationship(
        "LoteColheita",
        back_populates="pomar",
        lazy="dynamic",
    )

    # Restricoes de negocio: um pomar por variedade dentro da fazenda e area
    # estritamente positiva (a API tambem valida antes de gravar).
    __table_args__ = (
        CheckConstraint("area_hectares > 0", name="ck_pomar_area_hectares_positivo"),
        UniqueConstraint("fazenda_id", "variedade", name="uq_pomar_fazenda_variedad"),
        Index("ix_pomar_variedad", "variedade"),
    )

    def __repr__(self) -> str:
        return f"<Pomar {self.variedade} - {self.fazenda_id}>"
