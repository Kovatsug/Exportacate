"""Papel model — catalogo de papeis de acesso (RBAC).

O catalogo e **global** (nao pertence a uma organizacao): os papeis descrevem
funcoes do produto, nao cadastros de uma empresa. O vinculo entre um usuario e
um papel acontece em `UsuarioOrganizacao` (nivel organizacao) e
`UsuarioFazenda` (nivel fazenda).

A traducao de papel -> conjunto de permissoes fica em `app/auth/permissions.py`
(codigo), de modo que a matriz de acesso e versionada e testavel; a tabela
guarda apenas o catalogo e permite desativar um papel sem apagar historico.
"""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import Boolean, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .usuario_fazenda import UsuarioFazenda
    from .usuario_organizacao import UsuarioOrganizacao
    from .usuario_plataforma import UsuarioPlataforma


class Papel(Base, TimestampMixin):
    """Papel de acesso (administrador, gerente, operador, inspetor...).

    Atributos:
        id: Identificador único (UUID).
        codigo: Código estável do papel (ex.: `ADMIN_ORGANIZACAO`).
        nome: Nome legivel do papel.
        nivel: 1 = plataforma, 2 = organizacao, 3 = fazenda.
        escopo: `PLATAFORMA`, `ORGANIZACAO` ou `FAZENDA`.
        ativo: Papel desativado nao pode ser vinculado a novos usuarios.
    """

    __tablename__ = "papel"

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

    codigo: Mapped[
        Annotated[
            str,
            mapped_column(
                String(40),
                nullable=False,
                unique=True,
                index=True,
            ),
        ]
    ]

    nome: Mapped[
        Annotated[
            str,
            mapped_column(
                String(80),
                nullable=False,
            ),
        ]
    ]

    nivel: Mapped[
        Annotated[
            int,
            mapped_column(
                Integer,
                nullable=False,
            ),
        ]
    ]

    escopo: Mapped[
        Annotated[
            str,
            mapped_column(
                String(20),
                nullable=False,
            ),
        ]
    ]

    descricao: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(255),
                nullable=True,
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

    __table_args__ = (Index("ix_papel_nivel_escopo", "nivel", "escopo"),)

    # Relacionamentos
    usuarios_organizacao: Mapped[list["UsuarioOrganizacao"]] = relationship(
        "UsuarioOrganizacao",
        back_populates="papel",
        lazy="dynamic",
    )

    usuarios_fazenda: Mapped[list["UsuarioFazenda"]] = relationship(
        "UsuarioFazenda",
        back_populates="papel",
        lazy="dynamic",
    )

    usuarios_plataforma: Mapped[list["UsuarioPlataforma"]] = relationship(
        "UsuarioPlataforma",
        back_populates="papel",
        lazy="dynamic",
    )

    def __repr__(self) -> str:
        return f"<Papel {self.codigo} - nivel {self.nivel}>"
