"""DocumentoExportacao model."""

import uuid
from datetime import date
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin
from .enums import TipoDocumentoExportacao

if TYPE_CHECKING:
    from .embarque import Embarque


class DocumentoExportacao(Base, TimestampMixin):
    """Documento de exportação vinculado a um embarque.

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona do documento.
        tipo: Tipo do documento (CERTIFICADO_FITOSSANITARIO, INVOICE, NOTA_FISCAL).
        numero: Número do documento.
        data_emissao: Data de emissão do documento.
        data_validade: Data de validade (se aplicável).
        arquivo_url: URL ou caminho do arquivo do documento.
        embarque_id: FK para Embarque (composta com organizacao_id).
        embarque: Relacionamento N:1 com Embarque.
    """

    __tablename__ = "documento_exportacao"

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
            TipoDocumentoExportacao,
            mapped_column(
                Enum(TipoDocumentoExportacao, native_enum=False, validate_strings=True),
                nullable=False,
                index=True,
            ),
        ]
    ]

    numero: Mapped[
        Annotated[
            str,
            mapped_column(
                String(100),
                nullable=False,
            ),
        ]
    ]

    data_emissao: Mapped[
        Annotated[
            date,
            mapped_column(
                Date,
                nullable=False,
                index=True,
            ),
        ]
    ]

    data_validade: Mapped[
        Annotated[
            date | None,
            mapped_column(
                Date,
                nullable=True,
            ),
        ]
    ]

    arquivo_url: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(500),
                nullable=True,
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
        back_populates="documentos",
        foreign_keys="[DocumentoExportacao.embarque_id, DocumentoExportacao.organizacao_id]",
    )

    __table_args__ = (
        CheckConstraint(
            "tipo IN ('CERTIFICADO_FITOSSANITARIO', 'INVOICE', 'NOTA_FISCAL')",
            name="ck_documento_exportacao_tipo_enum",
        ),
        ForeignKeyConstraint(
            ["embarque_id", "organizacao_id"],
            ["embarque.id", "embarque.organizacao_id"],
            name="fk_documento_exportacao_embarque_organizacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "organizacao_id", name="uq_documento_exportacao_id_organizacao"),
        # O numero do documento e unico **por organizacao e tipo**: sem esta
        # constraint, duas requisicoes simultaneas com o mesmo numero
        # passariam ambas pela validacao do servico e gravariam dois
        # documentos iguais (a verificacao do servico e um
        # `check-then-act`, que nao e atomico).
        UniqueConstraint(
            "organizacao_id",
            "tipo",
            "numero",
            name="uq_documento_exportacao_organizacao_tipo_numero",
        ),
        Index("ix_documento_embarque_tipo", "embarque_id", "tipo"),
        Index("ix_documento_numero_tipo", "numero", "tipo"),
        Index("ix_documento_organizacao_embarque", "organizacao_id", "embarque_id"),
    )

    def __repr__(self) -> str:
        return f"<DocumentoExportacao {self.tipo.value} - {self.numero}>"
