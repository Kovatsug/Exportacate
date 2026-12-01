"""Rotas de Fazenda."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.serializers import serialize_fazenda, serialize_lote, serialize_pomar
from app.services.fazenda_service import FazendaService
from app.services.lote_service import LoteService
from app.services.pomar_service import PomarService
from app.utils.query import parse_pagination

bp = Blueprint("fazendas", __name__, url_prefix="/fazendas")


@bp.get("")
@requer_permissao("fazendas:ler")
def listar():
    """Lista paginada de fazendas."""
    page, per_page = parse_pagination(request.args)
    itens, meta = FazendaService.listar(
        q=request.args.get("q"),
        produtor_responsavel=request.args.get("produtor_responsavel"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    contadores = FazendaService.contadores([fazenda.id for fazenda in itens])
    dados = [serialize_fazenda(fazenda, **contadores.get(fazenda.id, {})) for fazenda in itens]
    return ok(dados, meta=meta)


@bp.post("")
@requer_permissao("fazendas:gerenciar")
def criar():
    """Cria uma fazenda."""
    fazenda = FazendaService.criar(json_body())
    contadores = FazendaService.contadores([fazenda.id]).get(fazenda.id, {})
    return criado(serialize_fazenda(fazenda, **contadores))


@bp.get("/<fazenda_id>")
@requer_permissao("fazendas:ler")
def obter(fazenda_id: str):
    """Detalhe de uma fazenda."""
    fazenda = FazendaService.obter(fazenda_id)
    contadores = FazendaService.contadores([fazenda.id]).get(fazenda.id, {})
    return ok(serialize_fazenda(fazenda, **contadores))


@bp.put("/<fazenda_id>")
@requer_permissao("fazendas:gerenciar")
def atualizar(fazenda_id: str):
    """Atualiza uma fazenda."""
    fazenda = FazendaService.atualizar(fazenda_id, json_body())
    contadores = FazendaService.contadores([fazenda.id]).get(fazenda.id, {})
    return ok(serialize_fazenda(fazenda, **contadores))


@bp.delete("/<fazenda_id>")
@requer_permissao("fazendas:gerenciar")
def excluir(fazenda_id: str):
    """Exclui uma fazenda."""
    FazendaService.excluir(fazenda_id)
    return sem_conteudo()


@bp.get("/<fazenda_id>/pomares")
@requer_permissao("pomares:ler")
def listar_pomares(fazenda_id: str):
    """Pomares da fazenda."""
    FazendaService.obter(fazenda_id)
    page, per_page = parse_pagination(request.args)
    itens, meta = PomarService.listar(
        fazenda_id=fazenda_id,
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    contexto = PomarService.contexto(itens)
    dados = [serialize_pomar(pomar, **contexto.get(pomar.id, {})) for pomar in itens]
    return ok(dados, meta=meta)


@bp.get("/<fazenda_id>/lotes")
@requer_permissao("lotes:ler")
def listar_lotes(fazenda_id: str):
    """Lotes de colheita dos pomares da fazenda."""
    FazendaService.obter(fazenda_id)
    page, per_page = parse_pagination(request.args)
    itens, meta = LoteService.listar(
        fazenda_id=fazenda_id,
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    contexto = LoteService.contexto(itens)
    dados = [serialize_lote(lote, **contexto.get(lote.id, {})) for lote in itens]
    return ok(dados, meta=meta)


@bp.get("/<fazenda_id>/resumo")
@requer_permissao("fazendas:ler")
def resumo(fazenda_id: str):
    """Producao consolidada da fazenda."""
    return ok(FazendaService.resumo(fazenda_id))
