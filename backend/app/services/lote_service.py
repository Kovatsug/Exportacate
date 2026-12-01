"""Servico de Lote de Colheita.

Concentra as regras de negocio do lote: heranca da variedade do pomar,
vinculacao com inspecoes, limites de quantidade ja embalada e a linha do tempo
de producao (pomar -> inspecoes -> embalagens -> embarques).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import func, or_, select
from sqlalchemy.orm import InstrumentedAttribute

from app import db
from app.auth.escopo import buscar_escopado, filtro_organizacao
from app.exceptions import BusinessRuleError, ConflictError, NotFoundError, ValidationError
from app.models import (
    DocumentoExportacao,
    Embalagem,
    Embarque,
    Fazenda,
    Funcionario,
    InspecaoQualidade,
    LoteColheita,
    Pomar,
)
from app.models.associations import lote_embalagem
from app.models.enums import ResultadoInspecao
from app.schemas.validation import get_date, get_decimal, get_str, reject_unknown
from app.services.base import BaseService
from app.utils.query import apply_sort, paginate

CAMPOS = ("pomar_id", "data_colheita", "quantidade_kg", "variedade")

STATUS_APROVADO = "APROVADO"
STATUS_REPROVADO = "REPROVADO"
STATUS_NAO_INSPECIONADO = "NAO_INSPECIONADO"
STATUS_VALIDOS = (STATUS_APROVADO, STATUS_REPROVADO, STATUS_NAO_INSPECIONADO)

ORDENACAO: dict[str, InstrumentedAttribute[Any]] = {
    "data_colheita": LoteColheita.data_colheita,
    "quantidade_kg": LoteColheita.quantidade_kg,
    "variedade": LoteColheita.variedade,
    "pomar_id": LoteColheita.pomar_id,
    "created_at": LoteColheita.created_at,
}


def status_qualidade_por_lote(lote_ids: Sequence[str] | None = None) -> dict[str, str]:
    """Status de qualidade de cada lote, derivado da inspecao mais recente.

    A inspecao mais recente e a de maior `data_inspecao` (desempate por
    `created_at` e `id`), conforme a regra do dominio. Lotes sem inspecao
    nao aparecem no resultado (ficam como `NAO_INSPECIONADO`).
    """
    colunas = select(
        InspecaoQualidade.lote_id,
        InspecaoQualidade.resultado,
        func.row_number()
        .over(
            partition_by=InspecaoQualidade.lote_id,
            order_by=(
                InspecaoQualidade.data_inspecao.desc(),
                InspecaoQualidade.created_at.desc(),
                InspecaoQualidade.id.desc(),
            ),
        )
        .label("posicao"),
    )
    # O filtro de organizacao vai **dentro** da subquery: aplicado fora,
    # ele criaria um produto cartesiano (a tabela externa seria a de
    # inspecoes inteira, junto com a subquery).
    consulta = colunas.where(filtro_organizacao(InspecaoQualidade.organizacao_id)).subquery()
    filtro = select(consulta.c.lote_id, consulta.c.resultado).where(consulta.c.posicao == 1)
    if lote_ids is not None:
        if not lote_ids:
            return {}
        filtro = filtro.where(consulta.c.lote_id.in_(lote_ids))
    linhas = db.session.execute(filtro).all()
    return {
        str(lote_id): (
            resultado.value if isinstance(resultado, ResultadoInspecao) else str(resultado)
        )
        for lote_id, resultado in linhas
    }


class LoteService(BaseService):
    """Regras de negocio do Lote de Colheita."""

    model = LoteColheita

    #: Os lotes seguem o alcance de fazenda do usuario.
    escopo_fazenda = True

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @classmethod
    def _clausulas(
        cls,
        *,
        pomar_id: str | None,
        fazenda_id: str | None,
        variedade: str | None,
        data_inicio: str | None,
        data_fim: str | None,
        q: str | None,
    ) -> list[Any]:
        """Monta os filtros reutilizaveis de listagem de lotes."""
        clausulas: list[Any] = []
        if pomar_id:
            clausulas.append(LoteColheita.pomar_id == pomar_id.strip())
        if fazenda_id:
            clausulas.append(Pomar.fazenda_id == fazenda_id.strip())
        if variedade:
            clausulas.append(LoteColheita.variedade == variedade.strip())
        if data_inicio:
            inicio = get_date({"data_inicio": data_inicio}, "data_inicio", required=False)
            clausulas.append(LoteColheita.data_colheita >= inicio)
        if data_fim:
            fim = get_date({"data_fim": data_fim}, "data_fim", required=False)
            clausulas.append(LoteColheita.data_colheita <= fim)
        if q:
            termo = f"%{q.strip()}%"
            clausulas.append(or_(LoteColheita.variedade.ilike(termo), Pomar.variedade.ilike(termo)))
        return clausulas

    @classmethod
    def listar(
        cls,
        *,
        pomar_id: str | None = None,
        fazenda_id: str | None = None,
        variedade: str | None = None,
        status_qualidade: str | None = None,
        data_inicio: str | None = None,
        data_fim: str | None = None,
        q: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[LoteColheita], dict[str, int]]:
        """Lista lotes com filtros, ordenacao e paginacao."""
        clausulas = cls._clausulas(
            pomar_id=pomar_id,
            fazenda_id=fazenda_id,
            variedade=variedade,
            data_inicio=data_inicio,
            data_fim=data_fim,
            q=q,
        )
        consulta = cls.base_query().join(Pomar, LoteColheita.pomar_id == Pomar.id)
        if clausulas:
            consulta = consulta.where(*clausulas)

        if status_qualidade:
            status = cast(
                str,
                get_str(
                    {"status_qualidade": status_qualidade},
                    "status_qualidade",
                    choices=STATUS_VALIDOS,
                ),
            )
            candidatos = (
                db.session.execute(
                    select(LoteColheita.id)
                    .join(Pomar, LoteColheita.pomar_id == Pomar.id)
                    .where(*clausulas)
                    .where(LoteColheita.organizacao_id == cls.organizacao_id())
                )
                .scalars()
                .all()
            )
            mapa = status_qualidade_por_lote(list(candidatos))
            if status == STATUS_NAO_INSPECIONADO:
                consulta = consulta.where(LoteColheita.id.not_in(list(mapa.keys())))
            else:
                selecionados = [lote_id for lote_id, atual in mapa.items() if atual == status]
                consulta = consulta.where(LoteColheita.id.in_(selecionados))

        consulta = apply_sort(
            consulta, LoteColheita, ORDENACAO, sort=sort, order=order, default="data_colheita"
        )
        return paginate(consulta, page, per_page)

    @classmethod
    def obter(cls, entity_id: str) -> LoteColheita:
        """Busca um lote pelo id ou levanta `NotFoundError`."""
        lote: LoteColheita = cls.get_or_404(entity_id, message="Lote nao encontrado.")
        return lote

    @classmethod
    def contexto(cls, lotes: Sequence[LoteColheita]) -> dict[str, dict[str, Any]]:
        """Dados de apoio a serializacao (status, quantidades e contagens)."""
        if not lotes:
            return {}
        lote_ids = [lote.id for lote in lotes]
        pomar_ids = {lote.pomar_id for lote in lotes}
        pomares = {
            pomar.id: pomar
            for pomar in db.session.execute(
                select(Pomar).where(
                    Pomar.id.in_(pomar_ids),
                    filtro_organizacao(Pomar.organizacao_id),
                )
            )
            .scalars()
            .all()
        }
        fazenda_ids = {pomar.fazenda_id for pomar in pomares.values()}
        fazendas = {
            fazenda.id: fazenda
            for fazenda in db.session.execute(
                select(Fazenda).where(
                    Fazenda.id.in_(fazenda_ids),
                    filtro_organizacao(Fazenda.organizacao_id),
                )
            )
            .scalars()
            .all()
        }
        status = status_qualidade_por_lote(lote_ids)
        embalados: dict[str, Any] = dict(
            db.session.execute(
                select(
                    lote_embalagem.c.lote_id,
                    func.sum(lote_embalagem.c.quantidade_kg),
                )
                .where(
                    lote_embalagem.c.lote_id.in_(lote_ids),
                    filtro_organizacao(lote_embalagem.c.organizacao_id),
                )
                .group_by(lote_embalagem.c.lote_id)
            ).all()
        )
        inspecoes = dict(
            db.session.execute(
                select(InspecaoQualidade.lote_id, func.count())
                .where(
                    InspecaoQualidade.lote_id.in_(lote_ids),
                    filtro_organizacao(InspecaoQualidade.organizacao_id),
                )
                .group_by(InspecaoQualidade.lote_id)
            ).all()
        )

        contexto: dict[str, dict[str, Any]] = {}
        for lote in lotes:
            pomar = pomares.get(lote.pomar_id)
            fazenda = fazendas.get(pomar.fazenda_id) if pomar else None
            total = Decimal(str(lote.quantidade_kg or 0))
            embalado = Decimal(str(embalados.get(lote.id, 0) or 0))
            disponivel = total - embalado
            contexto[lote.id] = {
                "pomar_variedade": pomar.variedade if pomar else None,
                "fazenda_id": pomar.fazenda_id if pomar else None,
                "fazenda_nome": fazenda.nome if fazenda else None,
                "status_qualidade": status.get(lote.id, STATUS_NAO_INSPECIONADO),
                "quantidade_embalada_kg": float(embalado),
                "quantidade_disponivel_kg": float(disponivel if disponivel > 0 else Decimal("0")),
                "inspecoes_count": int(inspecoes.get(lote.id, 0)),
            }
        return contexto

    # ------------------------------------------------------------------
    # Escrita
    # ------------------------------------------------------------------
    @classmethod
    def _pomar(cls, pomar_id: str) -> Pomar:
        """Pomar do lote (respeitando o escopo do usuario)."""
        pomar = buscar_escopado(Pomar, pomar_id)
        if pomar is None:
            raise NotFoundError("Pomar nao encontrado.")
        return pomar

    @classmethod
    def _quantidade(cls, dados: dict[str, Any]) -> Decimal:
        quantidade = cast(
            Decimal,
            get_decimal(dados, "quantidade_kg", min_value="0"),
        )
        if quantidade <= 0:
            raise ValidationError(
                "Campo 'quantidade_kg' deve ser maior que zero.",
                details={"quantidade_kg": "Valor invalido."},
            )
        return quantidade

    @classmethod
    def _variedade(cls, dados: dict[str, Any], pomar: Pomar) -> str:
        """Resolve a variedade do lote, herdando a do pomar quando nao informada."""
        informada = get_str(dados, "variedade", required=False, default=None, max_length=50)
        if informada is None:
            return pomar.variedade
        if informada != pomar.variedade:
            raise BusinessRuleError(
                f"Variedade '{informada}' diverge da variedade do pomar ('{pomar.variedade}').",
                details={"variedade": "Deve ser igual a variedade do pomar."},
            )
        return informada

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> LoteColheita:
        """Cria um lote de colheita."""
        reject_unknown(dados, CAMPOS)
        pomar_id = cast(str, get_str(dados, "pomar_id", max_length=36))
        pomar = cls._pomar(pomar_id)
        data_colheita = cast(date, get_date(dados, "data_colheita"))
        quantidade = cls._quantidade(dados)
        variedade = cls._variedade(dados, pomar)

        lote = LoteColheita(
            organizacao_id=cls.organizacao_id(),
            pomar_id=pomar.id,
            data_colheita=data_colheita,
            quantidade_kg=quantidade,
            variedade=variedade,
        )
        db.session.add(lote)
        db.session.commit()
        return lote

    @classmethod
    def atualizar(cls, entity_id: str, dados: dict[str, Any]) -> LoteColheita:
        """Atualiza um lote de colheita (apenas os campos enviados)."""
        lote = cls.obter(entity_id)
        reject_unknown(dados, CAMPOS)

        pomar = cls._pomar(lote.pomar_id)
        if pomar is None:  # pragma: no cover - integridade referencial garantida pelo banco
            raise NotFoundError("Pomar nao encontrado.")

        embalado = Decimal(
            str(
                db.session.execute(
                    select(func.coalesce(func.sum(lote_embalagem.c.quantidade_kg), 0)).where(
                        lote_embalagem.c.lote_id == lote.id,
                        filtro_organizacao(lote_embalagem.c.organizacao_id),
                    )
                ).scalar_one()
                or 0
            )
        )
        if embalado > 0:
            # Apos a embalagem, a origem da carga e historico: pomar, data de
            # colheita e variedade nao podem ser reescritos (senao a mesma
            # colheita seria rastreada com outra origem). A quantidade colhida
            # so pode ser corrigida para baixo, ate o valor ja embalado.
            campos_bloqueados = [
                campo for campo in ("pomar_id", "data_colheita", "variedade") if campo in dados
            ]
            if campos_bloqueados:
                raise BusinessRuleError(
                    "Nao e possivel alterar a origem de um lote que ja foi embalado.",
                    details=dict.fromkeys(
                        campos_bloqueados, "Lote ja embalado mantém o historico da colheita."
                    ),
                )

        if "pomar_id" in dados:
            pomar = cls._pomar(cast(str, get_str(dados, "pomar_id", max_length=36)))
            lote.pomar_id = pomar.id
        if "data_colheita" in dados:
            lote.data_colheita = cast(date, get_date(dados, "data_colheita"))
        if "quantidade_kg" in dados:
            quantidade = cls._quantidade(dados)
            if embalado > 0 and quantidade > Decimal(str(lote.quantidade_kg)):
                # Aumentar a quantidade de um lote ja embalado criaria
                # disponibilidade fantasma (a mesma colheita em outra carga).
                raise BusinessRuleError(
                    "Nao e possivel aumentar a quantidade de um lote que ja foi embalado.",
                    details={
                        "quantidade_kg": (
                            f"Valor maximo permitido: {lote.quantidade_kg} (quantidade ja colhida)."
                        )
                    },
                )
            if quantidade < embalado:
                raise BusinessRuleError(
                    "Nao e possivel reduzir a quantidade do lote abaixo do valor ja embalado.",
                    details={
                        "quantidade_kg": (
                            f"Valor minimo permitido: {embalado} (quantidade ja embalada)."
                        )
                    },
                )
            lote.quantidade_kg = quantidade
        if "variedade" in dados:
            lote.variedade = cls._variedade(dados, pomar)
        elif "pomar_id" in dados and lote.variedade != pomar.variedade:
            raise BusinessRuleError(
                f"Variedade do lote ('{lote.variedade}') diverge da variedade do novo pomar "
                f"('{pomar.variedade}').",
                details={"variedade": "Informe a variedade compativel com o novo pomar."},
            )

        db.session.commit()
        return lote

    @classmethod
    def excluir(cls, entity_id: str) -> None:
        """Exclui um lote sem dependencias."""
        lote = cls.obter(entity_id)
        inspecoes = db.session.execute(
            select(func.count())
            .select_from(InspecaoQualidade)
            .where(
                InspecaoQualidade.lote_id == lote.id,
                filtro_organizacao(InspecaoQualidade.organizacao_id),
            )
        ).scalar_one()
        embalagens = db.session.execute(
            select(func.count())
            .select_from(lote_embalagem)
            .where(
                lote_embalagem.c.lote_id == lote.id,
                filtro_organizacao(lote_embalagem.c.organizacao_id),
            )
        ).scalar_one()
        if inspecoes:
            raise ConflictError("Lote possui inspecoes vinculadas e nao pode ser excluido.")
        if embalagens:
            raise ConflictError("Lote possui embalagens vinculadas e nao pode ser excluido.")
        db.session.delete(lote)
        db.session.commit()

    # ------------------------------------------------------------------
    # Dominio
    # ------------------------------------------------------------------
    @classmethod
    def listar_embalagens(
        cls, entity_id: str, *, page: int = 1, per_page: int = 20
    ) -> tuple[list[tuple[Embalagem, Decimal]], dict[str, int]]:
        """Embalagens que contem o lote, com a quantidade do lote em cada uma."""
        lote = cls.obter(entity_id)
        consulta = (
            select(Embalagem)
            .join(lote_embalagem, lote_embalagem.c.embalagem_id == Embalagem.id)
            .where(
                lote_embalagem.c.lote_id == lote.id,
                filtro_organizacao(lote_embalagem.c.organizacao_id),
            )
        )
        consulta = apply_sort(
            consulta, Embalagem, {"created_at": Embalagem.created_at}, default="created_at"
        )
        embalagens, meta = paginate(consulta, page, per_page)
        if not embalagens:
            return [], meta
        quantidades: dict[str, Any] = dict(
            db.session.execute(
                select(lote_embalagem.c.embalagem_id, lote_embalagem.c.quantidade_kg).where(
                    lote_embalagem.c.lote_id == lote.id,
                    lote_embalagem.c.embalagem_id.in_([e.id for e in embalagens]),
                    filtro_organizacao(lote_embalagem.c.organizacao_id),
                )
            ).all()
        )
        return [
            (embalagem, Decimal(str(quantidades.get(embalagem.id, 0) or 0)))
            for embalagem in embalagens
        ], meta

    @classmethod
    def historico(cls, entity_id: str) -> dict[str, Any]:
        """Linha do tempo do lote: pomar, fazenda, inspecoes, embalagens e embarques."""
        lote = cls.obter(entity_id)
        pomar = buscar_escopado(Pomar, lote.pomar_id)
        fazenda = buscar_escopado(Fazenda, pomar.fazenda_id) if pomar is not None else None

        inspecoes = (
            db.session.execute(
                select(InspecaoQualidade)
                .where(
                    InspecaoQualidade.lote_id == lote.id,
                    filtro_organizacao(InspecaoQualidade.organizacao_id),
                )
                .order_by(
                    InspecaoQualidade.data_inspecao.desc(),
                    InspecaoQualidade.created_at.desc(),
                    InspecaoQualidade.id.desc(),
                )
            )
            .scalars()
            .all()
        )
        inspetor_ids = {inspecao.inspetor_id for inspecao in inspecoes}
        nomes_inspetores = (
            {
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
            if inspetor_ids
            else {}
        )

        embalagens = (
            db.session.execute(
                select(Embalagem)
                .join(lote_embalagem, lote_embalagem.c.embalagem_id == Embalagem.id)
                .where(
                    lote_embalagem.c.lote_id == lote.id,
                    filtro_organizacao(lote_embalagem.c.organizacao_id),
                    filtro_organizacao(Embalagem.organizacao_id),
                )
                .order_by(Embalagem.created_at)
            )
            .scalars()
            .all()
        )
        quantidades: dict[str, Any] = dict(
            db.session.execute(
                select(lote_embalagem.c.embalagem_id, lote_embalagem.c.quantidade_kg).where(
                    lote_embalagem.c.lote_id == lote.id,
                    filtro_organizacao(lote_embalagem.c.organizacao_id),
                )
            ).all()
        )
        embarques_ids = {embalagem.embarque_id for embalagem in embalagens}
        embarques = (
            db.session.execute(
                select(Embarque)
                .where(
                    Embarque.id.in_(embarques_ids),
                    filtro_organizacao(Embarque.organizacao_id),
                )
                .order_by(Embarque.data_saida, Embarque.created_at)
            )
            .scalars()
            .all()
            if embarques_ids
            else []
        )
        documentos = (
            db.session.execute(
                select(DocumentoExportacao)
                .where(
                    DocumentoExportacao.embarque_id.in_(embarques_ids),
                    filtro_organizacao(DocumentoExportacao.organizacao_id),
                )
                .order_by(DocumentoExportacao.data_emissao, DocumentoExportacao.created_at)
            )
            .scalars()
            .all()
            if embarques_ids
            else []
        )
        documentos_por_embarque: dict[str, list[DocumentoExportacao]] = {}
        for documento in documentos:
            documentos_por_embarque.setdefault(documento.embarque_id, []).append(documento)

        return {
            "lote": lote,
            "lote_extras": cls.contexto([lote]).get(lote.id, {}),
            "pomar": pomar,
            "pomar_extras": {"fazenda_nome": fazenda.nome if fazenda else None},
            "fazenda": fazenda,
            "fazenda_extras": {},
            "inspecoes": inspecoes,
            "inspecoes_extras": {
                inspecao.id: {"inspetor_nome": nomes_inspetores.get(inspecao.inspetor_id)}
                for inspecao in inspecoes
            },
            "embalagens": [
                {
                    "embalagem": embalagem,
                    "quantidade_kg": Decimal(str(quantidades.get(embalagem.id, 0) or 0)),
                }
                for embalagem in embalagens
            ],
            "embarques": [
                {
                    "embarque": embarque,
                    "documentos": documentos_por_embarque.get(embarque.id, []),
                }
                for embarque in embarques
            ],
        }
