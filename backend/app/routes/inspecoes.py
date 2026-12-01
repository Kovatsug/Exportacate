"""Rotas de Inspecao de Qualidade."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.serializers import serialize_inspecao, serialize_lote
from app.services.inspecao_service import InspecaoService
from app.services.lote_service import LoteService
from app.utils.query import parse_pagination

bp = Blueprint("inspecoes", __name__, url_prefix="/inspecoes")


@bp.get("")
@requer_permissao("inspecoes:ler")
def listar():
    """Lista paginada de inspecoes de qualidade."""
    page, per_page = parse_pagination(request.args)
    itens, meta = InspecaoService.listar(
        lote_id=request.args.get("lote_id"),
        inspetor_id=request.args.get("inspetor_id"),
        resultado=request.args.get("resultado"),
        data_inicio=request.args.get("data_inicio"),
        data_fim=request.args.get("data_fim"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    contexto = InspecaoService.contexto(itens)
    return ok(
        [serialize_inspecao(inspecao, **contexto.get(inspecao.id, {})) for inspecao in itens],
        meta=meta,
    )


@bp.post("")
@requer_permissao("inspecoes:registrar")
def criar():
    """Registra uma inspecao de qualidade."""
    inspecao = InspecaoService.criar(json_body())
    contexto = InspecaoService.contexto([inspecao]).get(inspecao.id, {})
    return criado(serialize_inspecao(inspecao, **contexto))


@bp.get("/<inspecao_id>")
@requer_permissao("inspecoes:ler")
def obter(inspecao_id: str):
    """Detalhe de uma inspecao de qualidade."""
    inspecao = InspecaoService.obter(inspecao_id)
    contexto = InspecaoService.contexto([inspecao]).get(inspecao.id, {})
    return ok(serialize_inspecao(inspecao, **contexto))


@bp.put("/<inspecao_id>")
@requer_permissao("inspecoes:gerenciar")
def atualizar(inspecao_id: str):
    """Atualiza uma inspecao de qualidade."""
    inspecao = InspecaoService.atualizar(inspecao_id, json_body())
    contexto = InspecaoService.contexto([inspecao]).get(inspecao.id, {})
    return ok(serialize_inspecao(inspecao, **contexto))


@bp.delete("/<inspecao_id>")
@requer_permissao("inspecoes:gerenciar")
def excluir(inspecao_id: str):
    """Exclui uma inspecao de qualidade."""
    InspecaoService.excluir(inspecao_id)
    return sem_conteudo()


@bp.get("/<inspecao_id>/lote")
@requer_permissao("inspecoes:ler")
def obter_lote(inspecao_id: str):
    """Lote inspecionado."""
    inspecao = InspecaoService.obter(inspecao_id)
    lote = LoteService.obter(inspecao.lote_id)
    contexto = LoteService.contexto([lote]).get(lote.id, {})
    return ok(serialize_lote(lote, **contexto))
