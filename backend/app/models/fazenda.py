"""Fazenda model."""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .pomar import Pomar


class Fazenda(Base, TimestampMixin):
    """Fazenda parceira produtora de abacate.

    Atributos:
        id: Identificador único (UUID).
        nome: Nome da fazenda.
        localizacao: Localização (cidade, estado, país).
        produtor_responsavel: Nome do produtor responsável.
        pomares: Relacionamento 1:N com Pomar.
    """

    __tablename__ = "fazenda"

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
            ),
        ]
    ]

    localizacao: Mapped[
        Annotated[
            str,
            mapped_column(
                String(255),
                nullable=False,
            ),
        ]
    ]

    produtor_responsavel: Mapped[
        Annotated[
            str,
            mapped_column(
                String(150),
                nullable=False,
            ),
        ]
    ]

    # Relacionamentos
    pomares: Mapped[list["Pomar"]] = relationship(
        "Pomar",
        back_populates="fazenda",
        lazy="dynamic",
    )

    def __repr__(self) -> str:
        return f"<Fazenda {self.nome}>"
