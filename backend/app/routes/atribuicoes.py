"""Rotas de atribuicoes de inspecao.

A atribuicao responde "quem deve inspecionar este lote?". O registro do
resultado continua em `/api/inspecoes`.
"""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok
from app.services.inspecao_atribuicao_service import InspecaoAtribuicaoService
from app.utils.query import parse_pagination

bp = Blueprint("atribuicoes", __name__, url_prefix="/atribuicoes")


@bp.get("")
@requer_permissao("atribuicoes:ler")
def listar():
    """Lista as atribuicoes visiveis ao usuario."""
    page, per_page = parse_pagination(request.args)
    itens, meta = InspecaoAtribuicaoService.listar(
        lote_id=request.args.get("lote_id"),
        responsavel_id=request.args.get("responsavel_id"),
        status=request.args.get("status"),
        page=page,
        per_page=per_page,
    )
    return ok(itens, meta=meta)


@bp.get("/responsaveis")
@requer_permissao("inspecoes:atribuir")
def listar_responsaveis():
    """Usuarios que podem ser responsaveis por uma atribuicao.

    Filtro opcional `lote_id`: devolve apenas quem tem acesso a fazenda do
    lote informado (ou alcancem todas as fazendas).
    """
    return ok(InspecaoAtribuicaoService.listar_responsaveis(request.args.get("lote_id")))


@bp.post("")
@requer_permissao("inspecoes:atribuir")
def criar():
    """Atribui a inspecao de um lote a um usuario."""
    return criado(InspecaoAtribuicaoService.criar(json_body()))


@bp.get("/<atribuicao_id>")
@requer_permissao("atribuicoes:ler")
def obter(atribuicao_id: str):
    """Detalhe de uma atribuicao."""
    return ok(InspecaoAtribuicaoService.obter(atribuicao_id))


@bp.post("/<atribuicao_id>/concluir")
@requer_permissao("atribuicoes:concluir")
def concluir(atribuicao_id: str):
    """Conclui a atribuicao (vinculando a inspecao registrada, se houver)."""
    return ok(InspecaoAtribuicaoService.concluir(atribuicao_id, json_body()))


@bp.post("/<atribuicao_id>/cancelar")
@requer_permissao("inspecoes:atribuir")
def cancelar(atribuicao_id: str):
    """Cancela uma atribuicao pendente."""
    dados = json_body()
    return ok(
        InspecaoAtribuicaoService.cancelar(atribuicao_id, str(dados.get("motivo") or "") or None)
    )
