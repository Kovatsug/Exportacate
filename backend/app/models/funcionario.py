"""Funcionario model."""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin
from .enums import CargoFuncionario

if TYPE_CHECKING:
    from .embarque import Embarque
    from .inspecao_qualidade import InspecaoQualidade
    from .organizacao import Organizacao
    from .usuario import Usuario


class Funcionario(Base, TimestampMixin):
    """Funcionário da empresa (inspetor, responsável por embarque).

    O `Funcionario` e uma ficha de **dominio**: CargoFuncionario descreve a
    funcao da pessoa na operacao (inspetor, responsavel por embarque). O
    **acesso ao sistema** vive em `Usuario` + `UsuarioOrganizacao` /
    `UsuarioFazenda` — eixos separados, para que a mesma pessoa possa ter
    cargos diferentes em organizacoes diferentes.

    Atributos:
        id: Identificador único (UUID).
        organizacao_id: Organizacao dona da ficha.
        nome: Nome completo do funcionário.
        cargo: Cargo do funcionário (enum).
        email: Email corporativo (único dentro da organizacao).
        telefone: Telefone de contato.
        usuario_id: Conta de acesso vinculada (opcional).
        inspecoes_realizadas: Relacionamento 1:N com InspecaoQualidade (como inspetor).
        embarques_responsavel: Relacionamento 1:N com Embarque (como responsável).
    """

    __tablename__ = "funcionario"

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

    cargo: Mapped[
        Annotated[
            CargoFuncionario,
            mapped_column(
                Enum(CargoFuncionario, native_enum=False, validate_strings=True),
                nullable=False,
                default=CargoFuncionario.OUTRO,
            ),
        ]
    ]

    email: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(150),
                nullable=True,
                index=True,
            ),
        ]
    ]

    telefone: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(30),
                nullable=True,
            ),
        ]
    ]

    usuario_id: Mapped[
        Annotated[
            str | None,
            mapped_column(
                String(36),
                ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=True,
                unique=True,
                index=True,
            ),
        ]
    ]

    # Relacionamentos
    organizacao: Mapped["Organizacao"] = relationship(
        "Organizacao",
        back_populates="funcionarios",
    )

    usuario: Mapped["Usuario | None"] = relationship(
        "Usuario",
        back_populates="funcionario",
    )

    inspecoes_realizadas: Mapped[list["InspecaoQualidade"]] = relationship(
        "InspecaoQualidade",
        foreign_keys="[InspecaoQualidade.inspetor_id, InspecaoQualidade.organizacao_id]",
        lazy="dynamic",
        # Somente leitura: `organizacao_id` e escrito pelo vinculo
        # (`InspecaoQualidade.lote`) e pela FK composta do inspetor — escrever
        # por aqui conflitaria com os demais relacionamentos.
        viewonly=True,
    )

    embarques_responsavel: Mapped[list["Embarque"]] = relationship(
        "Embarque",
        foreign_keys="[Embarque.responsavel_id, Embarque.organizacao_id]",
        lazy="dynamic",
    )

    __table_args__ = (
        CheckConstraint(
            "cargo IN ('INSPECTOR', 'RESPONSAVEL_EMBARQUE', 'OUTRO')",
            name="ck_funcionario_cargo_enum",
        ),
        UniqueConstraint("id", "organizacao_id", name="uq_funcionario_id_organizacao"),
        UniqueConstraint("organizacao_id", "email", name="uq_funcionario_organizacao_email"),
        Index("ix_funcionario_cargo_nome", "cargo", "nome"),
        Index("ix_funcionario_organizacao_cargo_nome", "organizacao_id", "cargo", "nome"),
    )

    def __repr__(self) -> str:
        return f"<Funcionario {self.nome} - {self.cargo.value}>"
