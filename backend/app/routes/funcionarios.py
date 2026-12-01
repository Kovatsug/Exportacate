"""Rotas de Funcionario."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.services.funcionario_service import FuncionarioService
from app.utils.query import parse_pagination

bp = Blueprint("funcionarios", __name__, url_prefix="/funcionarios")


@bp.get("")
@requer_permissao("funcionarios:ler")
def listar():
    """Lista paginada de funcionarios."""
    page, per_page = parse_pagination(request.args)
    itens, meta = FuncionarioService.listar(
        cargo=request.args.get("cargo"),
        q=request.args.get("q"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    return ok(itens, meta=meta)


@bp.post("")
@requer_permissao("funcionarios:gerenciar")
def criar():
    """Cria um funcionario."""
    return criado(FuncionarioService.criar(json_body()))


@bp.get("/<funcionario_id>")
@requer_permissao("funcionarios:ler")
def obter(funcionario_id: str):
    """Detalhe de um funcionario."""
    return ok(FuncionarioService.obter(funcionario_id))


@bp.put("/<funcionario_id>")
@requer_permissao("funcionarios:gerenciar")
def atualizar(funcionario_id: str):
    """Atualiza um funcionario."""
    return ok(FuncionarioService.atualizar(funcionario_id, json_body()))


@bp.delete("/<funcionario_id>")
@requer_permissao("funcionarios:gerenciar")
def excluir(funcionario_id: str):
    """Exclui um funcionario."""
    FuncionarioService.excluir(funcionario_id)
    return sem_conteudo()


@bp.get("/<funcionario_id>/inspecoes")
@requer_permissao("inspecoes:ler")
def listar_inspecoes(funcionario_id: str):
    """Inspecoes realizadas pelo funcionario."""
    return ok(FuncionarioService.listar_inspecoes(funcionario_id))


@bp.get("/<funcionario_id>/embarques")
@requer_permissao("embarques:ler")
def listar_embarques(funcionario_id: str):
    """Embarques sob responsabilidade do funcionario."""
    return ok(FuncionarioService.listar_embarques(funcionario_id))
