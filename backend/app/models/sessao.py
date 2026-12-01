"""Sessao model — sessao de autenticacao (token opaco revogavel).

A sessao e identificada por um token **opaco** gerado no servidor. No banco
guarda-se apenas o **hash** do token (SHA-256): quem ler o banco nao consegue
usar a sessao. Isso permite revogacao imediata (logout, desativacao do
usuario, troca de senha) — algo que tokens JWT autocontidos nao oferecem sem
uma lista de revogacao.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .organizacao import Organizacao
    from .usuario import Usuario


class Sessao(Base, TimestampMixin):
    """Sessao ativa de um usuario.

    Atributos:
        id: Identificador único (UUID).
        usuario_id: FK para Usuario.
        token_hash: SHA-256 do token (único).
        organizacao_ativa_id: Organizacao ativa no momento da emissao.
        expira_em: Validade absoluta da sessao.
        revogada_em: Instante da revogacao (logout / troca de senha).
        ultimo_uso_em: Ultima atividade registrada.
        ip: Endereco IP de origem (auditoria).
        user_agent: User-Agent do cliente (auditoria).
    """

    __tablename__ = "sessao"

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

    token_hash: Mapped[
        Annotated[
            str,
            mapped_column(
                String(64),
                nullable=False,
                unique=True,
                index=True,
            ),
        ]
    ]

    organizacao_ativa_id: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(36),
                ForeignKey("organizacao.id", ondelete="RESTRICT"),
                nullable=True,
                index=True,
            ),
        ]
    ]

    expira_em: Mapped[
        Annotated[
            datetime,
            mapped_column(
                DateTime(timezone=True),
                nullable=False,
                index=True,
            ),
        ]
    ]

    revogada_em: Mapped[
        Annotated[
            datetime | None,
            mapped_column(
                DateTime(timezone=True),
                nullable=True,
            ),
        ]
    ]

    ultimo_uso_em: Mapped[
        Annotated[
            datetime | None,
            mapped_column(
                DateTime(timezone=True),
                nullable=True,
            ),
        ]
    ]

    ip: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(45),
                nullable=True,
            ),
        ]
    ]

    user_agent: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(255),
                nullable=True,
            ),
        ]
    ]

    # Relacionamentos
    usuario: Mapped["Usuario"] = relationship(
        "Usuario",
        back_populates="sessoes",
    )

    organizacao_ativa: Mapped["Organizacao | None"] = relationship(
        "Organizacao",
    )

    __table_args__ = (Index("ix_sessao_usuario_expira", "usuario_id", "expira_em"),)

    def __repr__(self) -> str:
        return f"<Sessao {self.usuario_id} - expira {self.expira_em}>"
