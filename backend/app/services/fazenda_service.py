"""Servico de Fazenda: cadastro, consultas e producao consolidada."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import func, or_, select
from sqlalchemy.orm import InstrumentedAttribute

from app import db
from app.auth.escopo import filtro_organizacao
from app.exceptions import ConflictError
from app.models import Fazenda, LoteColheita, Pomar
from app.schemas.validation import get_str, reject_unknown
from app.services.base import BaseService
from app.services.lote_service import status_qualidade_por_lote
from app.utils.query import apply_sort, paginate

CAMPOS = ("nome", "localizacao", "produtor_responsavel")

STATUS_APROVADO = "APROVADO"
STATUS_REPROVADO = "REPROVADO"

ORDENACAO: dict[str, InstrumentedAttribute[Any]] = {
    "nome": Fazenda.nome,
    "localizacao": Fazenda.localizacao,
    "produtor_responsavel": Fazenda.produtor_responsavel,
    "created_at": Fazenda.created_at,
}


class FazendaService(BaseService):
    """Regras de negocio da Fazenda."""

    model = Fazenda

    #: Escopo mais restrito: o usuario so enxerga as fazendas vinculadas.
    escopo_fazenda = True

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @classmethod
    def listar(
        cls,
        *,
        q: str | None = None,
        produtor_responsavel: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[Fazenda], dict[str, int]]:
        """Lista fazendas com filtros, ordenacao e paginacao."""
        consulta = cls.base_query()
        if q:
            termo = f"%{q.strip()}%"
            consulta = consulta.where(
                or_(Fazenda.nome.ilike(termo), Fazenda.localizacao.ilike(termo))
            )
        if produtor_responsavel:
            consulta = consulta.where(
                Fazenda.produtor_responsavel.ilike(f"%{produtor_responsavel.strip()}%")
            )
        consulta = apply_sort(consulta, Fazenda, ORDENACAO, sort=sort, order=order, default="nome")
        return paginate(consulta, page, per_page)

    @classmethod
    def obter(cls, entity_id: str) -> Fazenda:
        """Busca uma fazenda pelo id ou levanta `NotFoundError`."""
        fazenda: Fazenda = cls.get_or_404(entity_id, message="Fazenda nao encontrada.")
        return fazenda

    @classmethod
    def contadores(cls, fazenda_ids: Sequence[str]) -> dict[str, dict[str, int]]:
        """Contagem de pomares e lotes por fazenda (evita N+1 na listagem)."""
        if not fazenda_ids:
            return {}
        contagem_pomares = dict(
            db.session.execute(
                select(Pomar.fazenda_id, func.count())
                .where(
                    Pomar.fazenda_id.in_(fazenda_ids),
                    filtro_organizacao(Pomar.organizacao_id),
                )
                .group_by(Pomar.fazenda_id)
            ).all()
        )
        contagem_lotes = dict(
            db.session.execute(
                select(Pomar.fazenda_id, func.count(LoteColheita.id))
                .join(LoteColheita, LoteColheita.pomar_id == Pomar.id)
                .where(
                    Pomar.fazenda_id.in_(fazenda_ids),
                    filtro_organizacao(Pomar.organizacao_id),
                    filtro_organizacao(LoteColheita.organizacao_id),
                )
                .group_by(Pomar.fazenda_id)
            ).all()
        )
        return {
            fazenda_id: {
                "pomares_count": int(contagem_pomares.get(fazenda_id, 0)),
                "lotes_count": int(contagem_lotes.get(fazenda_id, 0)),
            }
            for fazenda_id in fazenda_ids
        }

    # ------------------------------------------------------------------
    # Escrita
    # ------------------------------------------------------------------
    @classmethod
    def _garantir_nome_unico(cls, nome: str, *, excluir_id: str | None = None) -> None:
        consulta = select(Fazenda.id).where(
            Fazenda.nome == nome,
            Fazenda.organizacao_id == cls.organizacao_id(),
        )
        if excluir_id is not None:
            consulta = consulta.where(Fazenda.id != excluir_id)
        if db.session.execute(consulta.limit(1)).first() is not None:
            raise ConflictError(f"Ja existe uma fazenda chamada '{nome}'.")

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> Fazenda:
        """Cria uma fazenda."""
        reject_unknown(dados, CAMPOS)
        nome = cast(str, get_str(dados, "nome", min_length=1, max_length=150))
        localizacao = cast(str, get_str(dados, "localizacao", min_length=1, max_length=255))
        produtor = cast(str, get_str(dados, "produtor_responsavel", min_length=1, max_length=150))
        cls._garantir_nome_unico(nome)

        fazenda = Fazenda(
            organizacao_id=cls.organizacao_id(),
            nome=nome,
            localizacao=localizacao,
            produtor_responsavel=produtor,
        )
        db.session.add(fazenda)
        db.session.commit()
        return fazenda

    @classmethod
    def atualizar(cls, entity_id: str, dados: dict[str, Any]) -> Fazenda:
        """Atualiza uma fazenda (apenas os campos enviados)."""
        fazenda = cls.obter(entity_id)
        reject_unknown(dados, CAMPOS)
        if "nome" in dados:
            nome = cast(str, get_str(dados, "nome", min_length=1, max_length=150))
            cls._garantir_nome_unico(nome, excluir_id=fazenda.id)
            fazenda.nome = nome
        if "localizacao" in dados:
            fazenda.localizacao = cast(
                str, get_str(dados, "localizacao", min_length=1, max_length=255)
            )
        if "produtor_responsavel" in dados:
            fazenda.produtor_responsavel = cast(
                str, get_str(dados, "produtor_responsavel", min_length=1, max_length=150)
            )
        db.session.commit()
        return fazenda

    @classmethod
    def excluir(cls, entity_id: str) -> None:
        """Exclui uma fazenda sem pomares vinculados."""
        fazenda = cls.obter(entity_id)
        pomares = db.session.execute(
            select(func.count())
            .select_from(Pomar)
            .where(
                Pomar.fazenda_id == fazenda.id,
                filtro_organizacao(Pomar.organizacao_id),
            )
        ).scalar_one()
        if pomares:
            raise ConflictError("Fazenda possui pomares vinculados e nao pode ser excluida.")
        db.session.delete(fazenda)
        db.session.commit()

    # ------------------------------------------------------------------
    # Dominio
    # ------------------------------------------------------------------
    @classmethod
    def resumo(cls, entity_id: str) -> dict[str, Any]:
        """Producao consolidada da fazenda, calculada sobre os dados do banco."""
        fazenda = cls.obter(entity_id)
        pomares = (
            db.session.execute(
                select(Pomar).where(
                    Pomar.fazenda_id == fazenda.id,
                    filtro_organizacao(Pomar.organizacao_id),
                )
            )
            .scalars()
            .all()
        )
        pomar_ids = [pomar.id for pomar in pomares]
        lotes = (
            db.session.execute(
                select(LoteColheita).where(
                    LoteColheita.pomar_id.in_(pomar_ids),
                    filtro_organizacao(LoteColheita.organizacao_id),
                )
            )
            .scalars()
            .all()
            if pomar_ids
            else []
        )
        status = status_qualidade_por_lote([lote.id for lote in lotes])
        total_colhida = sum((Decimal(str(lote.quantidade_kg or 0)) for lote in lotes), Decimal("0"))
        aprovados = [lote for lote in lotes if status.get(lote.id) == STATUS_APROVADO]
        reprovados = [lote for lote in lotes if status.get(lote.id) == STATUS_REPROVADO]
        quantidade_aprovada = sum(
            (Decimal(str(lote.quantidade_kg or 0)) for lote in aprovados), Decimal("0")
        )
        return {
            "fazenda_id": fazenda.id,
            "fazenda_nome": fazenda.nome,
            "total_pomares": len(pomares),
            "total_lotes": len(lotes),
            "quantidade_colhida_kg": float(total_colhida),
            "lotes_aprovados": len(aprovados),
            "lotes_reprovados": len(reprovados),
            "lotes_nao_inspecionados": len(lotes) - len(aprovados) - len(reprovados),
            "quantidade_aprovada_kg": float(quantidade_aprovada),
        }
