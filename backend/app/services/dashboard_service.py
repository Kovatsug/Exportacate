"""Servico de dashboard: indicadores calculados sobre os dados reais do banco.

Nenhum numero aqui e ficticio: tudo vem de agregacoes sobre as tabelas do
dominio. Os calculos usam `Decimal` e sao convertidos para `float` apenas na
serializacao JSON.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from app import db
from app.auth.contexto import contexto_atual
from app.auth.escopo import filtro_organizacao
from app.models import (
    ClienteImportador,
    DocumentoExportacao,
    Embalagem,
    Embarque,
    Fazenda,
    InspecaoQualidade,
    LoteColheita,
    Pagamento,
    Pedido,
    Pomar,
)
from app.models.associations import embarque_pedido, lote_embalagem
from app.models.enums import ResultadoInspecao, StatusEmbarque, StatusPagamento
from app.services.quantidades import dias_de_atraso, pagamento_em_atraso

STATUS_NAO_INSPECIONADO = "NAO_INSPECIONADO"


def _organizacao_id() -> str:
    """Organizacao ativa (as agregacoes do dashboard sao escopadas por ela).

    Usa `id_organizacao()` (que le o *identity map* sem tocar o banco):
    acessar `organizacao.id` pode recarregar o objeto quando ele esta
    expirado (apos um `commit`/`rollback`), o que emite um SELECT extra e
    reentra no hook `do_orm_execute`.
    """
    from app.auth.contexto import id_organizacao

    if contexto_atual().organizacao is None:
        from app.exceptions import AuthorizationError

        raise AuthorizationError("Organizacao ativa nao informada.")
    return id_organizacao(contexto_atual())


def _resultado_atual_do_lote(lote_id: str) -> str | None:
    """Resultado da inspecao mais recente de um lote."""
    return db.session.execute(
        select(InspecaoQualidade.resultado)
        .where(InspecaoQualidade.lote_id == lote_id)
        .order_by(
            InspecaoQualidade.data_inspecao.desc(),
            InspecaoQualidade.created_at.desc(),
            InspecaoQualidade.id.desc(),
        )
        .limit(1)
    ).scalar_one_or_none()


def _lotes_com_status() -> list[dict[str, Any]]:
    """Lista de lotes com quantidade colhida, status de qualidade e qtd embalada."""
    organizacao_id = _organizacao_id()
    pesos_embalados: dict[str, Any] = dict(
        db.session.execute(
            select(lote_embalagem.c.lote_id, func.sum(lote_embalagem.c.quantidade_kg))
            .where(lote_embalagem.c.organizacao_id == organizacao_id)
            .group_by(lote_embalagem.c.lote_id)
        ).all()
    )
    lotes = db.session.execute(
        select(
            LoteColheita.id,
            LoteColheita.pomar_id,
            LoteColheita.variedade,
            LoteColheita.quantidade_kg,
        ).where(LoteColheita.organizacao_id == organizacao_id)
    ).all()

    resultado: list[dict[str, Any]] = []
    for lote_id, pomar_id, variedade, quantidade in lotes:
        status = _resultado_atual_do_lote(lote_id)
        status_texto = (
            status.value if isinstance(status, ResultadoInspecao) else STATUS_NAO_INSPECIONADO
        )
        embalado = Decimal(str(pesos_embalados.get(lote_id, 0) or 0))
        total = Decimal(str(quantidade or 0))
        disponivel = total - embalado
        resultado.append(
            {
                "id": lote_id,
                "pomar_id": pomar_id,
                "variedade": variedade,
                "quantidade_kg": total,
                "quantidade_embalada_kg": embalado,
                "quantidade_disponivel_kg": disponivel if disponivel > 0 else Decimal("0"),
                "status_qualidade": status_texto,
            }
        )
    return resultado


def _valor_total_pedido(pedido: Pedido) -> Decimal:
    return Decimal(str(pedido.quantidade_solicitada_kg)) * Decimal(
        str(pedido.preco_acordado_por_kg)
    )


def resumo() -> dict[str, Any]:
    """Indicadores gerais do ciclo exportador."""
    lotes = _lotes_com_status()

    total_colhida = sum((lote["quantidade_kg"] for lote in lotes), Decimal("0"))
    quantidade_aprovada = sum(
        (
            lote["quantidade_kg"]
            for lote in lotes
            if lote["status_qualidade"] == ResultadoInspecao.APROVADO.value
        ),
        Decimal("0"),
    )
    quantidade_embalada = sum((lote["quantidade_embalada_kg"] for lote in lotes), Decimal("0"))
    quantidade_disponivel = sum((lote["quantidade_disponivel_kg"] for lote in lotes), Decimal("0"))

    lotes_aprovados = sum(
        1 for lote in lotes if lote["status_qualidade"] == ResultadoInspecao.APROVADO.value
    )
    lotes_reprovados = sum(
        1 for lote in lotes if lote["status_qualidade"] == ResultadoInspecao.REPROVADO.value
    )

    pedidos = db.session.execute(select(Pedido)).scalars().all()
    total_pedidos = len(pedidos)
    valor_total = Decimal("0")
    em_andamento = 0
    atendidos = 0
    for pedido in pedidos:
        valor_total += _valor_total_pedido(pedido)
        atendido = Decimal(
            str(
                db.session.execute(
                    select(
                        func.coalesce(func.sum(embarque_pedido.c.quantidade_atendida_kg), 0)
                    ).where(
                        embarque_pedido.c.pedido_id == pedido.id,
                        filtro_organizacao(embarque_pedido.c.organizacao_id),
                    )
                ).scalar_one()
                or 0
            )
        )
        if atendido >= Decimal(str(pedido.quantidade_solicitada_kg)):
            atendidos += 1
        else:
            em_andamento += 1

    embarques = db.session.execute(select(Embarque)).scalars().all()
    contagem_status: dict[str, int] = {status.value: 0 for status in StatusEmbarque}
    for embarque in embarques:
        contagem_status[embarque.status.value] += 1

    total_documentos = db.session.execute(
        select(func.count())
        .select_from(DocumentoExportacao)
        .where(DocumentoExportacao.organizacao_id == _organizacao_id())
    ).scalar_one()
    embarques_com_documentos = set(
        db.session.execute(
            select(DocumentoExportacao.embarque_id)
            .where(DocumentoExportacao.organizacao_id == _organizacao_id())
            .distinct()
        )
        .scalars()
        .all()
    )
    embarques_sem_documentacao = sum(
        1 for embarque in embarques if embarque.id not in embarques_com_documentos
    )

    pagamentos = db.session.execute(select(Pagamento)).scalars().all()
    contagem_pagamento: dict[str, int] = {status.value: 0 for status in StatusPagamento}
    valor_pendente = Decimal("0")
    for pagamento in pagamentos:
        contagem_pagamento[pagamento.status.value] += 1
        if pagamento.status is not StatusPagamento.PAGO:
            valor_pendente += Decimal(str(pagamento.valor or 0))

    # Mesmo criterio do endpoint /dashboard/pagamentos: atraso e calculado pelo
    # vencimento (nao pelo status), para que os dois blocos nunca divirjam.
    pagamentos_atrasados = sum(
        1
        for pagamento in pagamentos
        if pagamento_em_atraso(pagamento.status.value, pagamento.data_vencimento)
    )
    # "Pendentes" e o complemento canonico de "atrasados" e "pagos": em aberto
    # e ainda nao vencido. Assim total = pendentes + atrasados + pagos.
    pagamentos_pendentes = sum(
        1
        for pagamento in pagamentos
        if pagamento.status is not StatusPagamento.PAGO
        and not pagamento_em_atraso(pagamento.status.value, pagamento.data_vencimento)
    )

    return {
        "producao": {
            "total_lotes": len(lotes),
            "quantidade_colhida_kg": float(total_colhida),
            "lotes_aprovados": lotes_aprovados,
            "lotes_reprovados": lotes_reprovados,
            "quantidade_aprovada_kg": float(quantidade_aprovada),
        },
        "embalagem": {
            "quantidade_embalada_kg": float(quantidade_embalada),
            "quantidade_disponivel_kg": float(quantidade_disponivel),
        },
        "pedidos": {
            "total": total_pedidos,
            "em_andamento": em_andamento,
            "atendidos": atendidos,
            "valor_total_usd": float(valor_total),
        },
        "embarques": {
            "total": len(embarques),
            "pendentes": contagem_status[StatusEmbarque.PREPARACAO.value],
            "em_transito": contagem_status[StatusEmbarque.EM_TRANSITO.value],
            "entregues": contagem_status[StatusEmbarque.ENTREGUE.value],
            "cancelados": contagem_status[StatusEmbarque.CANCELADO.value],
        },
        "documentacao": {
            "total": int(total_documentos),
            "embarques_sem_documentacao": int(embarques_sem_documentacao),
        },
        "pagamentos": {
            "total": len(pagamentos),
            "pendentes": pagamentos_pendentes,
            "atrasados": pagamentos_atrasados,
            "pagos": contagem_pagamento[StatusPagamento.PAGO.value],
            "valor_pendente_usd": float(valor_pendente),
        },
    }


def producao(fazenda_id: str | None = None) -> list[dict[str, Any]]:
    """Producao por fazenda (e por pomar), com filtros opcionais por fazenda."""
    lotes = _lotes_com_status()
    lotes_por_pomar: dict[str, list[dict[str, Any]]] = {}
    for lote in lotes:
        lotes_por_pomar.setdefault(lote["pomar_id"], []).append(lote)

    consulta = select(Pomar).order_by(Pomar.variedade)
    if fazenda_id:
        consulta = consulta.where(Pomar.fazenda_id == fazenda_id)
    pomares = db.session.execute(consulta).scalars().all()

    consulta_fazendas = select(Fazenda).order_by(Fazenda.nome)
    if fazenda_id:
        consulta_fazendas = consulta_fazendas.where(Fazenda.id == fazenda_id)
    fazendas = {fazenda.id: fazenda for fazenda in db.session.execute(consulta_fazendas).scalars()}

    resultado: list[dict[str, Any]] = []
    for fazenda in fazendas.values():
        pomares_da_fazenda = [pomar for pomar in pomares if pomar.fazenda_id == fazenda.id]
        lotes_da_fazenda = [
            lote for pomar in pomares_da_fazenda for lote in lotes_por_pomar.get(pomar.id, [])
        ]
        resultado.append(
            {
                "fazenda_id": fazenda.id,
                "fazenda_nome": fazenda.nome,
                "total_pomares": len(pomares_da_fazenda),
                "total_lotes": len(lotes_da_fazenda),
                "quantidade_colhida_kg": float(
                    sum((lote["quantidade_kg"] for lote in lotes_da_fazenda), Decimal("0"))
                ),
                "lotes_aprovados": sum(
                    1
                    for lote in lotes_da_fazenda
                    if lote["status_qualidade"] == ResultadoInspecao.APROVADO.value
                ),
                "lotes_reprovados": sum(
                    1
                    for lote in lotes_da_fazenda
                    if lote["status_qualidade"] == ResultadoInspecao.REPROVADO.value
                ),
                "quantidade_embalada_kg": float(
                    sum((lote["quantidade_embalada_kg"] for lote in lotes_da_fazenda), Decimal("0"))
                ),
                "quantidade_disponivel_kg": float(
                    sum(
                        (lote["quantidade_disponivel_kg"] for lote in lotes_da_fazenda),
                        Decimal("0"),
                    )
                ),
                "pomares": [
                    {
                        "pomar_id": pomar.id,
                        "variedade": pomar.variedade,
                        "area_hectares": float(pomar.area_hectares),
                        "total_lotes": len(lotes_por_pomar.get(pomar.id, [])),
                        "quantidade_colhida_kg": float(
                            sum(
                                (
                                    lote["quantidade_kg"]
                                    for lote in lotes_por_pomar.get(pomar.id, [])
                                ),
                                Decimal("0"),
                            )
                        ),
                        "lotes_aprovados": sum(
                            1
                            for lote in lotes_por_pomar.get(pomar.id, [])
                            if lote["status_qualidade"] == ResultadoInspecao.APROVADO.value
                        ),
                    }
                    for pomar in pomares_da_fazenda
                ],
            }
        )
    return resultado


def pedidos() -> list[dict[str, Any]]:
    """Pedidos agrupados por cliente, com totais de quantidade e valor."""
    cliente_ids = (
        db.session.execute(
            select(Pedido.cliente_id).where(Pedido.organizacao_id == _organizacao_id()).distinct()
        )
        .scalars()
        .all()
    )
    clientes = (
        {
            cliente.id: cliente
            for cliente in db.session.execute(
                select(ClienteImportador).where(ClienteImportador.id.in_(cliente_ids))
            )
            .scalars()
            .all()
        }
        if cliente_ids
        else {}
    )

    resultado: list[dict[str, Any]] = []
    for pedido in db.session.execute(select(Pedido).order_by(Pedido.prazo_entrega)).scalars().all():
        cliente = clientes.get(pedido.cliente_id)
        atendido = Decimal(
            str(
                db.session.execute(
                    select(
                        func.coalesce(func.sum(embarque_pedido.c.quantidade_atendida_kg), 0)
                    ).where(
                        embarque_pedido.c.pedido_id == pedido.id,
                        filtro_organizacao(embarque_pedido.c.organizacao_id),
                    )
                ).scalar_one()
                or 0
            )
        )
        solicitado = Decimal(str(pedido.quantidade_solicitada_kg))
        valor = _valor_total_pedido(pedido)
        resultado.append(
            {
                "pedido_id": pedido.id,
                "cliente_id": pedido.cliente_id,
                "cliente_nome": cliente.nome if cliente else None,
                "quantidade_solicitada_kg": float(solicitado),
                "quantidade_atendida_kg": float(atendido),
                "saldo_kg": float(solicitado - atendido),
                "preco_acordado_por_kg": float(pedido.preco_acordado_por_kg),
                "valor_total_usd": float(valor),
                "prazo_entrega": pedido.prazo_entrega.isoformat(),
                "situacao": "ATENDIDO" if atendido >= solicitado else "EM_ANDAMENTO",
                "dias_para_prazo": (pedido.prazo_entrega - date.today()).days,
            }
        )
    return resultado


def embarques() -> dict[str, Any]:
    """Embarques com peso, pedidos atendidos e situacao de documentacao."""
    documentos_por_embarque = dict(
        db.session.execute(
            select(DocumentoExportacao.embarque_id, func.count())
            .where(DocumentoExportacao.organizacao_id == _organizacao_id())
            .group_by(DocumentoExportacao.embarque_id)
        ).all()
    )
    peso_por_embarque = dict(
        db.session.execute(
            select(Embalagem.embarque_id, func.sum(Embalagem.peso_total_kg))
            .where(Embalagem.organizacao_id == _organizacao_id())
            .group_by(Embalagem.embarque_id)
        ).all()
    )

    lista: list[dict[str, Any]] = []
    for embarque in (
        db.session.execute(select(Embarque).order_by(Embarque.data_saida.desc())).scalars().all()
    ):
        lista.append(
            {
                "embarque_id": embarque.id,
                "status": embarque.status.value,
                "data_saida": embarque.data_saida.isoformat(),
                "data_prevista_chegada": (
                    embarque.data_prevista_chegada.isoformat()
                    if embarque.data_prevista_chegada
                    else None
                ),
                "transportadora": embarque.transportadora,
                "navio_rota": embarque.navio_rota,
                "peso_total_kg": float(peso_por_embarque.get(embarque.id, 0) or 0),
                "documentos_count": int(documentos_por_embarque.get(embarque.id, 0) or 0),
            }
        )

    contagem: dict[str, int] = {status.value: 0 for status in StatusEmbarque}
    for item in lista:
        contagem[item["status"]] += 1

    return {
        "contagem": {
            "total": len(lista),
            "pendentes": contagem[StatusEmbarque.PREPARACAO.value],
            "em_transito": contagem[StatusEmbarque.EM_TRANSITO.value],
            "entregues": contagem[StatusEmbarque.ENTREGUE.value],
            "cancelados": contagem[StatusEmbarque.CANCELADO.value],
        },
        "embarques": lista,
    }


def pagamentos() -> dict[str, Any]:
    """Pagamentos com atraso calculado e totais por situacao."""
    pedidos = {pedido.id: pedido for pedido in db.session.execute(select(Pedido)).scalars().all()}
    hoje = date.today()
    lista: list[dict[str, Any]] = []
    valor_pendente = Decimal("0")
    valor_pago = Decimal("0")
    for pagamento in (
        db.session.execute(select(Pagamento).order_by(Pagamento.data_vencimento)).scalars().all()
    ):
        pedido = pedidos.get(pagamento.pedido_id)
        atrasado = pagamento_em_atraso(pagamento.status.value, pagamento.data_vencimento, hoje=hoje)
        dias_atraso = dias_de_atraso(pagamento.status.value, pagamento.data_vencimento, hoje=hoje)
        valor = Decimal(str(pagamento.valor or 0))
        if pagamento.status is StatusPagamento.PAGO:
            valor_pago += valor
        else:
            valor_pendente += valor
        lista.append(
            {
                "pagamento_id": pagamento.id,
                "pedido_id": pagamento.pedido_id,
                "cliente_nome": pedido.cliente.nome if pedido else None,
                "valor": float(valor),
                "status": pagamento.status.value,
                "data_vencimento": pagamento.data_vencimento.isoformat(),
                "data_pagamento": (
                    pagamento.data_pagamento.isoformat() if pagamento.data_pagamento else None
                ),
                "dias_atraso": dias_atraso if atrasado else 0,
                "atrasado": atrasado,
            }
        )

    return {
        "contagem": {
            "total": len(lista),
            "pendentes": sum(
                1
                for item in lista
                if item["status"] != StatusPagamento.PAGO.value and not item["atrasado"]
            ),
            "atrasados": sum(1 for item in lista if item["atrasado"]),
            "pagos": sum(1 for item in lista if item["status"] == StatusPagamento.PAGO.value),
        },
        "valor_pendente_usd": float(valor_pendente),
        "valor_pago_usd": float(valor_pago),
        "pagamentos": lista,
    }
