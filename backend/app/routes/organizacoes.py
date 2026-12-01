"""Rotas de organizacoes (administracao da plataforma).

Apenas o administrador da plataforma (`ADMIN_PLATAFORMA`) pode listar e
gerenciar organizacoes. O vinculo de plataforma e separado do vinculo de
organizacao justamente para que um administrador de empresa **nao** possa
se autoelevar.
"""

from __future__ import annotations

from flask import Blueprint

from app.auth.decorators import autenticado
from app.auth.permissions import PERMISSOES_PLATAFORMA
from app.exceptions import AuthorizationError
from app.routes.helpers import ok

bp = Blueprint("organizacoes", __name__, url_prefix="/organizacoes")


def _exigir_admin_plataforma() -> None:
    """Exige o vinculo de administrador da plataforma."""
    from app.auth.contexto import contexto_atual

    contexto = contexto_atual()
    if not contexto.eh_admin_plataforma:
        raise AuthorizationError("Operacao restrita ao administrador da plataforma.")
    if not contexto.permissoes >= PERMISSOES_PLATAFORMA:  # pragma: no cover - defensivo
        raise AuthorizationError("Permissoes de plataforma incompletas.")


@bp.get("")
@autenticado
def listar():
    """Lista as organizacoes cadastradas na plataforma.

    Nao exige organizacao ativa: e justamente esta rota que permite ao
    administrador da plataforma **escolher** o tenant (header
    `X-Organizacao-Id`) com que vai operar.
    """
    _exigir_admin_plataforma()
    from app.services.usuario_service import UsuarioService

    return ok(UsuarioService.listar_organizacoes())
