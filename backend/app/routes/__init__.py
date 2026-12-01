"""Blueprint da API Exportacate.

Cada entidade possui um modulo em `app/routes/` com o seu proprio Blueprint.
Este modulo apenas registra os blueprints sob o prefixo `/api`.
"""

from importlib import import_module

from flask import Blueprint

api_bp = Blueprint("api", __name__, url_prefix="/api")

_BLUEPRINTS: tuple[tuple[str, str], ...] = (
    ("auth", "auth"),
    ("usuarios", "usuarios"),
    ("organizacoes", "organizacoes"),
    ("fazendas", "fazendas"),
    ("pomares", "pomares"),
    ("lotes", "lotes"),
    ("inspecoes", "inspecoes"),
    ("atribuicoes", "atribuicoes"),
    ("embalagens", "embalagens"),
    ("embarques", "embarques"),
    ("clientes", "clientes"),
    ("pedidos", "pedidos"),
    ("documentos", "documentos"),
    ("pagamentos", "pagamentos"),
    ("funcionarios", "funcionarios"),
    ("dashboard", "dashboard"),
)

for _nome, _modulo in _BLUEPRINTS:
    _bp = import_module(f"app.routes.{_modulo}").bp
    api_bp.register_blueprint(_bp)

__all__ = ["api_bp"]
