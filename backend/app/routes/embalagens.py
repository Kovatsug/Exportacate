"""Rotas de Embalagem."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.models.enums import TipoEmbalagem
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.schemas.logistica import (
    parse_embalagem,
    parse_lote_embalagem,
)
from app.schemas.validation import get_enum
from app.serializers import serialize_embalagem
from app.services.embalagem_service import EmbalagemService
from app.utils.query import parse_pagination

bp = Blueprint("embalagens", __name__, url_prefix="/embalagens")


@bp.get("")
@requer_permissao("embalagens:ler")
def listar():
    """Lista paginada de embalagens."""
    page, per_page = parse_pagination(request.args)
    tipo = request.args.get("tipo")
    itens, meta = EmbalagemService.listar(
        embarque_id=request.args.get("embarque_id"),
        tipo=(get_enum({"tipo": tipo}, "tipo", TipoEmbalagem) if tipo is not None else None),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    return ok([serialize_embalagem(embalagem) for embalagem in itens], meta=meta)


@bp.post("")
@requer_permissao("embalagens:gerenciar")
def criar():
    """Cria uma embalagem (e vincula lotes, se informados)."""
    payload = parse_embalagem(json_body())
    embalagem, extras = EmbalagemService.criar(payload)
    return criado(serialize_embalagem(embalagem, **extras))


@bp.get("/<embalagem_id>")
@requer_permissao("embalagens:ler")
def obter(embalagem_id: str):
    """Detalhe de uma embalagem."""
    embalagem, extras = EmbalagemService.obter(embalagem_id)
    return ok(serialize_embalagem(embalagem, **extras))


@bp.put("/<embalagem_id>")
@requer_permissao("embalagens:gerenciar")
def atualizar(embalagem_id: str):
    """Atualiza uma embalagem."""
    payload = parse_embalagem(json_body(), parcial=True)
    embalagem, extras = EmbalagemService.atualizar(embalagem_id, payload)
    return ok(serialize_embalagem(embalagem, **extras))


@bp.delete("/<embalagem_id>")
@requer_permissao("embalagens:gerenciar")
def excluir(embalagem_id: str):
    """Exclui uma embalagem."""
    EmbalagemService.excluir(embalagem_id)
    return sem_conteudo()


@bp.post("/<embalagem_id>/lotes")
@requer_permissao("embalagens:gerenciar")
def adicionar_lote(embalagem_id: str):
    """Adiciona (ou atualiza) um lote na embalagem e recalcula o peso."""
    payload = parse_lote_embalagem(json_body())
    embalagem, extras = EmbalagemService.adicionar_lote(
        embalagem_id, payload["lote_id"], payload["quantidade_kg"]
    )
    return ok(serialize_embalagem(embalagem, **extras))


@bp.delete("/<embalagem_id>/lotes/<lote_id>")
@requer_permissao("embalagens:gerenciar")
def remover_lote(embalagem_id: str, lote_id: str):
    """Remove o vinculo entre a embalagem e o lote."""
    embalagem, extras = EmbalagemService.remover_lote(embalagem_id, lote_id)
    return ok(serialize_embalagem(embalagem, **extras))


@bp.get("/<embalagem_id>/rastreabilidade")
@requer_permissao("embalagens:ler")
def rastreabilidade(embalagem_id: str):
    """Rastreabilidade da embalagem (lotes, origem e embarque)."""
    dados = EmbalagemService.rastreabilidade(embalagem_id)
    return ok(
        {
            "embalagem": serialize_embalagem(dados["embalagem"]),
            "lotes": dados["lotes"],
            "embarque": (
                {
                    "id": dados["embarque"].id,
                    "status": dados["embarque"].status.value,
                    "data_saida": dados["embarque"].data_saida.isoformat(),
                    "transportadora": dados["embarque"].transportadora,
                    "navio_rota": dados["embarque"].navio_rota,
                }
                if dados["embarque"] is not None
                else None
            ),
        }
    )
