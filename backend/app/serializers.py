"""Serializadores: conversao de modelos SQLAlchemy para JSON.

Os serializadores nunca acessam o banco. Contagens e agregados sao calculados
nos servicos e injetados via `extras`, evitando N+1 e mantendo a camada de
apresentacao deterministica.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any


def numero(valor: Any) -> float | None:
    """Converte `Decimal`/`int` para `float` JSON-safe."""
    if valor is None:
        return None
    if isinstance(valor, Decimal):
        return float(valor)
    return float(valor)


def data_iso(valor: date | datetime | None) -> str | None:
    """Converte data para ISO 8601."""
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor.isoformat()
    return valor.isoformat()


def _base(obj: Any) -> dict[str, Any]:
    return {
        "id": obj.id,
        "created_at": data_iso(getattr(obj, "created_at", None)),
        "updated_at": data_iso(getattr(obj, "updated_at", None)),
    }


def serialize_fazenda(
    fazenda: Any,
    *,
    pomares_count: int | None = None,
    lotes_count: int | None = None,
) -> dict[str, Any]:
    payload = _base(fazenda)
    payload.update(
        {
            "nome": fazenda.nome,
            "localizacao": fazenda.localizacao,
            "produtor_responsavel": fazenda.produtor_responsavel,
        }
    )
    if pomares_count is not None:
        payload["pomares_count"] = pomares_count
    if lotes_count is not None:
        payload["lotes_count"] = lotes_count
    return payload


def serialize_pomar(
    pomar: Any,
    *,
    fazenda_nome: str | None = None,
    lotes_count: int | None = None,
) -> dict[str, Any]:
    payload = _base(pomar)
    payload.update(
        {
            "fazenda_id": pomar.fazenda_id,
            "variedade": pomar.variedade,
            "area_hectares": numero(pomar.area_hectares),
        }
    )
    if fazenda_nome is not None:
        payload["fazenda_nome"] = fazenda_nome
    if lotes_count is not None:
        payload["lotes_count"] = lotes_count
    return payload


def serialize_lote(
    lote: Any,
    *,
    pomar_variedade: str | None = None,
    fazenda_id: str | None = None,
    fazenda_nome: str | None = None,
    status_qualidade: str | None = None,
    quantidade_embalada_kg: float | None = None,
    quantidade_disponivel_kg: float | None = None,
    inspecoes_count: int | None = None,
) -> dict[str, Any]:
    payload = _base(lote)
    payload.update(
        {
            "pomar_id": lote.pomar_id,
            "data_colheita": data_iso(lote.data_colheita),
            "quantidade_kg": numero(lote.quantidade_kg),
            "variedade": lote.variedade,
        }
    )
    if pomar_variedade is not None:
        payload["pomar_variedad"] = pomar_variedade
    if fazenda_id is not None:
        payload["fazenda_id"] = fazenda_id
    if fazenda_nome is not None:
        payload["fazenda_nome"] = fazenda_nome
    if status_qualidade is not None:
        payload["status_qualidade"] = status_qualidade
    if quantidade_embalada_kg is not None:
        payload["quantidade_embalada_kg"] = quantidade_embalada_kg
    if quantidade_disponivel_kg is not None:
        payload["quantidade_disponivel_kg"] = quantidade_disponivel_kg
    if inspecoes_count is not None:
        payload["inspecoes_count"] = inspecoes_count
    return payload


def serialize_inspecao(
    inspecao: Any,
    *,
    inspetor_nome: str | None = None,
) -> dict[str, Any]:
    payload = _base(inspecao)
    payload.update(
        {
            "lote_id": inspecao.lote_id,
            "inspetor_id": inspecao.inspetor_id,
            "classificacao": inspecao.classificacao,
            "percentual_defeitos": numero(inspecao.percentual_defeitos),
            "resultado": inspecao.resultado.value,
            "observacoes": inspecao.observacoes,
            "data_inspecao": data_iso(inspecao.data_inspecao),
        }
    )
    if inspetor_nome is not None:
        payload["inspetor_nome"] = inspetor_nome
    return payload


def serialize_embalagem(
    embalagem: Any,
    *,
    lotes: list[dict[str, Any]] | None = None,
    rastreabilidade: str | None = None,
) -> dict[str, Any]:
    payload = _base(embalagem)
    payload.update(
        {
            "embarque_id": embalagem.embarque_id,
            "tipo": embalagem.tipo.value,
            "peso_total_kg": numero(embalagem.peso_total_kg),
            "quantidade_unidades": embalagem.quantidade_unidades,
        }
    )
    if lotes is not None:
        payload["lotes"] = lotes
    if rastreabilidade is not None:
        payload["rastreabilidade"] = rastreabilidade
    return payload


def serialize_embarque(
    embarque: Any,
    *,
    responsavel_nome: str | None = None,
    peso_total_kg: float | None = None,
    embalagens_count: int | None = None,
    documentos_count: int | None = None,
    pedidos: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    payload = _base(embarque)
    payload.update(
        {
            "data_saida": data_iso(embarque.data_saida),
            "data_prevista_chegada": data_iso(embarque.data_prevista_chegada),
            "transportadora": embarque.transportadora,
            "navio_rota": embarque.navio_rota,
            "status": embarque.status.value,
            "observacoes": embarque.observacoes,
            "responsavel_id": embarque.responsavel_id,
        }
    )
    if responsavel_nome is not None:
        payload["responsavel_nome"] = responsavel_nome
    if peso_total_kg is not None:
        payload["peso_total_kg"] = peso_total_kg
    if embalagens_count is not None:
        payload["embalagens_count"] = embalagens_count
    if documentos_count is not None:
        payload["documentos_count"] = documentos_count
    if pedidos is not None:
        payload["pedidos"] = pedidos
    return payload


def serialize_cliente(cliente: Any, *, pedidos_count: int | None = None) -> dict[str, Any]:
    payload = _base(cliente)
    payload.update(
        {
            "nome": cliente.nome,
            "pais": cliente.pais,
            "contato_nome": cliente.contato_nome,
            "contato_email": cliente.contato_email,
            "contato_telefone": cliente.contato_telefone,
            "endereco": cliente.endereco,
        }
    )
    if pedidos_count is not None:
        payload["pedidos_count"] = pedidos_count
    return payload


def serialize_pedido(
    pedido: Any,
    *,
    cliente_nome: str | None = None,
    quantidade_atendida_kg: float | None = None,
    saldo_kg: float | None = None,
    embarques_count: int | None = None,
    pagamento: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = _base(pedido)
    quantidade = numero(pedido.quantidade_solicitada_kg) or 0.0
    preco = numero(pedido.preco_acordado_por_kg) or 0.0
    # O total e calculado em Decimal (como no servico) e so entao serializado,
    # para que o valor exibido seja o mesmo usado como teto de pagamento.
    total = Decimal(str(pedido.quantidade_solicitada_kg or 0)) * Decimal(
        str(pedido.preco_acordado_por_kg or 0)
    )
    payload.update(
        {
            "cliente_id": pedido.cliente_id,
            "quantidade_solicitada_kg": quantidade,
            "preco_acordado_por_kg": preco,
            "valor_total": float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "prazo_entrega": data_iso(pedido.prazo_entrega),
        }
    )
    if cliente_nome is not None:
        payload["cliente_nome"] = cliente_nome
    if quantidade_atendida_kg is not None:
        payload["quantidade_atendida_kg"] = quantidade_atendida_kg
    if saldo_kg is not None:
        payload["saldo_kg"] = saldo_kg
    if embarques_count is not None:
        payload["embarques_count"] = embarques_count
    if pagamento is not None:
        payload["pagamento"] = pagamento
    return payload


def serialize_documento(documento: Any) -> dict[str, Any]:
    payload = _base(documento)
    payload.update(
        {
            "embarque_id": documento.embarque_id,
            "tipo": documento.tipo.value,
            "numero": documento.numero,
            "data_emissao": data_iso(documento.data_emissao),
            "data_validade": data_iso(documento.data_validade),
            "arquivo_url": documento.arquivo_url,
        }
    )
    return payload


def serialize_pagamento(
    pagamento: Any,
    *,
    pedido_id: str | None = None,
    dias_atraso: int | None = None,
    atrasado: bool | None = None,
    valor_total_pedido: float | None = None,
) -> dict[str, Any]:
    payload = _base(pagamento)
    payload.update(
        {
            "pedido_id": pagamento.pedido_id,
            "valor": numero(pagamento.valor),
            "data_pagamento": data_iso(pagamento.data_pagamento),
            "data_vencimento": data_iso(pagamento.data_vencimento),
            "status": pagamento.status.value,
            "forma_pagamento": pagamento.forma_pagamento,
            "observacoes": pagamento.observacoes,
        }
    )
    if pedido_id is not None:
        payload["pedido_id"] = pedido_id
    if dias_atraso is not None:
        payload["dias_atraso"] = dias_atraso
    if atrasado is not None:
        payload["atrasado"] = atrasado
    if valor_total_pedido is not None:
        payload["valor_total_pedido"] = valor_total_pedido
    return payload


def serialize_funcionario(
    funcionario: Any,
    *,
    inspecoes_count: int | None = None,
    embarques_count: int | None = None,
) -> dict[str, Any]:
    payload = _base(funcionario)
    payload.update(
        {
            "nome": funcionario.nome,
            "cargo": funcionario.cargo.value,
            "email": funcionario.email,
            "telefone": funcionario.telefone,
        }
    )
    if inspecoes_count is not None:
        payload["inspecoes_count"] = inspecoes_count
    if embarques_count is not None:
        payload["embarques_count"] = embarques_count
    return payload
