"""Rotas de Documento de Exportacao."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.services.documento_service import DocumentoService
from app.utils.query import parse_pagination

bp = Blueprint("documentos", __name__, url_prefix="/documentos")


@bp.get("")
@requer_permissao("documentos:ler")
def listar():
    """Lista paginada de documentos de exportacao."""
    page, per_page = parse_pagination(request.args)
    itens, meta = DocumentoService.listar(
        embarque_id=request.args.get("embarque_id"),
        tipo=request.args.get("tipo"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    return ok(itens, meta=meta)


@bp.post("")
@requer_permissao("documentos:gerenciar")
def criar():
    """Cria um documento de exportacao."""
    return criado(DocumentoService.criar(json_body()))


@bp.get("/<documento_id>")
@requer_permissao("documentos:ler")
def obter(documento_id: str):
    """Detalhe de um documento de exportacao."""
    return ok(DocumentoService.obter(documento_id))


@bp.put("/<documento_id>")
@requer_permissao("documentos:gerenciar")
def atualizar(documento_id: str):
    """Atualiza um documento de exportacao."""
    return ok(DocumentoService.atualizar(documento_id, json_body()))


@bp.delete("/<documento_id>")
@requer_permissao("documentos:gerenciar")
def excluir(documento_id: str):
    """Exclui um documento de exportacao."""
    DocumentoService.excluir(documento_id)
    return sem_conteudo()


@bp.get("/<documento_id>/embarque")
@requer_permissao("embarques:ler")
def obter_embarque(documento_id: str):
    """Embarque do documento."""
    return ok(DocumentoService.obter_embarque(documento_id))
