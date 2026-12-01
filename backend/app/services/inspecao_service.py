"""Servico de Inspecao de Qualidade: historico por lote e regras de rastreabilidade."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import InstrumentedAttribute

from app import db
from app.auth.escopo import (
    buscar_escopado,
    buscar_escopado_para_atualizar,
    filtro_organizacao,
)
from app.exceptions import BusinessRuleError, NotFoundError
from app.models import Funcionario, InspecaoQualidade, LoteColheita
from app.models.enums import CargoFuncionario, ResultadoInspecao
from app.schemas.validation import get_date, get_decimal, get_enum, get_str, reject_unknown
from app.services.base import BaseService
from app.services.quantidades import quantidade_embalada
from app.utils.query import apply_sort, paginate

CAMPOS = (
    "lote_id",
    "inspetor_id",
    "classificacao",
    "percentual_defeitos",
    "resultado",
    "data_inspecao",
    "observacoes",
)

ORDENACAO: dict[str, InstrumentedAttribute[Any]] = {
    "data_inspecao": InspecaoQualidade.data_inspecao,
    "resultado": InspecaoQualidade.resultado,
    "classificacao": InspecaoQualidade.classificacao,
    "percentual_defeitos": InspecaoQualidade.percentual_defeitos,
    "lote_id": InspecaoQualidade.lote_id,
    "inspetor_id": InspecaoQualidade.inspetor_id,
    "created_at": InspecaoQualidade.created_at,
}


class InspecaoService(BaseService):
    """Regras de negocio da Inspecao de Qualidade."""

    model = InspecaoQualidade

    #: As inspecoes seguem o alcance de fazenda do usuario.
    escopo_fazenda = True

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @classmethod
    def listar(
        cls,
        *,
        lote_id: str | None = None,
        inspetor_id: str | None = None,
        resultado: str | None = None,
        data_inicio: str | None = None,
        data_fim: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[InspecaoQualidade], dict[str, int]]:
        """Lista inspecoes com filtros, ordenacao e paginacao."""
        consulta = cls.base_query()
        if lote_id:
            consulta = consulta.where(InspecaoQualidade.lote_id == lote_id.strip())
        if inspetor_id:
            consulta = consulta.where(InspecaoQualidade.inspetor_id == inspetor_id.strip())
        if resultado:
            enum_resultado = cast(
                ResultadoInspecao,
                get_enum({"resultado": resultado}, "resultado", ResultadoInspecao),
            )
            consulta = consulta.where(InspecaoQualidade.resultado == enum_resultado)
        if data_inicio:
            inicio = get_date({"data_inicio": data_inicio}, "data_inicio", required=False)
            consulta = consulta.where(InspecaoQualidade.data_inspecao >= inicio)
        if data_fim:
            fim = get_date({"data_fim": data_fim}, "data_fim", required=False)
            consulta = consulta.where(InspecaoQualidade.data_inspecao <= fim)
        consulta = apply_sort(
            consulta,
            InspecaoQualidade,
            ORDENACAO,
            sort=sort,
            order=order,
            default="data_inspecao",
        )
        return paginate(consulta, page, per_page)

    @classmethod
    def obter(cls, entity_id: str) -> InspecaoQualidade:
        """Busca uma inspecao pelo id ou levanta `NotFoundError`."""
        inspecao: InspecaoQualidade = cls.get_or_404(entity_id, message="Inspecao nao encontrada.")
        return inspecao

    @classmethod
    def contexto(cls, inspecoes: Sequence[InspecaoQualidade]) -> dict[str, dict[str, Any]]:
        """Dados de apoio a serializacao (nome do inspetor)."""
        if not inspecoes:
            return {}
        inspetor_ids = {inspecao.inspetor_id for inspecao in inspecoes}
        nomes = {
            funcionario.id: funcionario.nome
            for funcionario in db.session.execute(
                select(Funcionario).where(
                    Funcionario.id.in_(inspetor_ids),
                    filtro_organizacao(Funcionario.organizacao_id),
                )
            )
            .scalars()
            .all()
        }
        return {
            inspecao.id: {"inspetor_nome": nomes.get(inspecao.inspetor_id)}
            for inspecao in inspecoes
        }

    # ------------------------------------------------------------------
    # Escrita
    # ------------------------------------------------------------------
    @classmethod
    def _lote(cls, lote_id: str) -> LoteColheita:
        """Lote inspecionado (respeitando o escopo do usuario)."""
        lote = buscar_escopado(LoteColheita, lote_id)
        if lote is None:
            raise NotFoundError("Lote nao encontrado.")
        return lote

    @classmethod
    def _lote_bloqueado(cls, lote_id: str) -> LoteColheita:
        """Lote inspecionado com a linha **bloqueada** (`FOR UPDATE`).

        O lock serializa esta operacao com o empacotamento do mesmo lote
        (`EmbalagemService._vincular_lote`, que bloqueia o mesmo lote):
        sem ele, uma inspecao e um empacotamento simultaneos poderiam
        passar ambos na verificacao "o lote ja foi embalado?".
        """
        lote = buscar_escopado_para_atualizar(LoteColheita, lote_id)
        if lote is None:
            raise NotFoundError("Lote nao encontrado.")
        return lote

    @classmethod
    def _inspetor(cls, inspetor_id: str) -> Funcionario:
        """Funcionario inspetor (respeitando o escopo da organizacao)."""
        inspetor = buscar_escopado(Funcionario, inspetor_id)
        if inspetor is None:
            raise NotFoundError("Funcionario inspetor nao encontrado.")
        if inspetor.cargo is not CargoFuncionario.INSPECTOR:
            raise BusinessRuleError(
                f"O funcionario '{inspetor.nome}' nao possui o cargo INSPECTOR.",
                details={"inspetor_id": "Somente inspetores podem registrar inspecoes."},
            )
        return inspetor

    @classmethod
    def _lote_embalado(cls, lote_id: str) -> bool:
        return quantidade_embalada(lote_id) > 0

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> InspecaoQualidade:
        """Registra uma inspecao de qualidade."""
        reject_unknown(dados, CAMPOS)
        lote_id = cast(str, get_str(dados, "lote_id", max_length=36))
        lote = cls._lote_bloqueado(lote_id)
        inspetor_id = cast(str, get_str(dados, "inspetor_id", max_length=36))
        inspetor = cls._inspetor(inspetor_id)
        classificacao = cast(str, get_str(dados, "classificacao", min_length=1, max_length=100))
        percentual = cast(
            Decimal,
            get_decimal(dados, "percentual_defeitos", min_value="0", max_value="100"),
        )
        resultado = cast(ResultadoInspecao, get_enum(dados, "resultado", ResultadoInspecao))
        data_inspecao = cast(date, get_date(dados, "data_inspecao"))
        observacoes = get_str(
            dados, "observacoes", required=False, default=None, min_length=0, nullable=True
        )

        if resultado is ResultadoInspecao.REPROVADO and cls._lote_embalado(lote.id):
            raise BusinessRuleError(
                "Nao e possivel reprovar um lote que ja foi embalado.",
                details={"resultado": "Lote ja embalado nao pode ser reprovado."},
            )
        if cls._lote_embalado(lote.id):
            # Uma nova inspecao mudaria o status derivado do lote e o
            # historico de qualidade da carga ja embalada.
            raise BusinessRuleError(
                "Nao e possivel registrar nova inspecao em um lote que ja foi embalado.",
                details={"lote_id": "Lote ja embalado mantém o historico de inspecao."},
            )

        inspecao = InspecaoQualidade(
            organizacao_id=cls.organizacao_id(),
            lote_id=lote.id,
            inspetor_id=inspetor.id,
            classificacao=classificacao,
            percentual_defeitos=percentual,
            resultado=resultado,
            data_inspecao=data_inspecao,
            observacoes=observacoes,
        )
        db.session.add(inspecao)
        db.session.commit()
        return inspecao

    @classmethod
    def atualizar(cls, entity_id: str, dados: dict[str, Any]) -> InspecaoQualidade:
        """Atualiza uma inspecao (apenas os campos enviados)."""
        inspecao = cls.obter(entity_id)
        reject_unknown(dados, CAMPOS)
        lote_embalado = cls._lote_embalado(inspecao.lote_id)

        if "lote_id" in dados:
            lote = cls._lote(cast(str, get_str(dados, "lote_id", max_length=36)))
            if lote.id != inspecao.lote_id:
                # Mover a inspecao altera o status derivado do lote: bloqueado
                # quando qualquer um dos lotes ja foi embalado.
                if lote_embalado or cls._lote_embalado(lote.id):
                    raise BusinessRuleError(
                        "Nao e possivel mover a inspecao de um lote que ja foi embalado.",
                        details={"lote_id": "Lote ja embalado mantém o historico de inspecao."},
                    )
                inspecao.lote_id = lote.id
        if "inspetor_id" in dados:
            if lote_embalado:
                # A autoria da inspecao faz parte do historico do lote embarcado.
                raise BusinessRuleError(
                    "Nao e possivel alterar o inspetor de uma inspecao de um lote "
                    "que ja foi embalado.",
                    details={"inspetor_id": "Lote ja embalado mantém o inspetor registrado."},
                )
            inspetor = cls._inspetor(cast(str, get_str(dados, "inspetor_id", max_length=36)))
            inspecao.inspetor_id = inspetor.id
        if "classificacao" in dados:
            if lote_embalado:
                raise BusinessRuleError(
                    "Nao e possivel alterar a classificacao de uma inspecao de um lote "
                    "que ja foi embalado.",
                    details={
                        "classificacao": "Lote ja embalado mantém a classificacao registrada."
                    },
                )
            inspecao.classificacao = cast(
                str, get_str(dados, "classificacao", min_length=1, max_length=100)
            )
        if "percentual_defeitos" in dados:
            if lote_embalado:
                raise BusinessRuleError(
                    "Nao e possivel alterar o percentual de defeitos de uma inspecao de um "
                    "lote que ja foi embalado.",
                    details={
                        "percentual_defeitos": "Lote ja embalado mantém o percentual registrado."
                    },
                )
            inspecao.percentual_defeitos = cast(
                Decimal,
                get_decimal(dados, "percentual_defeitos", min_value="0", max_value="100"),
            )
        if "data_inspecao" in dados:
            data_inspecao = cast(date, get_date(dados, "data_inspecao"))
            if data_inspecao != inspecao.data_inspecao and lote_embalado:
                # A data define qual e a inspecao mais recente (e, portanto, o
                # status de qualidade do lote): nao pode mudar depois da
                # embalagem.
                raise BusinessRuleError(
                    "Nao e possivel alterar a data de inspecao de um lote que ja foi embalado.",
                    details={"data_inspecao": "Lote ja embalado mantém o historico de inspecao."},
                )
            inspecao.data_inspecao = data_inspecao
        if "observacoes" in dados:
            inspecao.observacoes = get_str(
                dados, "observacoes", required=False, default=None, min_length=0, nullable=True
            )
        if "resultado" in dados:
            resultado = cast(ResultadoInspecao, get_enum(dados, "resultado", ResultadoInspecao))
            if resultado is not inspecao.resultado and lote_embalado:
                raise BusinessRuleError(
                    "Nao e possivel alterar o resultado de uma inspecao de um lote "
                    "que ja foi embalado.",
                    details={"resultado": "Lote ja embalado mantém o resultado registrado."},
                )
            inspecao.resultado = resultado

        db.session.commit()
        return inspecao

    @classmethod
    def excluir(cls, entity_id: str) -> None:
        """Exclui uma inspecao quando o lote ainda nao foi embalado."""
        inspecao = cls.obter(entity_id)
        if cls._lote_embalado(inspecao.lote_id):
            raise BusinessRuleError(
                "Nao e possivel excluir a inspecao de um lote ja embalado (rastreabilidade).",
                details={"inspecao_id": "Lote ja embalado mantém o historico de inspecao."},
            )
        db.session.delete(inspecao)
        db.session.commit()
