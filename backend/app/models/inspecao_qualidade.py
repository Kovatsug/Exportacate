"""InspecaoQualidade model."""

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin
from .enums import ResultadoInspecao

if TYPE_CHECKING:
    from .funcionario import Funcionario
    from .inspecao_atribuicao import InspecaoAtribuicao
    from .lote_colheita import LoteColheita


class InspecaoQualidade(Base, TimestampMixin):
    """Inspeção de qualidade de um lote de colheita.

    Um lote pode ter várias inspeções ao longo do tempo (histórico).
    Um funcionário (inspetor) pode realizar várias inspeções.

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona da inspecao.
        classificacao: Classificação do lote (tamanho, maturação, etc.).
        percentual_defeitos: Percentual de defeitos encontrado (0-100).
        resultado: Resultado da inspeção (APROVADO/REPROVADO).
        observacoes: Observações livres do inspetor.
        data_inspecao: Data da inspeção.
        lote_id: FK para LoteColheita (composta com organizacao_id).
        inspetor_id: FK para Funcionario (inspetor).
        lote: Relacionamento N:1 com LoteColheita.
        inspetor: Relacionamento N:1 com Funcionario.
    """

    __tablename__ = "inspecao_qualidade"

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

    classificacao: Mapped[
        Annotated[
            str,
            mapped_column(
                String(100),
                nullable=False,
            ),
        ]
    ]

    percentual_defeitos: Mapped[
        Annotated[
            Decimal,
            mapped_column(
                Numeric(5, 2),
                nullable=False,
            ),
        ]
    ]

    resultado: Mapped[
        Annotated[
            ResultadoInspecao,
            mapped_column(
                Enum(ResultadoInspecao, native_enum=False, validate_strings=True),
                nullable=False,
            ),
        ]
    ]

    observacoes: Mapped[
        Annotated[
            str | None,
            mapped_column(
                Text,
                nullable=True,
            ),
        ]
    ]

    data_inspecao: Mapped[
        Annotated[
            date,
            mapped_column(
                Date,
                nullable=False,
                index=True,
            ),
        ]
    ]

    lote_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                nullable=False,
                index=True,
            ),
        ]
    ]

    inspetor_id: Mapped[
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
    lote: Mapped["LoteColheita"] = relationship(
        "LoteColheita",
        back_populates="inspecoes",
        foreign_keys="[InspecaoQualidade.lote_id, InspecaoQualidade.organizacao_id]",
    )

    inspetor: Mapped["Funcionario"] = relationship(
        "Funcionario",
        back_populates="inspecoes_realizadas",
        foreign_keys="[InspecaoQualidade.inspetor_id, InspecaoQualidade.organizacao_id]",
        viewonly=True,
    )

    atribuicao: Mapped["InspecaoAtribuicao | None"] = relationship(
        "InspecaoAtribuicao",
        back_populates="inspecao",
        foreign_keys="[InspecaoAtribuicao.inspecao_id, InspecaoAtribuicao.organizacao_id]",
        uselist=False,
        viewonly=True,
    )

    __table_args__ = (
        CheckConstraint(
            "percentual_defeitos >= 0 AND percentual_defeitos <= 100",
            name="ck_inspecao_qualidade_percentual_defeitos_faixa",
        ),
        CheckConstraint(
            "resultado IN ('APROVADO', 'REPROVADO')",
            name="ck_inspecao_qualidade_resultado_enum",
        ),
        ForeignKeyConstraint(
            ["lote_id", "organizacao_id"],
            ["lote_colheita.id", "lote_colheita.organizacao_id"],
            name="fk_inspecao_qualidade_lote_organizacao",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["inspetor_id", "organizacao_id"],
            ["funcionario.id", "funcionario.organizacao_id"],
            name="fk_inspecao_qualidade_inspetor_organizacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "organizacao_id", name="uq_inspecao_qualidade_id_organizacao"),
        Index("ix_inspecao_lote_data", "lote_id", "data_inspecao"),
        Index("ix_inspecao_resultado_data", "resultado", "data_inspecao"),
        Index("ix_inspecao_organizacao_lote_data", "organizacao_id", "lote_id", "data_inspecao"),
    )

    def __repr__(self) -> str:
        return f"<InspecaoQualidade {self.id} - {self.resultado.value}>"
