"""Testes de API do dashboard."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.models.enums import StatusEmbarque, StatusPagamento
from tests.factories import (
    criar_cliente,
    criar_embalagem,
    criar_embarque,
    criar_funcionario,
    criar_inspecao,
    criar_lote,
    criar_pagamento,
    criar_pedido,
    criar_pomar,
)


def test_resumo_usa_dados_reais_do_banco(client, db):
    """O resumo reflete exatamente o que existe no banco."""
    session = db.session
    pomar = criar_pomar(session)
    lote = criar_lote(session, pomar=pomar, quantidade_kg=Decimal("500.00"))
    criar_inspecao(session, lote=lote)

    resposta = client.get("/api/dashboard/resumo")
    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]

    assert dados["producao"]["total_lotes"] == 1
    assert dados["producao"]["quantidade_colhida_kg"] == 500.0
    assert dados["producao"]["lotes_aprovados"] == 1
    assert dados["producao"]["lotes_reprovados"] == 0
    assert dados["embalagem"]["quantidade_embalada_kg"] == 0.0
    assert dados["embalagem"]["quantidade_disponivel_kg"] == 500.0
    assert dados["pedidos"]["total"] == 0
    assert dados["embarques"]["total"] == 0
    assert dados["pagamentos"]["total"] == 0


def test_resumo_conta_lotes_reprovados_e_nao_inspecionados(client, db):
    """Lotes reprovados e sem inspecao nao contam como aprovados."""
    session = db.session
    lote_aprovado = criar_lote(session)
    criar_inspecao(session, lote=lote_aprovado)
    lote_reprovado = criar_lote(session)
    criar_inspecao(session, lote=lote_reprovado, resultado="REPROVADO")
    criar_lote(session)

    dados = client.get("/api/dashboard/resumo").get_json()["data"]

    assert dados["producao"]["total_lotes"] == 3
    assert dados["producao"]["lotes_aprovados"] == 1
    assert dados["producao"]["lotes_reprovados"] == 1


def test_resumo_conta_embarques_documentos_e_pagamentos(client, db):
    """Contagens logisticas e financeiras vem do banco."""
    session = db.session
    responsavel = criar_funcionario(session, cargo="RESPONSAVEL_EMBARQUE")
    embarque = criar_embarque(session, responsavel=responsavel)
    criar_embalagem(session, embarque=embarque)

    pedido = criar_pedido(session)
    criar_pagamento(
        session, pedido=pedido, status=StatusPagamento.PAGO, data_pagamento=date.today()
    )

    dados = client.get("/api/dashboard/resumo").get_json()["data"]

    assert dados["embarques"]["total"] == 1
    assert dados["embarques"]["pendentes"] == 1
    assert dados["documentacao"]["total"] == 0
    assert dados["documentacao"]["embarques_sem_documentacao"] == 1
    assert dados["pagamentos"]["total"] == 1
    assert dados["pagamentos"]["pagos"] == 1
    assert dados["pagamentos"]["valor_pendente_usd"] == 0.0


def test_producao_agrupa_por_fazenda_e_pomar(client, db):
    """A producao vem agrupada por fazenda, com detalhe por pomar."""
    session = db.session
    pomar = criar_pomar(session, area_hectares=Decimal("12.50"))
    criar_lote(session, pomar=pomar, quantidade_kg=Decimal("300.00"))

    dados = client.get("/api/dashboard/producao").get_json()["data"]

    assert len(dados) == 1
    fazenda = dados[0]
    assert fazenda["total_lotes"] == 1
    assert fazenda["quantidade_colhida_kg"] == 300.0
    assert len(fazenda["pomares"]) == 1
    assert fazenda["pomares"][0]["area_hectares"] == 12.5


def test_producao_filtra_por_fazenda(client, db):
    """O filtro por fazenda restringe o resultado."""
    session = db.session
    pomar = criar_pomar(session)
    criar_lote(session, pomar=pomar)

    dados = client.get(f"/api/dashboard/producao?fazenda_id={pomar.fazenda_id}").get_json()["data"]
    assert len(dados) == 1

    dados_vazio = client.get("/api/dashboard/producao?fazenda_id=inexistente").get_json()["data"]
    assert dados_vazio == []


def test_pedidos_do_dashboard_mostram_saldo_e_situacao(client, db):
    """Pedidos sem atendimento aparecem como EM_ANDAMENTO."""
    session = db.session
    pedido = criar_pedido(
        session,
        quantidade_solicitada_kg=Decimal("1000.00"),
        preco_acordado_por_kg=Decimal("2.5000"),
    )

    dados = client.get("/api/dashboard/pedidos").get_json()["data"]

    assert len(dados) == 1
    assert dados[0]["pedido_id"] == pedido.id
    assert dados[0]["saldo_kg"] == 1000.0
    assert dados[0]["situacao"] == "EM_ANDAMENTO"
    assert dados[0]["valor_total_usd"] == 2500.0


def test_embarques_do_dashboard_incluem_peso_e_documentos(client, db):
    """O relatorio de embarques inclui peso total e contagem de documentos."""
    session = db.session
    responsavel = criar_funcionario(session, cargo="RESPONSAVEL_EMBARQUE")
    embarque = criar_embarque(session, responsavel=responsavel, status=StatusEmbarque.EM_TRANSITO)
    criar_embalagem(session, embarque=embarque, peso_total_kg=Decimal("800.00"))

    dados = client.get("/api/dashboard/embarques").get_json()["data"]

    assert dados["contagem"]["total"] == 1
    assert dados["contagem"]["em_transito"] == 1
    assert dados["embarques"][0]["peso_total_kg"] == 800.0
    assert dados["embarques"][0]["documentos_count"] == 0


def test_pagamentos_do_dashboard_destacam_atraso(client, db):
    """Pagamento vencido e pendente aparece como atrasado."""
    session = db.session
    pedido = criar_pedido(session)
    criar_pagamento(
        session,
        pedido=pedido,
        status=StatusPagamento.PENDENTE,
        data_vencimento=date.today() - timedelta(days=5),
    )

    dados = client.get("/api/dashboard/pagamentos").get_json()["data"]

    assert dados["contagem"]["atrasados"] == 1
    assert dados["pagamentos"][0]["atrasado"] is True
    assert dados["pagamentos"][0]["dias_atraso"] == 5
    assert dados["valor_pendente_usd"] > 0


def test_cliente_aparece_no_pagamento_do_dashboard(client, db):
    """O relatorio financeiro identifica o cliente do pedido."""
    session = db.session
    cliente = criar_cliente(session, nome="Importadora Aurora")
    pedido = criar_pedido(session, cliente=cliente)
    criar_pagamento(session, pedido=pedido)

    dados = client.get("/api/dashboard/pagamentos").get_json()["data"]

    assert dados["pagamentos"][0]["cliente_nome"] == "Importadora Aurora"
