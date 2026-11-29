"""Funcionario model."""

import uuid
from typing import TYPE_CHECKING, Annotated

from sqlalchemy import CheckConstraint, Enum, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin
from .enums import CargoFuncionario

if TYPE_CHECKING:
    from .embarque import Embarque
    from .inspecao_qualidade import InspecaoQualidade


class Funcionario(Base, TimestampMixin):
    """Funcionário da empresa (inspetor, responsável por embarque).

    Atributos:
        id: Identificador único (UUID).
        nome: Nome completo do funcionário.
        cargo: Cargo do funcionário (enum).
        email: Email corporativo (único).
        telefone: Telefone de contato.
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
                unique=True,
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

    # Relacionamentos
    inspecoes_realizadas: Mapped[list["InspecaoQualidade"]] = relationship(
        "InspecaoQualidade",
        back_populates="inspetor",
        lazy="dynamic",
    )

    embarques_responsavel: Mapped[list["Embarque"]] = relationship(
        "Embarque",
        back_populates="responsavel",
        lazy="dynamic",
    )

    __table_args__ = (
        CheckConstraint(
            "cargo IN ('INSPECTOR', 'RESPONSAVEL_EMBARQUE', 'OUTRO')",
            name="ck_funcionario_cargo_enum",
        ),
        Index("ix_funcionario_cargo_nome", "cargo", "nome"),
    )

    def __repr__(self) -> str:
        return f"<Funcionario {self.nome} - {self.cargo.value}>"
