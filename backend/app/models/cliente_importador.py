"""ClienteImportador model."""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .organizacao import Organizacao
    from .pedido import Pedido


class ClienteImportador(Base, TimestampMixin):
    """Cliente importador (empresa compradora no exterior).

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona do cliente.
        nome: Nome da empresa importadora (único dentro da organizacao).
        pais: País de origem.
        contato_nome: Nome do contato na empresa.
        contato_email: Email do contato.
        contato_telefone: Telefone do contato.
        endereco: Endereço completo.
        pedidos: Relacionamento 1:N com Pedido.
    """

    __tablename__ = "cliente_importador"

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
                ForeignKey("organizacao.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        ]
    ]

    nome: Mapped[
        Annotated[
            str,
            mapped_column(
                String(150),
                nullable=False,
                index=True,
            ),
        ]
    ]

    pais: Mapped[
        Annotated[
            str,
            mapped_column(
                String(100),
                nullable=False,
                index=True,
            ),
        ]
    ]

    contato_nome: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(150),
                nullable=True,
            ),
        ]
    ]

    contato_email: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(150),
                nullable=True,
            ),
        ]
    ]

    contato_telefone: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(30),
                nullable=True,
            ),
        ]
    ]

    endereco: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(500),
                nullable=True,
            ),
        ]
    ]

    # Relacionamentos
    organizacao: Mapped["Organizacao"] = relationship(
        "Organizacao",
        back_populates="clientes",
    )

    pedidos: Mapped[list["Pedido"]] = relationship(
        "Pedido",
        back_populates="cliente",
        lazy="dynamic",
        foreign_keys="[Pedido.cliente_id, Pedido.organizacao_id]",
    )

    __table_args__ = (
        UniqueConstraint("id", "organizacao_id", name="uq_cliente_importador_id_organizacao"),
        UniqueConstraint("organizacao_id", "nome", name="uq_cliente_importador_organizacao_nome"),
        Index("ix_cliente_pais_nome", "pais", "nome"),
        Index("ix_cliente_organizacao_nome", "organizacao_id", "nome"),
    )

    def __repr__(self) -> str:
        return f"<ClienteImportador {self.nome} - {self.pais}>"
