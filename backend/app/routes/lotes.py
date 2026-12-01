"""Rotas de Lote de Colheita."""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import requer_permissao
from app.routes.helpers import criado, json_body, ok, sem_conteudo
from app.serializers import (
    serialize_embalagem,
    serialize_embarque,
    serialize_fazenda,
    serialize_inspecao,
    serialize_lote,
    serialize_pomar,
)
from app.services.inspecao_service import InspecaoService
from app.services.lote_service import LoteService
from app.utils.query import parse_pagination

bp = Blueprint("lotes", __name__, url_prefix="/lotes")


@bp.get("")
@requer_permissao("lotes:ler")
def listar():
    """Lista paginada de lotes de colheita."""
    page, per_page = parse_pagination(request.args)
    itens, meta = LoteService.listar(
        pomar_id=request.args.get("pomar_id"),
        fazenda_id=request.args.get("fazenda_id"),
        variedade=request.args.get("variedade"),
        status_qualidade=request.args.get("status_qualidade"),
        data_inicio=request.args.get("data_inicio"),
        data_fim=request.args.get("data_fim"),
        q=request.args.get("q"),
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    contexto = LoteService.contexto(itens)
    return ok([serialize_lote(lote, **contexto.get(lote.id, {})) for lote in itens], meta=meta)


@bp.post("")
@requer_permissao("lotes:gerenciar")
def criar():
    """Cria um lote de colheita."""
    lote = LoteService.criar(json_body())
    contexto = LoteService.contexto([lote]).get(lote.id, {})
    return criado(serialize_lote(lote, **contexto))


@bp.get("/<lote_id>")
@requer_permissao("lotes:ler")
def obter(lote_id: str):
    """Detalhe de um lote de colheita."""
    lote = LoteService.obter(lote_id)
    contexto = LoteService.contexto([lote]).get(lote.id, {})
    return ok(serialize_lote(lote, **contexto))


@bp.put("/<lote_id>")
@requer_permissao("lotes:gerenciar")
def atualizar(lote_id: str):
    """Atualiza um lote de colheita."""
    lote = LoteService.atualizar(lote_id, json_body())
    contexto = LoteService.contexto([lote]).get(lote.id, {})
    return ok(serialize_lote(lote, **contexto))


@bp.delete("/<lote_id>")
@requer_permissao("lotes:gerenciar")
def excluir(lote_id: str):
    """Exclui um lote de colheita."""
    LoteService.excluir(lote_id)
    return sem_conteudo()


@bp.get("/<lote_id>/inspecoes")
@requer_permissao("inspecoes:ler")
def listar_inspecoes(lote_id: str):
    """Historico de inspecoes do lote."""
    LoteService.obter(lote_id)
    page, per_page = parse_pagination(request.args)
    itens, meta = InspecaoService.listar(
        lote_id=lote_id,
        page=page,
        per_page=per_page,
        sort=request.args.get("sort"),
        order=request.args.get("order"),
    )
    contexto = InspecaoService.contexto(itens)
    return ok(
        [serialize_inspecao(inspecao, **contexto.get(inspecao.id, {})) for inspecao in itens],
        meta=meta,
    )


@bp.get("/<lote_id>/embalagens")
@requer_permissao("embalagens:ler")
def listar_embalagens(lote_id: str):
    """Embalagens que contem o lote."""
    page, per_page = parse_pagination(request.args)
    itens, meta = LoteService.listar_embalagens(lote_id, page=page, per_page=per_page)
    return ok(
        [
            {
                **serialize_embalagem(embalagem),
                "quantidade_do_lote_kg": float(quantidade),
            }
            for embalagem, quantidade in itens
        ],
        meta=meta,
    )


@bp.get("/<lote_id>/historico")
@requer_permissao("lotes:ler")
def historico(lote_id: str):
    """Linha do tempo do lote: pomar, inspecoes, embalagens e embarques."""
    dados = LoteService.historico(lote_id)
    return ok(
        {
            "lote": serialize_lote(dados["lote"], **dados["lote_extras"]),
            "pomar": (
                serialize_pomar(dados["pomar"], **dados["pomar_extras"])
                if dados["pomar"] is not None
                else None
            ),
            "fazenda": (
                serialize_fazenda(dados["fazenda"]) if dados["fazenda"] is not None else None
            ),
            "inspecoes": [
                serialize_inspecao(inspecao, **dados["inspecoes_extras"].get(inspecao.id, {}))
                for inspecao in dados["inspecoes"]
            ],
            "embalagens": [
                {
                    **serialize_embalagem(item["embalagem"]),
                    "quantidade_do_lote_kg": float(item["quantidade_kg"]),
                }
                for item in dados["embalagens"]
            ],
            "embarques": [
                {
                    **serialize_embarque(item["embarque"]),
                    "documentos": [
                        {
                            "id": documento.id,
                            "tipo": documento.tipo.value,
                            "numero": documento.numero,
                            "data_emissao": documento.data_emissao.isoformat(),
                        }
                        for documento in item["documentos"]
                    ],
                }
                for item in dados["embarques"]
            ],
        }
    )
