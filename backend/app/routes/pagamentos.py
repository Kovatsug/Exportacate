"""Rotas de Pagamento."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.services.pagamento_service import PagamentoService
from app.utils.query import parse_pagination

bp = Blueprint("pagamentos", __name__, url_prefix="/pagamentos")


@bp.get("")
@requer_permissao("pagamentos:ler")
def listar():
    """Lista paginada de pagamentos."""
    page, per_page = parse_pagination(request.args)
    itens, meta = PagamentoService.listar(
        status=request.args.get("status"),
        pedido_id=request.args.get("pedido_id"),
        vencimento_inicio=request.args.get("vencimento_inicio"),
        vencimento_fim=request.args.get("vencimento_fim"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    return ok(itens, meta=meta)


@bp.post("")
@requer_permissao("pagamentos:gerenciar")
def criar():
    """Cria um pagamento para um pedido."""
    return criado(PagamentoService.criar(json_body()))


@bp.get("/<pagamento_id>")
@requer_permissao("pagamentos:ler")
def obter(pagamento_id: str):
    """Detalhe de um pagamento."""
    return ok(PagamentoService.obter(pagamento_id))


@bp.put("/<pagamento_id>")
@requer_permissao("pagamentos:gerenciar")
def atualizar(pagamento_id: str):
    """Atualiza um pagamento."""
    return ok(PagamentoService.atualizar(pagamento_id, json_body()))


@bp.delete("/<pagamento_id>")
@requer_permissao("pagamentos:gerenciar")
def excluir(pagamento_id: str):
    """Exclui um pagamento ainda nao quitado."""
    PagamentoService.excluir(pagamento_id)
    return sem_conteudo()


@bp.post("/<pagamento_id>/status")
@requer_permissao("pagamentos:gerenciar")
def alterar_status(pagamento_id: str):
    """Altera o status do pagamento."""
    return ok(PagamentoService.alterar_status(pagamento_id, json_body()))
