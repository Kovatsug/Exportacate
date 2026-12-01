"""Rotas de gestao de usuarios e vinculos.

Todas as rotas exigem `usuarios:ler` ou `usuarios:gerenciar` e operam
**apenas** sobre a organizacao ativa: um administrador de uma organizacao
nunca enxerga (nem gerencia) usuarios de outra.
"""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.services.usuario_service import UsuarioService
from app.utils.query import parse_pagination

bp = Blueprint("usuarios", __name__, url_prefix="/usuarios")


@bp.get("")
@requer_permissao("usuarios:ler")
def listar():
    """Lista os usuarios vinculados a organizacao ativa."""
    page, per_page = parse_pagination(request.args)
    itens, meta = UsuarioService.listar(
        q=request.args.get("q"),
        ativo=_bool_query(request.args.get("ativo")),
        page=page,
        per_page=per_page,
    )
    return ok(itens, meta=meta)


@bp.get("/papeis")
@requer_permissao("usuarios:ler")
def listar_papeis():
    """Catalogo de papeis disponiveis."""
    return ok(UsuarioService.listar_papeis())


@bp.post("")
@requer_permissao("usuarios:gerenciar")
def criar():
    """Cria um usuario e o vincula a organizacao ativa."""
    return criado(UsuarioService.criar(json_body()))


@bp.get("/<usuario_id>")
@requer_permissao("usuarios:ler")
def obter(usuario_id: str):
    """Detalhe de um usuario da organizacao ativa."""
    return ok(UsuarioService.obter(usuario_id))


@bp.put("/<usuario_id>")
@requer_permissao("usuarios:gerenciar")
def atualizar(usuario_id: str):
    """Atualiza um usuario da organizacao ativa."""
    return ok(UsuarioService.atualizar(usuario_id, json_body()))


@bp.delete("/<usuario_id>")
@requer_permissao("usuarios:gerenciar")
def desativar(usuario_id: str):
    """Desativa um usuario da organizacao ativa."""
    UsuarioService.desativar(usuario_id)
    return sem_conteudo()


@bp.put("/<usuario_id>/senha")
@requer_permissao("usuarios:gerenciar")
def alterar_senha(usuario_id: str):
    """Redefine a senha de um usuario da organizacao ativa."""
    dados = json_body()
    senha = str(dados.get("senha") or "")
    if not senha:
        from app.exceptions import ValidationError

        raise ValidationError("Campo 'senha' e obrigatorio.", details={"senha": "Obrigatorio."})
    UsuarioService.alterar_senha(usuario_id, senha)
    return sem_conteudo()


@bp.get("/<usuario_id>/fazendas")
@requer_permissao("usuarios:ler")
def listar_fazendas(usuario_id: str):
    """Fazendas vinculadas ao usuario na organizacao ativa."""
    return ok(UsuarioService.listar_fazendas(usuario_id))


@bp.post("/<usuario_id>/fazendas")
@requer_permissao("usuarios:gerenciar")
def vincular_fazenda(usuario_id: str):
    """Vincula (ou reativa) um usuario a uma fazenda."""
    return criado(UsuarioService.vincular_fazenda(usuario_id, json_body()))


@bp.delete("/<usuario_id>/fazendas/<fazenda_id>")
@requer_permissao("usuarios:gerenciar")
def desvincular_fazenda(usuario_id: str, fazenda_id: str):
    """Remove o vinculo do usuario com a fazenda."""
    UsuarioService.desvincular_fazenda(usuario_id, fazenda_id)
    return sem_conteudo()


def _bool_query(valor: str | None) -> bool | None:
    """Converte o parametro `ativo` da query em booleano (`None` se ausente)."""
    if valor is None:
        return None
    return valor.strip().lower() in {"1", "true", "sim", "yes"}
