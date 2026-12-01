"""Rotas de Pomar."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.serializers import serialize_lote, serialize_pomar
from app.services.lote_service import LoteService
from app.services.pomar_service import PomarService
from app.utils.query import parse_pagination

bp = Blueprint("pomares", __name__, url_prefix="/pomares")


@bp.get("")
@requer_permissao("pomares:ler")
def listar():
    """Lista paginada de pomares."""
    page, per_page = parse_pagination(request.args)
    itens, meta = PomarService.listar(
        fazenda_id=request.args.get("fazenda_id"),
        variedade=request.args.get("variedade"),
        q=request.args.get("q"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    contexto = PomarService.contexto(itens)
    dados = [serialize_pomar(pomar, **contexto.get(pomar.id, {})) for pomar in itens]
    return ok(dados, meta=meta)


@bp.post("")
@requer_permissao("pomares:gerenciar")
def criar():
    """Cria um pomar."""
    pomar = PomarService.criar(json_body())
    contexto = PomarService.contexto([pomar]).get(pomar.id, {})
    return criado(serialize_pomar(pomar, **contexto))


@bp.get("/<pomar_id>")
@requer_permissao("pomares:ler")
def obter(pomar_id: str):
    """Detalhe de um pomar."""
    pomar = PomarService.obter(pomar_id)
    contexto = PomarService.contexto([pomar]).get(pomar.id, {})
    return ok(serialize_pomar(pomar, **contexto))


@bp.put("/<pomar_id>")
@requer_permissao("pomares:gerenciar")
def atualizar(pomar_id: str):
    """Atualiza um pomar."""
    pomar = PomarService.atualizar(pomar_id, json_body())
    contexto = PomarService.contexto([pomar]).get(pomar.id, {})
    return ok(serialize_pomar(pomar, **contexto))


@bp.delete("/<pomar_id>")
@requer_permissao("pomares:gerenciar")
def excluir(pomar_id: str):
    """Exclui um pomar."""
    PomarService.excluir(pomar_id)
    return sem_conteudo()


@bp.get("/<pomar_id>/lotes")
@requer_permissao("lotes:ler")
def listar_lotes(pomar_id: str):
    """Lotes de colheita do pomar."""
    PomarService.obter(pomar_id)
    page, per_page = parse_pagination(request.args)
    itens, meta = LoteService.listar(
        pomar_id=pomar_id,
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    contexto = LoteService.contexto(itens)
    dados = [serialize_lote(lote, **contexto.get(lote.id, {})) for lote in itens]
    return ok(dados, meta=meta)
