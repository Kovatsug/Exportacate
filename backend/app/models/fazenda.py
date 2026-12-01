"""Fazenda model."""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .organizacao import Organizacao
    from .pomar import Pomar
    from .usuario_fazenda import UsuarioFazenda


class Fazenda(Base, TimestampMixin):
    """Fazenda parceira produtora de abacate.

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona da fazenda (isolamento de tenant).
        nome: Nome da fazenda (único dentro da organizacao).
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
    organizacao: Mapped["Organizacao"] = relationship(
        "Organizacao",
        back_populates="fazendas",
    )

    pomares: Mapped[list["Pomar"]] = relationship(
        "Pomar",
        back_populates="fazenda",
        lazy="dynamic",
        foreign_keys="[Pomar.fazenda_id, Pomar.organizacao_id]",
    )

    usuarios: Mapped[list["UsuarioFazenda"]] = relationship(
        "UsuarioFazenda",
        back_populates="fazenda",
        lazy="dynamic",
    )

    __table_args__ = (
        UniqueConstraint("id", "organizacao_id", name="uq_fazenda_id_organizacao"),
        UniqueConstraint("organizacao_id", "nome", name="uq_fazenda_organizacao_nome"),
        Index("ix_fazenda_organizacao_nome", "organizacao_id", "nome"),
    )

    def __repr__(self) -> str:
        return f"<Fazenda {self.nome}>"
