"""Embarque model."""

import uuid
from datetime import date
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import CheckConstraint, Date, Enum, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .associations import embarque_pedido
from .base import Base, TimestampMixin
from .enums import StatusEmbarque

if TYPE_CHECKING:
    from .documento_exportacao import DocumentoExportacao
    from .embalagem import Embalagem
    from .funcionario import Funcionario
    from .pedido import Pedido


class Embarque(Base, TimestampMixin):
    """Embarque de exportação (container).

    Um embarque contém várias embalagens.
    Um embarque pode atender vários pedidos (N:N).
    Um embarque possui vários documentos de exportação.
    Um funcionário é responsável pelo embarque.

    Atributos:
        id: Identificador único (UUID).
        data_saida: Data de saída do embarque.
        data_prevista_chegada: Data prevista de chegada.
        transportadora: Nome da transportadora.
        navio_rota: Navio ou rota do embarque.
        status: Status atual do embarque.
        observacoes: Observações adicionais.
        responsavel_id: FK para Funcionario (responsável).
        responsavel: Relacionamento N:1 com Funcionario.
        embalagens: Relacionamento 1:N com Embalagem.
        pedidos: Relacionamento N:N com Pedido via tabela associativa.
        documentos: Relacionamento 1:N com DocumentoExportacao.
    """

    __tablename__ = "embarque"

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

    data_saida: Mapped[
        Annotated[
            date,
            mapped_column(
                Date,
                nullable=False,
                index=True,
            ),
        ]
    ]

    data_prevista_chegada: Mapped[
        Annotated[
            date | None,
            mapped_column(
                Date,
                nullable=True,
            ),
        ]
    ]

    transportadora: Mapped[
        Annotated[
            str,
            mapped_column(
                String(150),
                nullable=False,
            ),
        ]
    ]

    navio_rota: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(150),
                nullable=True,
            ),
        ]
    ]

    status: Mapped[
        Annotated[
            StatusEmbarque,
            mapped_column(
                Enum(StatusEmbarque, native_enum=False, validate_strings=True),
                nullable=False,
                default=StatusEmbarque.PREPARACAO,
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

    responsavel_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                ForeignKey("funcionario.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        ]
    ]

    # Relacionamentos
    responsavel: Mapped["Funcionario"] = relationship(
        "Funcionario",
        back_populates="embarques_responsavel",
    )

    embalagens: Mapped[list["Embalagem"]] = relationship(
        "Embalagem",
        back_populates="embarque",
        lazy="dynamic",
    )

    # N:N com Pedido via tabela associativa
    pedidos: Mapped[list["Pedido"]] = relationship(
        "Pedido",
        secondary=embarque_pedido,
        back_populates="embarques",
        lazy="dynamic",
    )

    documentos: Mapped[list["DocumentoExportacao"]] = relationship(
        "DocumentoExportacao",
        back_populates="embarque",
        lazy="dynamic",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('PREPARACAO', 'EM_TRANSITO', 'ENTREGUE', 'CANCELADO')",
            name="ck_embarque_status_enum",
        ),
        Index("ix_embarque_status_data", "status", "data_saida"),
        Index("ix_embarque_responsavel_data", "responsavel_id", "data_saida"),
    )

    def __repr__(self) -> str:
        return f"<Embarque {self.id} - {self.status.value} - {self.data_saida}>"
