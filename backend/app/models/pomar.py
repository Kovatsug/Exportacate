"""Pomar model."""

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .fazenda import Fazenda
    from .lote_colheita import LoteColheita


class Pomar(Base, TimestampMixin):
    """Pomar (área de cultivo) dentro de uma fazenda.

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona do pomar.
        variedade: Variedade de abacate (ex.: Hass, Fortuna, Breda).
        area_hectares: Área do pomar em hectares.
        fazenda_id: FK para Fazenda (composta com organizacao_id).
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
                nullable=False,
                index=True,
            ),
        ]
    ]

    # Relacionamentos
    fazenda: Mapped["Fazenda"] = relationship(
        "Fazenda",
        back_populates="pomares",
        foreign_keys="[Pomar.fazenda_id, Pomar.organizacao_id]",
    )

    lotes: Mapped[list["LoteColheita"]] = relationship(
        "LoteColheita",
        back_populates="pomar",
        lazy="dynamic",
        foreign_keys="[LoteColheita.pomar_id, LoteColheita.organizacao_id]",
    )

    # Restricoes de negocio: um pomar por variedade dentro da fazenda e area
    # estritamente positiva (a API tambem valida antes de gravar).
    __table_args__ = (
        CheckConstraint("area_hectares > 0", name="ck_pomar_area_hectares_positivo"),
        ForeignKeyConstraint(
            ["fazenda_id", "organizacao_id"],
            ["fazenda.id", "fazenda.organizacao_id"],
            name="fk_pomar_fazenda_organizacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "organizacao_id", name="uq_pomar_id_organizacao"),
        UniqueConstraint("fazenda_id", "variedade", name="uq_pomar_fazenda_variedade"),
        Index("ix_pomar_variedade", "variedade"),
        Index("ix_pomar_organizacao_fazenda", "organizacao_id", "fazenda_id"),
    )

    def __repr__(self) -> str:
        return f"<Pomar {self.variedade} - {self.fazenda_id}>"
