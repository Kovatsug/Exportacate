"""Servico de Funcionario (inspetores e responsaveis por embarque)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast

from sqlalchemy import func, or_, select
from sqlalchemy.orm import InstrumentedAttribute

from app import db
from app.auth.escopo import filtro_organizacao
from app.exceptions import BusinessRuleError, ConflictError, ValidationError
from app.models import Embarque, Funcionario, InspecaoQualidade
from app.models.enums import CargoFuncionario
from app.schemas.validation import get_enum, get_str, reject_unknown
from app.serializers import serialize_funcionario
from app.services.base import BaseService
from app.utils.query import apply_sort, paginate

CAMPOS = ("nome", "cargo", "email", "telefone")

ORDENACAO: dict[str, InstrumentedAttribute[Any]] = {
    "nome": Funcionario.nome,
    "cargo": Funcionario.cargo,
    "created_at": Funcionario.created_at,
}


def _validar_email(email: str | None) -> str | None:
    """Valida formato basico de e-mail (sem dependencias externas)."""
    if email is None:
        return None
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise ValidationError(
            "Campo 'email' deve ser um e-mail valido.",
            details={"email": "E-mail invalido."},
        )
    return email


class FuncionarioService(BaseService):
    """Regras de negocio do funcionario."""

    model = Funcionario

    #: Funcionarios sao dados de escopo organizacao.
    escopo_fazenda = False

    @classmethod
    def _contadores(cls, funcionario_ids: Sequence[str]) -> dict[str, dict[str, int]]:
        if not funcionario_ids:
            return {}
        inspecoes = dict(
            db.session.execute(
                select(InspecaoQualidade.inspetor_id, func.count())
                .where(
                    InspecaoQualidade.inspetor_id.in_(funcionario_ids),
                    filtro_organizacao(InspecaoQualidade.organizacao_id),
                )
                .group_by(InspecaoQualidade.inspetor_id)
            ).all()
        )
        embarques = dict(
            db.session.execute(
                select(Embarque.responsavel_id, func.count())
                .where(
                    Embarque.responsavel_id.in_(funcionario_ids),
                    filtro_organizacao(Embarque.organizacao_id),
                )
                .group_by(Embarque.responsavel_id)
            ).all()
        )
        return {
            funcionario_id: {
                "inspecoes_count": int(inspecoes.get(funcionario_id, 0)),
                "embarques_count": int(embarques.get(funcionario_id, 0)),
            }
            for funcionario_id in funcionario_ids
        }

    @classmethod
    def _email_em_uso(cls, email: str | None, ignorar_id: str | None = None) -> bool:
        if not email:
            return False
        consulta = select(Funcionario.id).where(
            Funcionario.email == email,
            Funcionario.organizacao_id == cls.organizacao_id(),
        )
        if ignorar_id:
            consulta = consulta.where(Funcionario.id != ignorar_id)
        return db.session.execute(consulta).first() is not None

    @classmethod
    def listar(
        cls,
        *,
        cargo: str | None = None,
        q: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        consulta = cls.base_query()

        if cargo:
            consulta = consulta.where(
                Funcionario.cargo
                == cast(
                    CargoFuncionario,
                    get_enum({"cargo": cargo}, "cargo", CargoFuncionario),
                )
            )
        if q:
            termo = f"%{q.strip()}%"
            consulta = consulta.where(
                or_(
                    Funcionario.nome.ilike(termo),
                    Funcionario.email.ilike(termo),
                )
            )

        consulta = apply_sort(
            consulta,
            Funcionario,
            ORDENACAO,
            sort=sort,
            order=order,
            default="nome",
        )
        itens, meta = paginate(consulta, page, per_page)
        contadores = cls._contadores([funcionario.id for funcionario in itens])
        return [
            serialize_funcionario(funcionario, **contadores.get(funcionario.id, {}))
            for funcionario in itens
        ], meta

    @classmethod
    def obter(cls, funcionario_id: str) -> dict[str, Any]:
        funcionario = cls.get_or_404(funcionario_id, message="Funcionario nao encontrado.")
        contadores = cls._contadores([funcionario.id]).get(funcionario.id, {})
        return serialize_funcionario(funcionario, **contadores)

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        nome = cast(str, get_str(dados, "nome", min_length=1, max_length=150))
        cargo = cast(CargoFuncionario, get_enum(dados, "cargo", CargoFuncionario))
        email = _validar_email(
            get_str(dados, "email", required=False, default=None, max_length=150)
        )
        if cls._email_em_uso(email):
            raise ConflictError(
                "Ja existe um funcionario com esse e-mail.",
                details={"email": "E-mail ja cadastrado."},
            )

        funcionario = Funcionario(
            organizacao_id=cls.organizacao_id(),
            nome=nome,
            cargo=cargo,
            email=email,
            telefone=get_str(dados, "telefone", required=False, default=None, max_length=30),
        )
        db.session.add(funcionario)
        db.session.commit()
        return serialize_funcionario(funcionario)

    @classmethod
    def atualizar(cls, funcionario_id: str, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        funcionario = cls.get_or_404(funcionario_id, message="Funcionario nao encontrado.")

        if "nome" in dados:
            funcionario.nome = cast(str, get_str(dados, "nome", min_length=1, max_length=150))
        if "cargo" in dados:
            cargo = cast(CargoFuncionario, get_enum(dados, "cargo", CargoFuncionario))
            cls._validar_mudanca_cargo(funcionario, cargo)
            funcionario.cargo = cargo
        if "email" in dados:
            email = _validar_email(
                get_str(dados, "email", required=False, default=None, max_length=150)
            )
            if cls._email_em_uso(email, ignorar_id=funcionario.id):
                raise ConflictError(
                    "Ja existe um funcionario com esse e-mail.",
                    details={"email": "E-mail ja cadastrado."},
                )
            funcionario.email = email
        if "telefone" in dados:
            funcionario.telefone = get_str(
                dados, "telefone", required=False, default=None, max_length=30
            )

        db.session.commit()
        contadores = cls._contadores([funcionario.id]).get(funcionario.id, {})
        return serialize_funcionario(funcionario, **contadores)

    @classmethod
    def _validar_mudanca_cargo(cls, funcionario: Funcionario, novo_cargo: CargoFuncionario) -> None:
        """Impede alterar o cargo de quem ja possui historico de inspections/embarques."""
        if novo_cargo is funcionario.cargo:
            return
        if funcionario.cargo is CargoFuncionario.INSPECTOR:
            inspecoes = db.session.execute(
                select(func.count())
                .select_from(InspecaoQualidade)
                .where(
                    InspecaoQualidade.inspetor_id == funcionario.id,
                    filtro_organizacao(InspecaoQualidade.organizacao_id),
                )
            ).scalar_one()
            if inspecoes:
                raise BusinessRuleError(
                    "Nao e possivel alterar o cargo de um inspetor que ja registrou inspecoes.",
                    details={"cargo": f"{inspecoes} inspecao(oes) registradas."},
                )
        if funcionario.cargo is CargoFuncionario.RESPONSAVEL_EMBARQUE:
            embarques = db.session.execute(
                select(func.count())
                .select_from(Embarque)
                .where(
                    Embarque.responsavel_id == funcionario.id,
                    filtro_organizacao(Embarque.organizacao_id),
                )
            ).scalar_one()
            if embarques:
                raise BusinessRuleError(
                    "Nao e possivel alterar o cargo de um responsavel que ja tem embarques.",
                    details={"cargo": f"{embarques} embarque(s) sob responsabilidade."},
                )

    @classmethod
    def excluir(cls, funcionario_id: str) -> None:
        funcionario = cls.get_or_404(funcionario_id, message="Funcionario nao encontrado.")
        inspecoes = db.session.execute(
            select(func.count())
            .select_from(InspecaoQualidade)
            .where(
                InspecaoQualidade.inspetor_id == funcionario.id,
                filtro_organizacao(InspecaoQualidade.organizacao_id),
            )
        ).scalar_one()
        if inspecoes:
            raise ConflictError(
                "Funcionario possui inspecoes registradas e nao pode ser excluido.",
                details={"inspecoes": int(inspecoes)},
            )
        embarques = db.session.execute(
            select(func.count())
            .select_from(Embarque)
            .where(
                Embarque.responsavel_id == funcionario.id,
                filtro_organizacao(Embarque.organizacao_id),
            )
        ).scalar_one()
        if embarques:
            raise ConflictError(
                "Funcionario possui embarques sob responsabilidade e nao pode ser excluido.",
                details={"embarques": int(embarques)},
            )
        db.session.delete(funcionario)
        db.session.commit()

    @classmethod
    def listar_inspecoes(cls, funcionario_id: str) -> list[dict[str, Any]]:
        from app.serializers import serialize_inspecao

        funcionario = cls.get_or_404(funcionario_id, message="Funcionario nao encontrado.")
        inspecoes = (
            db.session.execute(
                select(InspecaoQualidade)
                .where(
                    InspecaoQualidade.inspetor_id == funcionario.id,
                    filtro_organizacao(InspecaoQualidade.organizacao_id),
                )
                .order_by(InspecaoQualidade.data_inspecao.desc())
            )
            .scalars()
            .all()
        )
        return [
            serialize_inspecao(inspecao, inspetor_nome=funcionario.nome) for inspecao in inspecoes
        ]

    @classmethod
    def listar_embarques(cls, funcionario_id: str) -> list[dict[str, Any]]:
        from app.serializers import serialize_embarque

        funcionario = cls.get_or_404(funcionario_id, message="Funcionario nao encontrado.")
        embarques = (
            db.session.execute(
                select(Embarque)
                .where(
                    Embarque.responsavel_id == funcionario.id,
                    filtro_organizacao(Embarque.organizacao_id),
                )
                .order_by(Embarque.data_saida.desc())
            )
            .scalars()
            .all()
        )
        return [
            serialize_embarque(embarque, responsavel_nome=funcionario.nome)
            for embarque in embarques
        ]
