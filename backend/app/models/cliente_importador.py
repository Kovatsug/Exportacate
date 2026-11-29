"""ClienteImportador model."""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .pedido import Pedido


class ClienteImportador(Base, TimestampMixin):
    """Cliente importador (empresa compradora no exterior).

    Atributos:
        id: Identificador único (UUID).
        nome: Nome da empresa importadora.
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

    nome: Mapped[
        Annotated[
            str,
            mapped_column(
                String(150),
                nullable=False,
                unique=True,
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
    pedidos: Mapped[list["Pedido"]] = relationship(
        "Pedido",
        back_populates="cliente",
        lazy="dynamic",
    )

    __table_args__ = (Index("ix_cliente_pais_nome", "pais", "nome"),)

    def __repr__(self) -> str:
        return f"<ClienteImportador {self.nome} - {self.pais}>"
