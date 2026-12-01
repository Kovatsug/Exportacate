"""LoteColheita model."""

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

from .associations import lote_embalagem
from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .embalagem import Embalagem
    from .inspecao_atribuicao import InspecaoAtribuicao
    from .inspecao_qualidade import InspecaoQualidade
    from .pomar import Pomar


class LoteColheita(Base, TimestampMixin):
    """Lote de colheita registrado de um pomar.

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona do lote.
        data_colheita: Data da colheita.
        quantidade_kg: Quantidade colhida em quilogramas.
        variedade: Variedade do abacate (redundante para consultas rápidas).
        pomar_id: FK para Pomar (composta com organizacao_id).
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
            Decimal,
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
                nullable=False,
                index=True,
            ),
        ]
    ]

    # Relacionamentos
    pomar: Mapped["Pomar"] = relationship(
        "Pomar",
        back_populates="lotes",
        foreign_keys="[LoteColheita.pomar_id, LoteColheita.organizacao_id]",
    )

    inspecoes: Mapped[list["InspecaoQualidade"]] = relationship(
        "InspecaoQualidade",
        back_populates="lote",
        lazy="dynamic",
        order_by="InspecaoQualidade.data_inspecao.desc()",
        foreign_keys="[InspecaoQualidade.lote_id, InspecaoQualidade.organizacao_id]",
    )

    atribuicoes: Mapped[list["InspecaoAtribuicao"]] = relationship(
        "InspecaoAtribuicao",
        back_populates="lote",
        lazy="dynamic",
        foreign_keys="[InspecaoAtribuicao.lote_id, InspecaoAtribuicao.organizacao_id]",
    )

    # N:N com Embalagem via tabela associativa
    embalagens: Mapped[list["Embalagem"]] = relationship(
        "Embalagem",
        secondary=lote_embalagem,
        back_populates="lotes",
        lazy="dynamic",
    )

    # Índices compostos para consultas frequentes
    __table_args__ = (
        CheckConstraint("quantidade_kg > 0", name="ck_lote_colheita_quantidade_kg_positivo"),
        ForeignKeyConstraint(
            ["pomar_id", "organizacao_id"],
            ["pomar.id", "pomar.organizacao_id"],
            name="fk_lote_colheita_pomar_organizacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "organizacao_id", name="uq_lote_colheita_id_organizacao"),
        Index("ix_lote_pomar_data", "pomar_id", "data_colheita"),
        Index("ix_lote_colheita_variedade", "variedade"),
        Index("ix_lote_colheita_organizacao_pomar_data", "organizacao_id", "pomar_id"),
    )

    def __repr__(self) -> str:
        return f"<LoteColheita {self.id} - {self.variedade} - {self.quantidade_kg}kg>"
