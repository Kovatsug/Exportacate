"""Rotas de Pedido."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.services.pedido_service import PedidoService
from app.utils.query import parse_pagination

bp = Blueprint("pedidos", __name__, url_prefix="/pedidos")


@bp.get("")
@requer_permissao("pedidos:ler")
def listar():
    """Lista paginada de pedidos."""
    page, per_page = parse_pagination(request.args)
    itens, meta = PedidoService.listar(
        cliente_id=request.args.get("cliente_id"),
        status_pagamento=request.args.get("status_pagamento"),
        prazo_inicio=request.args.get("prazo_inicio"),
        prazo_fim=request.args.get("prazo_fim"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    return ok(itens, meta=meta)


@bp.post("")
@requer_permissao("pedidos:gerenciar")
def criar():
    """Cria um pedido."""
    return criado(PedidoService.criar(json_body()))


@bp.get("/<pedido_id>")
@requer_permissao("pedidos:ler")
def obter(pedido_id: str):
    """Detalhe de um pedido."""
    return ok(PedidoService.obter(pedido_id))


@bp.put("/<pedido_id>")
@requer_permissao("pedidos:gerenciar")
def atualizar(pedido_id: str):
    """Atualiza um pedido."""
    return ok(PedidoService.atualizar(pedido_id, json_body()))


@bp.delete("/<pedido_id>")
@requer_permissao("pedidos:gerenciar")
def excluir(pedido_id: str):
    """Exclui um pedido."""
    PedidoService.excluir(pedido_id)
    return sem_conteudo()


@bp.get("/<pedido_id>/embarques")
@requer_permissao("embarques:ler")
def listar_embarques(pedido_id: str):
    """Embarques que atendem o pedido."""
    return ok(PedidoService.listar_embarques(pedido_id))


@bp.get("/<pedido_id>/pagamento")
@requer_permissao("pagamentos:ler")
def obter_pagamento(pedido_id: str):
    """Pagamento do pedido (404 quando nao existe)."""
    return ok(PedidoService.obter_pagamento(pedido_id))
