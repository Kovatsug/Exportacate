"""Rotas de Cliente Importador."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.services.cliente_service import ClienteService
from app.utils.query import parse_pagination

bp = Blueprint("clientes", __name__, url_prefix="/clientes")


@bp.get("")
@requer_permissao("clientes:ler")
def listar():
    """Lista paginada de clientes importadores."""
    page, per_page = parse_pagination(request.args)
    itens, meta = ClienteService.listar(
        q=request.args.get("q"),
        pais=request.args.get("pais"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    return ok(itens, meta=meta)


@bp.post("")
@requer_permissao("clientes:gerenciar")
def criar():
    """Cria um cliente importador."""
    return criado(ClienteService.criar(json_body()))


@bp.get("/<cliente_id>")
@requer_permissao("clientes:ler")
def obter(cliente_id: str):
    """Detalhe de um cliente importador."""
    return ok(ClienteService.obter(cliente_id))


@bp.put("/<cliente_id>")
@requer_permissao("clientes:gerenciar")
def atualizar(cliente_id: str):
    """Atualiza um cliente importador."""
    return ok(ClienteService.atualizar(cliente_id, json_body()))


@bp.delete("/<cliente_id>")
@requer_permissao("clientes:gerenciar")
def excluir(cliente_id: str):
    """Exclui um cliente importador."""
    ClienteService.excluir(cliente_id)
    return sem_conteudo()


@bp.get("/<cliente_id>/pedidos")
@requer_permissao("pedidos:ler")
def listar_pedidos(cliente_id: str):
    """Pedidos do cliente importador."""
    return ok(ClienteService.listar_pedidos(cliente_id))
