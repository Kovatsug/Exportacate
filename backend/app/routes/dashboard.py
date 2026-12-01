"""Rotas do Dashboard (indicadores calculados sobre dados reais)."""

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import ok
from app.services import dashboard_service

bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


@bp.get("/resumo")
@requer_permissao("dashboard:ler")
def resumo():
    """Indicadores gerais do ciclo exportador."""
    return ok(dashboard_service.resumo())


@bp.get("/producao")
@requer_permissao("dashboard:ler")
def producao():
    """Producao por fazenda e pomar."""
    fazenda_id = request.args.get("fazenda_id")
    return ok(dashboard_service.producao(fazenda_id=fazenda_id))


@bp.get("/pedidos")
@requer_permissao("dashboard:ler")
def pedidos():
    """Pedidos em andamento por cliente."""
    return ok(dashboard_service.pedidos())


@bp.get("/embarques")
@requer_permissao("dashboard:ler")
def embarques():
    """Embarques pendentes, em transito e entregues."""
    return ok(dashboard_service.embarques())


@bp.get("/pagamentos")
@requer_permissao("dashboard:ler")
def pagamentos():
    """Pagamentos pendentes, atrasados e pagos."""
    return ok(dashboard_service.pagamentos())
