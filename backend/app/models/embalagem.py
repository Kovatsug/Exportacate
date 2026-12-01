"""Embalagem model."""

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .associations import lote_embalagem
from .base import Base, TimestampMixin
from .enums import TipoEmbalagem

if TYPE_CHECKING:
    from .embarque import Embarque
    from .lote_colheita import LoteColheita


class Embalagem(Base, TimestampMixin):
    """Embalagem (caixa ou palete) contendo lotes aprovados.

    Uma embalagem pertence a um embarque.
    Uma embalagem pode conter quantidades provenientes de diferentes lotes (N:N).

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona da embalagem.
        tipo: Tipo de embalagem (CAIXA/PALETE).
        peso_total_kg: Peso total da embalagem em kg.
        quantidade_unidades: Quantidade de unidades (caixas) no palete, se aplicável.
        embarque_id: FK para Embarque (composta com organizacao_id).
        embarque: Relacionamento N:1 com Embarque.
        lotes: Relacionamento N:N com LoteColheita via tabela associativa.
    """

    __tablename__ = "embalagem"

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

    tipo: Mapped[
        Annotated[
            TipoEmbalagem,
            mapped_column(
                Enum(TipoEmbalagem, native_enum=False, validate_strings=True),
                nullable=False,
            ),
        ]
    ]

    peso_total_kg: Mapped[
        Annotated[
            Decimal,
            mapped_column(
                Numeric(12, 2),
                nullable=False,
            ),
        ]
    ]

    quantidade_unidades: Mapped[
        Annotated[
            int | None,
            mapped_column(
                nullable=True,
                comment="Número de caixas no palete (apenas para tipo PALETE)",
            ),
        ]
    ]

    embarque_id: Mapped[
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
    embarque: Mapped["Embarque"] = relationship(
        "Embarque",
        back_populates="embalagens",
        foreign_keys="[Embalagem.embarque_id, Embalagem.organizacao_id]",
    )

    # N:N com LoteColheita via tabela associativa
    lotes: Mapped[list["LoteColheita"]] = relationship(
        "LoteColheita",
        secondary=lote_embalagem,
        back_populates="embalagens",
        lazy="dynamic",
    )

    __table_args__ = (
        CheckConstraint("tipo IN ('CAIXA', 'PALETE')", name="ck_embalagem_tipo_enum"),
        # A embalagem nasce com peso 0.00 (sem lotes) e e recalculada pela API.
        CheckConstraint("peso_total_kg >= 0", name="ck_embalagem_peso_total_kg_nao_negativo"),
        ForeignKeyConstraint(
            ["embarque_id", "organizacao_id"],
            ["embarque.id", "embarque.organizacao_id"],
            name="fk_embalagem_embarque_organizacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "organizacao_id", name="uq_embalagem_id_organizacao"),
        Index("ix_embalagem_embarque_tipo", "embarque_id", "tipo"),
        Index("ix_embalagem_organizacao_embarque", "organizacao_id", "embarque_id"),
    )

    def __repr__(self) -> str:
        return f"<Embalagem {self.id} - {self.tipo.value} - {self.peso_total_kg}kg>"
