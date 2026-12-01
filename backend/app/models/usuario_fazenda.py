"""UsuarioFazenda model — vinculo de acesso em nivel de fazenda.

O vinculo liga um usuario a uma fazenda **dentro de uma organizacao** e define
o papel do usuario naquela fazenda (gerente, operador, inspetor). A FK
composta `(fazenda_id, organizacao_id)` impede que um vinculo aponte para uma
fazenda de outra organizacao.
"""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import (
    Boolean,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .fazenda import Fazenda
    from .organizacao import Organizacao
    from .papel import Papel
    from .usuario import Usuario


class UsuarioFazenda(Base, TimestampMixin):
    """Acesso de um usuario a uma fazenda.

    Atributos:
        id: Identificador único (UUID).
        usuario_id: FK para Usuario.
        organizacao_id: FK para Organizacao.
        fazenda_id: FK para Fazenda (composta com organizacao_id).
        papel_id: FK para Papel (papel do usuario na fazenda).
        ativo: Vinculo desativado mantem o historico, mas nao concede acesso.
    """

    __tablename__ = "usuario_fazenda"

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

    usuario_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                ForeignKey("usuario.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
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

    fazenda_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                nullable=False,
                index=True,
            ),
        ]
    ]

    papel_id: Mapped[
        Annotated[
            str,
            mapped_column(
                String(36),
                ForeignKey("papel.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        ]
    ]

    ativo: Mapped[
        Annotated[
            bool,
            mapped_column(
                Boolean,
                nullable=False,
                default=True,
            ),
        ]
    ]

    # Relacionamentos
    usuario: Mapped["Usuario"] = relationship(
        "Usuario",
        back_populates="fazendas",
    )

    organizacao: Mapped["Organizacao"] = relationship(
        "Organizacao",
        back_populates="vinculos_fazenda",
        # Somente leitura: `organizacao_id` e escrito pelo vinculo
        # (`UsuarioFazenda.fazenda`, via FK composta). Escrever por aqui
        # conflitaria com o vinculo da fazenda.
        viewonly=True,
    )

    fazenda: Mapped["Fazenda"] = relationship(
        "Fazenda",
        back_populates="usuarios",
        foreign_keys="[UsuarioFazenda.fazenda_id, UsuarioFazenda.organizacao_id]",
    )

    papel: Mapped["Papel"] = relationship(
        "Papel",
        back_populates="usuarios_fazenda",
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["fazenda_id", "organizacao_id"],
            ["fazenda.id", "fazenda.organizacao_id"],
            name="fk_usuario_fazenda_fazenda_organizacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("usuario_id", "fazenda_id", name="uq_usuario_fazenda"),
        Index("ix_usuario_fazenda_organizacao_fazenda", "organizacao_id", "fazenda_id"),
    )

    def __repr__(self) -> str:
        return f"<UsuarioFazenda {self.usuario_id} - {self.fazenda_id}>"
