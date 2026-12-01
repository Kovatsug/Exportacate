"""InspecaoAtribuicao model — atribuicao individual de inspecoes.

Distingue as tres responsabilidades exigidas pelo dominio:

- `responsavel_id`: **usuario** responsavel por realizar a inspecao;
- `atribuida_por_id`: **usuario** que atribuiu a inspecao;
- `InspecaoQualidade.inspetor_id`: **funcionario** que efetivamente realizou
  e registrou a inspecao ( historico do que aconteceu ).

A atribuicao e a "tarefa pendente"; a inspecao e o "resultado registrado".
"""

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin
from .enums import StatusAtribuicao

if TYPE_CHECKING:
    from .inspecao_qualidade import InspecaoQualidade
    from .lote_colheita import LoteColheita
    from .usuario import Usuario


class InspecaoAtribuicao(Base, TimestampMixin):
    """Tarefa de inspecao atribuida a um usuario.

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona da atribuicao.
        lote_id: Lote a ser inspecionado.
        responsavel_id: Usuario responsavel pela realizacao.
        atribuida_por_id: Usuario que fez a atribuicao.
        status: PENDENTE, CONCLUIDA ou CANCELADA.
        prazo: Data limite sugerida para a realizacao.
        conclusao_em: Instante da conclusao.
        inspecao_id: Inspecao gerada pela conclusao (quando houver).
        observacoes: Orientacoes registradas na atribuicao.
    """

    __tablename__ = "inspecao_atribuicao"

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

    responsavel_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        ]
    ]

    atribuida_por_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        ]
    ]

    status: Mapped[
        Annotated[
            StatusAtribuicao,
            mapped_column(
                Enum(StatusAtribuicao, native_enum=False, validate_strings=True),
                nullable=False,
                default=StatusAtribuicao.PENDENTE,
                index=True,
            ),
        ]
    ]

    prazo: Mapped[
        Annotated[
            date | None,
            mapped_column(
                Date,
                nullable=True,
            ),
        ]
    ]

    conclusao_em: Mapped[
        Annotated[
            datetime | None,
            mapped_column(
                DateTime(timezone=True),
                nullable=True,
            ),
        ]
    ]

    inspecao_id: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(36),
                nullable=True,
                unique=True,
                index=True,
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

    # Relacionamentos
    responsavel: Mapped["Usuario"] = relationship(
        "Usuario",
        foreign_keys="[InspecaoAtribuicao.responsavel_id]",
    )

    atribuida_por: Mapped["Usuario"] = relationship(
        "Usuario",
        foreign_keys="[InspecaoAtribuicao.atribuida_por_id]",
    )

    lote: Mapped["LoteColheita"] = relationship(
        "LoteColheita",
        back_populates="atribuicoes",
        foreign_keys="[InspecaoAtribuicao.lote_id, InspecaoAtribuicao.organizacao_id]",
        viewonly=True,
    )

    inspecao: Mapped["InspecaoQualidade | None"] = relationship(
        "InspecaoQualidade",
        back_populates="atribuicao",
        foreign_keys="[InspecaoAtribuicao.inspecao_id, InspecaoAtribuicao.organizacao_id]",
        uselist=False,
        viewonly=True,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["lote_id", "organizacao_id"],
            ["lote_colheita.id", "lote_colheita.organizacao_id"],
            name="fk_inspecao_atribuicao_lote_organizacao",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["inspecao_id", "organizacao_id"],
            ["inspecao_qualidade.id", "inspecao_qualidade.organizacao_id"],
            name="fk_inspecao_atribuicao_inspecao_organizacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "lote_id",
            "responsavel_id",
            name="uq_inspecao_atribuicao_lote_responsavel",
        ),
        Index(
            "ix_inspecao_atribuicao_responsavel_status",
            "responsavel_id",
            "status",
        ),
        Index("ix_inspecao_atribuicao_organizacao_status", "organizacao_id", "status"),
    )

    def __repr__(self) -> str:
        return f"<InspecaoAtribuicao {self.lote_id} - {self.status.value}>"
