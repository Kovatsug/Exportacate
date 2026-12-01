"""Organizacao model — raiz do tenant (multi-tenancy).

A `Organizacao` representa a empresa cliente do Exportacate (a exportadora).
Todo dado de negocio pertence a exatamente uma organizacao: e o que garante o
isolamento entre empresas que usam a mesma plataforma.
"""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import Boolean, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .cliente_importador import ClienteImportador
    from .fazenda import Fazenda
    from .funcionario import Funcionario
    from .usuario_fazenda import UsuarioFazenda
    from .usuario_organizacao import UsuarioOrganizacao


class Organizacao(Base, TimestampMixin):
    """Empresa (organizacao) que usa o Exportacate.

    Atributos:
        id: Identificador único (UUID).
        nome: Nome da organizacao.
        slug: Identificador curto e único (usado em URLs e no seed).
        documento: CNPJ/CPF da organizacao (opcional).
        ativo: Organizacao desativada não recebe novas operações.
    """

    __tablename__ = "organizacao"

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

    slug: Mapped[
        Annotated[
            str,
            mapped_column(
                String(80),
                nullable=False,
                unique=True,
                index=True,
            ),
        ]
    ]

    documento: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(20),
                nullable=True,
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
    usuarios: Mapped[list["UsuarioOrganizacao"]] = relationship(
        "UsuarioOrganizacao",
        back_populates="organizacao",
        lazy="dynamic",
    )

    vinculos_fazenda: Mapped[list["UsuarioFazenda"]] = relationship(
        "UsuarioFazenda",
        back_populates="organizacao",
        lazy="dynamic",
        # Somente leitura: `usuario_fazenda.organizacao_id` e escrito pelo
        # vinculo da fazenda (FK composta). Escrever por aqui conflitaria
        # com `Fazenda.usuarios`.
        viewonly=True,
    )

    fazendas: Mapped[list["Fazenda"]] = relationship(
        "Fazenda",
        back_populates="organizacao",
        lazy="dynamic",
    )

    funcionarios: Mapped[list["Funcionario"]] = relationship(
        "Funcionario",
        back_populates="organizacao",
        lazy="dynamic",
    )

    clientes: Mapped[list["ClienteImportador"]] = relationship(
        "ClienteImportador",
        back_populates="organizacao",
        lazy="dynamic",
    )

    __table_args__ = (Index("ix_organizacao_ativo_nome", "ativo", "nome"),)

    def __repr__(self) -> str:
        return f"<Organizacao {self.nome} - {self.slug}>"
