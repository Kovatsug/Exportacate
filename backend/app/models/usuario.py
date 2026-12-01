"""Usuario model — identidade de acesso ao sistema.

`Usuario` e a **conta de login** (e-mail + senha). E uma entidade distinta do
dominio: um `Funcionario` (inspetor, responsavel por embarque) pode ou nao ter
uma conta de acesso, e um administrador da plataforma nao e necessariamente um
funcionario de nenhuma exportadora.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import Boolean, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .funcionario import Funcionario
    from .sessao import Sessao
    from .usuario_fazenda import UsuarioFazenda
    from .usuario_organizacao import UsuarioOrganizacao
    from .usuario_plataforma import UsuarioPlataforma


class Usuario(Base, TimestampMixin):
    """Conta de acesso ao Exportacate.

    Atributos:
        id: Identificador único (UUID).
        nome: Nome do usuario.
        email: E-mail de login (único em toda a plataforma).
        senha_hash: Hash da senha (nunca a senha em claro).
        ativo: Usuario desativado nao consegue autenticar.
        deve_trocar_senha: Indica que a senha precisa ser trocada no proximo acesso.
        ultimo_login_em: Data/hora do ultimo login bem-sucedido.
        senha_alterada_em: Data/hora da ultima troca de senha.
        token_recuperacao_hash: Hash do token de recuperacao de senha (quando existe).
        token_recuperacao_expira_em: Validade do token de recuperacao.
    """

    __tablename__ = "usuario"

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
            ),
        ]
    ]

    email: Mapped[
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

    senha_hash: Mapped[
        Annotated[
            str,
            mapped_column(
                String(255),
                nullable=False,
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

    deve_trocar_senha: Mapped[
        Annotated[
            bool,
            mapped_column(
                Boolean,
                nullable=False,
                default=False,
            ),
        ]
    ]

    ultimo_login_em: Mapped[
        Annotated[
            datetime | None,
            mapped_column(
                DateTime(timezone=True),
                nullable=True,
            ),
        ]
    ]

    senha_alterada_em: Mapped[
        Annotated[
            datetime | None,
            mapped_column(
                DateTime(timezone=True),
                nullable=True,
            ),
        ]
    ]

    token_recuperacao_hash: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(64),
                nullable=True,
                index=True,
            ),
        ]
    ]

    token_recuperacao_expira_em: Mapped[
        Annotated[
            datetime | None,
            mapped_column(
                DateTime(timezone=True),
                nullable=True,
            ),
        ]
    ]

    # Relacionamentos
    organizacoes: Mapped[list["UsuarioOrganizacao"]] = relationship(
        "UsuarioOrganizacao",
        back_populates="usuario",
        lazy="dynamic",
    )

    fazendas: Mapped[list["UsuarioFazenda"]] = relationship(
        "UsuarioFazenda",
        back_populates="usuario",
        lazy="dynamic",
    )

    sessoes: Mapped[list["Sessao"]] = relationship(
        "Sessao",
        back_populates="usuario",
        lazy="dynamic",
    )

    vinculo_plataforma: Mapped["UsuarioPlataforma | None"] = relationship(
        "UsuarioPlataforma",
        back_populates="usuario",
        uselist=False,
    )

    funcionario: Mapped["Funcionario | None"] = relationship(
        "Funcionario",
        back_populates="usuario",
        uselist=False,
    )

    __table_args__ = (Index("ix_usuario_ativo_nome", "ativo", "nome"),)

    def __repr__(self) -> str:
        return f"<Usuario {self.email}>"
