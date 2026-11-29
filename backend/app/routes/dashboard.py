"""Rotas do Dashboard (indicadores calculados sobre dados reais)."""

from flask import Blueprint, request

from app.routes.helpers import ok
from app.services import dashboard_service

bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


@bp.get("/resumo")
def resumo():
    """Indicadores gerais do ciclo exportador."""
    return ok(dashboard_service.resumo())


@bp.get("/producao")
def producao():
    """Producao por fazenda e pomar."""
    fazenda_id = request.args.get("fazenda_id")
    return ok(dashboard_service.producao(fazenda_id=fazenda_id))


@bp.get("/pedidos")
def pedidos():
    """Pedidos em andamento por cliente."""
    return ok(dashboard_service.pedidos())


@bp.get("/embarques")
def embarques():
    """Embarques pendentes, em transito e entregues."""
    return ok(dashboard_service.embarques())


@bp.get("/pagamentos")
def pagamentos():
    """Pagamentos pendentes, atrasados e pagos."""
    return ok(dashboard_service.pagamentos())
