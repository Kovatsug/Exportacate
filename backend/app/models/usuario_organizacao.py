"""UsuarioOrganizacao model — vinculo de acesso em nivel de organizacao.

Um usuario pode participar de **uma ou mais** organizacoes. O papel neste
vinculo define o que ele pode fazer dentro da organizacao (e a extensao das
fazendas que ele enxerga).
"""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import Boolean, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .organizacao import Organizacao
    from .papel import Papel
    from .usuario import Usuario


class UsuarioOrganizacao(Base, TimestampMixin):
    """Participacao de um usuario em uma organizacao.

    Atributos:
        id: Identificador único (UUID).
        usuario_id: FK para Usuario.
        organizacao_id: FK para Organizacao.
        papel_id: FK para Papel (papel do usuario na organizacao).
        ativo: Vinculo desativado mantem o historico, mas nao concede acesso.
    """

    __tablename__ = "usuario_organizacao"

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
        back_populates="organizacoes",
    )

    organizacao: Mapped["Organizacao"] = relationship(
        "Organizacao",
        back_populates="usuarios",
    )

    papel: Mapped["Papel"] = relationship(
        "Papel",
        back_populates="usuarios_organizacao",
    )

    __table_args__ = (
        UniqueConstraint("usuario_id", "organizacao_id", name="uq_usuario_organizacao"),
        Index("ix_usuario_org_organizacao_papel", "organizacao_id", "papel_id"),
    )

    def __repr__(self) -> str:
        return f"<UsuarioOrganizacao {self.usuario_id} - {self.organizacao_id}>"
