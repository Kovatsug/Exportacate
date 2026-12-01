"""UsuarioPlataforma model — vinculo de acesso em nivel de plataforma.

O administrador da plataforma atua no **escopo global** do SaaS (gerencia as
organizacoes clientes). Este vinculo e separado de `UsuarioOrganizacao` de
propósito: mixing os dois niveis permitiria que um administrador de
organizacao se autoelevasse a administrador da plataforma.
"""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import Boolean, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .papel import Papel
    from .usuario import Usuario


class UsuarioPlataforma(Base, TimestampMixin):
    """Administracao global da plataforma.

    Atributos:
        id: Identificador único (UUID).
        usuario_id: FK para Usuario (um usuario pode ter um unico vinculo).
        papel_id: FK para Papel (papel de escopo plataforma).
        ativo: Vinculo desativado mantem o historico, mas nao concede acesso.
    """

    __tablename__ = "usuario_plataforma"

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
                unique=True,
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
        back_populates="vinculo_plataforma",
    )

    papel: Mapped["Papel"] = relationship(
        "Papel",
        back_populates="usuarios_plataforma",
    )

    __table_args__ = (Index("ix_usuario_plataforma_ativo", "ativo"),)

    def __repr__(self) -> str:
        return f"<UsuarioPlataforma {self.usuario_id}>"
