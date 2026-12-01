"""Rotas de Embarque."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.models.enums import StatusEmbarque
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.schemas.logistica import (
    parse_embarque,
    parse_embarque_pedido,
    parse_status_embarque,
)
from app.schemas.validation import get_enum
from app.serializers import serialize_documento, serialize_embalagem, serialize_embarque
from app.services.embarque_service import EmbarqueService
from app.utils.query import parse_pagination

bp = Blueprint("embarques", __name__, url_prefix="/embarques")


@bp.get("")
@requer_permissao("embarques:ler")
def listar():
    """Lista paginada de embarques."""
    page, per_page = parse_pagination(request.args)
    status = request.args.get("status")
    itens, meta = EmbarqueService.listar(
        status=(
            get_enum({"status": status}, "status", StatusEmbarque) if status is not None else None
        ),
        responsavel_id=request.args.get("responsavel_id"),
        transportadora=request.args.get("transportadora"),
        data_inicio=request.args.get("data_inicio"),
        data_fim=request.args.get("data_fim"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    return ok([serialize_embarque(embarque) for embarque in itens], meta=meta)


@bp.post("")
@requer_permissao("embarques:gerenciar")
def criar():
    """Cria um embarque (e vincula pedidos, se informados)."""
    payload = parse_embarque(json_body())
    embarque, extras = EmbarqueService.criar(payload)
    return criado(serialize_embarque(embarque, **extras))


@bp.get("/<embarque_id>")
@requer_permissao("embarques:ler")
def obter(embarque_id: str):
    """Detalhe de um embarque."""
    embarque, extras = EmbarqueService.obter(embarque_id)
    return ok(serialize_embarque(embarque, **extras))


@bp.put("/<embarque_id>")
@requer_permissao("embarques:gerenciar")
def atualizar(embarque_id: str):
    """Atualiza um embarque."""
    payload = parse_embarque(json_body(), parcial=True)
    embarque, extras = EmbarqueService.atualizar(embarque_id, payload)
    return ok(serialize_embarque(embarque, **extras))


@bp.delete("/<embarque_id>")
@requer_permissao("embarques:gerenciar")
def excluir(embarque_id: str):
    """Exclui um embarque."""
    EmbarqueService.excluir(embarque_id)
    return sem_conteudo()


@bp.post("/<embarque_id>/status")
@requer_permissao("embarques:gerenciar")
def alterar_status(embarque_id: str):
    """Aplica uma transicao de status no embarque."""
    payload = parse_status_embarque(json_body())
    embarque, extras = EmbarqueService.alterar_status(embarque_id, payload["status"])
    return ok(serialize_embarque(embarque, **extras))


@bp.post("/<embarque_id>/pedidos")
@requer_permissao("embarques:gerenciar")
def vincular_pedido(embarque_id: str):
    """Vincula (ou atualiza) um pedido atendido pelo embarque."""
    payload = parse_embarque_pedido(json_body())
    embarque, extras = EmbarqueService.vincular_pedido(
        embarque_id, payload["pedido_id"], payload["quantidade_atendida_kg"]
    )
    return ok(serialize_embarque(embarque, **extras))


@bp.delete("/<embarque_id>/pedidos/<pedido_id>")
@requer_permissao("embarques:gerenciar")
def remover_pedido(embarque_id: str, pedido_id: str):
    """Remove o vinculo entre o embarque e o pedido."""
    embarque, extras = EmbarqueService.remover_pedido(embarque_id, pedido_id)
    return ok(serialize_embarque(embarque, **extras))


@bp.get("/<embarque_id>/embalagens")
@requer_permissao("embalagens:ler")
def listar_embalagens(embarque_id: str):
    """Embalagens do embarque."""
    page, per_page = parse_pagination(request.args)
    itens, meta = EmbarqueService.listar_embalagens(embarque_id, page=page, per_page=per_page)
    return ok([serialize_embalagem(embalagem) for embalagem in itens], meta=meta)


@bp.get("/<embarque_id>/documentos")
@requer_permissao("documentos:ler")
def listar_documentos(embarque_id: str):
    """Documentos de exportacao do embarque."""
    page, per_page = parse_pagination(request.args)
    itens, meta = EmbarqueService.listar_documentos(embarque_id, page=page, per_page=per_page)
    return ok([serialize_documento(documento) for documento in itens], meta=meta)
