"""Schemas de entrada dos recursos de logistica (embalagens e embarques).

As regras de negocio ficam nos servicos; aqui apenas normalizamos e validamos
os payloads HTTP (tipos, formatos e campos obrigatorios).
"""

from __future__ import annotations

from typing import Any

from app.exceptions import BusinessRuleError, ValidationError
from app.models.enums import StatusEmbarque, TipoEmbalagem
from app.schemas.validation import (
    get_date,
    get_decimal,
    get_enum,
    get_int,
    get_str,
    reject_unknown,
)

CAMPOS_EMBALAGEM = {
    "embarque_id",
    "tipo",
    "peso_total_kg",
    "quantidade_unidades",
    "lotes",
}
CAMPOS_LINKS_EMBALAGEM = {"lote_id", "quantidade_kg"}
CAMPOS_EMBARQUE = {
    "data_saida",
    "data_prevista_chegada",
    "transportadora",
    "navio_rota",
    "status",
    "observacoes",
    "responsavel_id",
    "pedidos",
}
CAMPOS_LINK_PEDIDO = {"pedido_id", "quantidade_atendida_kg"}
CAMPOS_STATUS_EMBARQUE = {"status"}


def _exigir_lista(valor: Any, campo: str) -> list[Any]:
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise ValidationError(
            f"Campo '{campo}' deve ser uma lista.", details={campo: "Formato invalido."}
        )
    return valor


def parse_lotes(valor: Any) -> list[dict[str, Any]]:
    """Normaliza a lista de lotes vinculados a uma embalagem."""
    itens: list[dict[str, Any]] = []
    for item in _exigir_lista(valor, "lotes"):
        if not isinstance(item, dict):
            raise ValidationError(
                "Cada item de 'lotes' deve ser um objeto.",
                details={"lotes": "Item invalido."},
            )
        reject_unknown(item, CAMPOS_LINKS_EMBALAGEM)
        itens.append(
            {
                "lote_id": get_str(item, "lote_id", max_length=36),
                "quantidade_kg": get_decimal(
                    item, "quantidade_kg", min_value="0.01", decimal_places=2
                ),
            }
        )
    return itens


def parse_pedidos(valor: Any) -> list[dict[str, Any]]:
    """Normaliza a lista de pedidos atendidos por um embarque."""
    itens: list[dict[str, Any]] = []
    for item in _exigir_lista(valor, "pedidos"):
        if not isinstance(item, dict):
            raise ValidationError(
                "Cada item de 'pedidos' deve ser um objeto.",
                details={"pedidos": "Item invalido."},
            )
        reject_unknown(item, CAMPOS_LINK_PEDIDO)
        itens.append(
            {
                "pedido_id": get_str(item, "pedido_id", max_length=36),
                "quantidade_atendida_kg": get_decimal(
                    item, "quantidade_atendida_kg", min_value="0.01", decimal_places=2
                ),
            }
        )
    return itens


def parse_embalagem(dados: dict[str, Any], *, parcial: bool = False) -> dict[str, Any]:
    """Normaliza o payload de criacao/atualizacao de uma embalagem."""
    reject_unknown(dados, CAMPOS_EMBALAGEM)
    if parcial:
        # Campos com regra propria (sub-recursos) nao sao aceitos na edicao:
        # aceitar e ignorar perderia dados silenciosamente.
        if "embarque_id" in dados:
            raise ValidationError(
                "A embalagem nao pode ser transferida para outro embarque.",
                details={"embarque_id": "Imoveis entre embarques."},
            )
        if "lotes" in dados:
            raise ValidationError(
                "Os lotes da embalagem devem ser gerenciados pelos sub-recursos.",
                details={"lotes": "Use POST/DELETE /api/embalagens/{id}/lotes."},
            )
    payload: dict[str, Any] = {}
    if not parcial or "embarque_id" in dados:
        payload["embarque_id"] = get_str(dados, "embarque_id", max_length=36)
    if not parcial or "tipo" in dados:
        payload["tipo"] = get_enum(dados, "tipo", TipoEmbalagem)
    if "peso_total_kg" in dados:
        payload["peso_total_kg"] = get_decimal(
            dados, "peso_total_kg", min_value="0", decimal_places=2
        )
    if "quantidade_unidades" in dados:
        payload["quantidade_unidades"] = get_int(
            dados,
            "quantidade_unidades",
            required=False,
            default=None,
            min_value=1,
            nullable=True,
        )
    if "lotes" in dados:
        payload["lotes"] = parse_lotes(dados["lotes"])
    return payload


def parse_lote_embalagem(dados: dict[str, Any]) -> dict[str, Any]:
    """Normaliza o payload de vinculo de lote em uma embalagem."""
    reject_unknown(dados, CAMPOS_LINKS_EMBALAGEM)
    return {
        "lote_id": get_str(dados, "lote_id", max_length=36),
        "quantidade_kg": get_decimal(dados, "quantidade_kg", min_value="0.01", decimal_places=2),
    }


def parse_embarque(dados: dict[str, Any], *, parcial: bool = False) -> dict[str, Any]:
    """Normaliza o payload de criacao/atualizacao de um embarque."""
    reject_unknown(dados, CAMPOS_EMBARQUE)
    if parcial and "pedidos" in dados:
        # O vinculo de pedidos tem endpoint proprio: aceitar e ignorar
        # perderia dados silenciosamente.
        raise ValidationError(
            "Os pedidos atendidos devem ser gerenciados pelos sub-recursos.",
            details={"pedidos": "Use POST/DELETE /api/embarques/{id}/pedidos."},
        )
    payload: dict[str, Any] = {}
    if not parcial or "data_saida" in dados:
        payload["data_saida"] = get_date(dados, "data_saida")
    if "data_prevista_chegada" in dados:
        payload["data_prevista_chegada"] = get_date(
            dados, "data_prevista_chegada", required=False, default=None
        )
    if not parcial or "transportadora" in dados:
        payload["transportadora"] = get_str(dados, "transportadora", max_length=150)
    if "navio_rota" in dados:
        payload["navio_rota"] = get_str(
            dados, "navio_rota", required=False, default=None, max_length=150
        )
    if "status" in dados:
        if parcial:
            # O status tem endpoint proprio (POST /api/embarques/{id}/status),
            # que valida a maquina de transicoes.
            raise ValidationError(
                "O status do embarque nao pode ser alterado na edicao.",
                details={
                    "status": (
                        "Use POST /api/embarques/{id}/status para alterar o status do embarque."
                    )
                },
            )
        status = get_enum(dados, "status", StatusEmbarque)
        if status is not StatusEmbarque.PREPARACAO:
            raise BusinessRuleError(
                "Todo embarque comeca em PREPARACAO.",
                details={
                    "status": (
                        "Use POST /api/embarques/{id}/status para alterar o status do embarque."
                    )
                },
            )
        payload["status"] = status
    if "observacoes" in dados:
        payload["observacoes"] = get_str(
            dados, "observacoes", required=False, default=None, max_length=2000
        )
    if not parcial or "responsavel_id" in dados:
        payload["responsavel_id"] = get_str(dados, "responsavel_id", max_length=36)
    if "pedidos" in dados:
        payload["pedidos"] = parse_pedidos(dados["pedidos"])
    return payload


def parse_embarque_pedido(dados: dict[str, Any]) -> dict[str, Any]:
    """Normaliza o payload de vinculo de pedido em um embarque."""
    reject_unknown(dados, CAMPOS_LINK_PEDIDO)
    return {
        "pedido_id": get_str(dados, "pedido_id", max_length=36),
        "quantidade_atendida_kg": get_decimal(
            dados, "quantidade_atendida_kg", min_value="0.01", decimal_places=2
        ),
    }


def parse_status_embarque(dados: dict[str, Any]) -> dict[str, Any]:
    """Normaliza o payload de transicao de status do embarque."""
    reject_unknown(dados, CAMPOS_STATUS_EMBARQUE)
    return {"status": get_enum(dados, "status", StatusEmbarque)}
