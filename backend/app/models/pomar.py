"""Pomar model."""

import uuid
from typing import Annotated

from sqlalchemy import String, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin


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
            float,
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

    def __repr__(self) -> str:
        return f"<Pomar {self.variedade} - {self.fazenda_id}>"
