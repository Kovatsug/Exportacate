"""Servico de Pomar: vinculo com a fazenda, area e lotes coletados."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import func, or_, select
from sqlalchemy.orm import InstrumentedAttribute

from app import db
from app.auth.escopo import buscar_escopado, filtro_organizacao
from app.exceptions import ConflictError, NotFoundError, ValidationError
from app.models import Fazenda, LoteColheita, Pomar
from app.schemas.validation import get_decimal, get_str, reject_unknown
from app.services.base import BaseService
from app.utils.query import apply_sort, paginate

CAMPOS = ("fazenda_id", "variedade", "area_hectares")

ORDENACAO: dict[str, InstrumentedAttribute[Any]] = {
    "variedade": Pomar.variedade,
    "area_hectares": Pomar.area_hectares,
    "fazenda_id": Pomar.fazenda_id,
    "created_at": Pomar.created_at,
}


class PomarService(BaseService):
    """Regras de negocio do Pomar."""

    model = Pomar

    #: Os pomares seguem o alcance de fazenda do usuario.
    escopo_fazenda = True

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @classmethod
    def listar(
        cls,
        *,
        fazenda_id: str | None = None,
        variedade: str | None = None,
        q: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[Pomar], dict[str, int]]:
        """Lista pomares com filtros, ordenacao e paginacao."""
        consulta = cls.base_query().join(Fazenda, Pomar.fazenda_id == Fazenda.id)
        if fazenda_id:
            consulta = consulta.where(Pomar.fazenda_id == fazenda_id.strip())
        if variedade:
            consulta = consulta.where(Pomar.variedade == variedade.strip())
        if q:
            termo = f"%{q.strip()}%"
            consulta = consulta.where(or_(Pomar.variedade.ilike(termo), Fazenda.nome.ilike(termo)))
        consulta = apply_sort(
            consulta, Pomar, ORDENACAO, sort=sort, order=order, default="variedade"
        )
        return paginate(consulta, page, per_page)

    @classmethod
    def obter(cls, entity_id: str) -> Pomar:
        """Busca um pomar pelo id ou levanta `NotFoundError`."""
        pomar: Pomar = cls.get_or_404(entity_id, message="Pomar nao encontrado.")
        return pomar

    @classmethod
    def contexto(cls, pomares: Sequence[Pomar]) -> dict[str, dict[str, Any]]:
        """Dados de apoio a serializacao (nome da fazenda e quantidade de lotes)."""
        if not pomares:
            return {}
        pomar_ids = [pomar.id for pomar in pomares]
        fazenda_ids = {pomar.fazenda_id for pomar in pomares}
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
        contagem_lotes = dict(
            db.session.execute(
                select(LoteColheita.pomar_id, func.count())
                .where(
                    LoteColheita.pomar_id.in_(pomar_ids),
                    filtro_organizacao(LoteColheita.organizacao_id),
                )
                .group_by(LoteColheita.pomar_id)
            ).all()
        )
        return {
            pomar.id: {
                "fazenda_nome": (
                    fazendas[pomar.fazenda_id].nome if pomar.fazenda_id in fazendas else None
                ),
                "lotes_count": int(contagem_lotes.get(pomar.id, 0)),
            }
            for pomar in pomares
        }

    # ------------------------------------------------------------------
    # Escrita
    # ------------------------------------------------------------------
    @classmethod
    def _fazenda(cls, fazenda_id: str) -> Fazenda:
        """Fazenda do pomar (respeitando o escopo do usuario)."""
        fazenda = buscar_escopado(Fazenda, fazenda_id)
        if fazenda is None:
            raise NotFoundError("Fazenda nao encontrada.")
        return fazenda

    @classmethod
    def _area(cls, dados: dict[str, Any]) -> Decimal:
        area = cast(Decimal, get_decimal(dados, "area_hectares", min_value="0"))
        if area <= 0:
            raise ValidationError(
                "Campo 'area_hectares' deve ser maior que zero.",
                details={"area_hectares": "Valor invalido."},
            )
        return area

    @classmethod
    def _garantir_variedade_unica(
        cls, fazenda_id: str, variedade: str, *, excluir_id: str | None = None
    ) -> None:
        consulta = select(Pomar.id).where(
            Pomar.fazenda_id == fazenda_id,
            Pomar.variedade == variedade,
            Pomar.organizacao_id == cls.organizacao_id(),
        )
        if excluir_id is not None:
            consulta = consulta.where(Pomar.id != excluir_id)
        if db.session.execute(consulta.limit(1)).first() is not None:
            raise ConflictError(f"Ja existe um pomar da variedade '{variedade}' nesta fazenda.")

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> Pomar:
        """Cria um pomar."""
        reject_unknown(dados, CAMPOS)
        fazenda_id = cast(str, get_str(dados, "fazenda_id", max_length=36))
        fazenda = cls._fazenda(fazenda_id)
        variedade = cast(str, get_str(dados, "variedade", min_length=1, max_length=50))
        area = cls._area(dados)
        cls._garantir_variedade_unica(fazenda.id, variedade)

        pomar = Pomar(
            organizacao_id=cls.organizacao_id(),
            fazenda_id=fazenda.id,
            variedade=variedade,
            area_hectares=area,
        )
        db.session.add(pomar)
        db.session.commit()
        return pomar

    @classmethod
    def atualizar(cls, entity_id: str, dados: dict[str, Any]) -> Pomar:
        """Atualiza um pomar (apenas os campos enviados)."""
        pomar = cls.obter(entity_id)
        reject_unknown(dados, CAMPOS)

        if "fazenda_id" in dados:
            fazenda = cls._fazenda(cast(str, get_str(dados, "fazenda_id", max_length=36)))
            pomar.fazenda_id = fazenda.id
        if "variedade" in dados:
            pomar.variedade = cast(str, get_str(dados, "variedade", min_length=1, max_length=50))
        if "area_hectares" in dados:
            pomar.area_hectares = cls._area(dados)

        cls._garantir_variedade_unica(pomar.fazenda_id, pomar.variedade, excluir_id=pomar.id)
        db.session.commit()
        return pomar

    @classmethod
    def excluir(cls, entity_id: str) -> None:
        """Exclui um pomar sem lotes vinculados."""
        pomar = cls.obter(entity_id)
        lotes = db.session.execute(
            select(func.count())
            .select_from(LoteColheita)
            .where(
                LoteColheita.pomar_id == pomar.id,
                filtro_organizacao(LoteColheita.organizacao_id),
            )
        ).scalar_one()
        if lotes:
            raise ConflictError("Pomar possui lotes vinculados e nao pode ser excluido.")
        db.session.delete(pomar)
        db.session.commit()
