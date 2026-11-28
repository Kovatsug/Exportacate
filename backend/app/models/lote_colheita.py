"""LoteColheita model."""

import uuid
from datetime import date
from typing import Annotated

from sqlalchemy import String, ForeignKey, Numeric, Date, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin
from .associations import lote_embalagem


class LoteColheita(Base, TimestampMixin):
    """Lote de colheita registrado de um pomar.

    Atributos:
        id: Identificador único (UUID).
        data_colheita: Data da colheita.
        quantidade_kg: Quantidade colhida em quilogramas.
        variedade: Variedade do abacate (redundante para consultas rápidas).
        pomar_id: FK para Pomar.
        pomar: Relacionamento N:1 com Pomar.
        inspecoes: Relacionamento 1:N com InspecaoQualidade (histórico).
        embalagens: Relacionamento N:N com Embalagem via tabela associativa.
    """

    __tablename__ = "lote_colheita"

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

    data_colheita: Mapped[
        Annotated[
            date,
            mapped_column(
                Date,
                nullable=False,
                index=True,
            ),
        ]
    ]

    quantidade_kg: Mapped[
        Annotated[
            float,
            mapped_column(
                Numeric(12, 2),
                nullable=False,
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

    pomar_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                ForeignKey("pomar.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        ]
    ]

    # Relacionamentos
    pomar: Mapped["Pomar"] = relationship(
        "Pomar",
        back_populates="lotes",
    )

    inspecoes: Mapped[list["InspecaoQualidade"]] = relationship(
        "InspecaoQualidade",
        back_populates="lote",
        lazy="dynamic",
        order_by="InspecaoQualidade.data_inspecao.desc()",
    )

    # N:N com Embalagem via tabela associativa
    embalagens: Mapped[list["Embalagem"]] = relationship(
        "Embalagem",
        secondary=lote_embalagem,
        back_populates="lotes",
        lazy="dynamic",
    )

    # Índices compostos para consultas frequentes
    __table_args__ = (Index("ix_lote_pomar_data", "pomar_id", "data_colheita"),)

    def __repr__(self) -> str:
        return f"<LoteColheita {self.id} - {self.variedade} - {self.quantidade_kg}kg>"
