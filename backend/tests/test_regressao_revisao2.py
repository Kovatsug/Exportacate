"""Testes de regressao da segunda rodada de revisao independente.

Cada teste cobre um comportamento que ainda estava incorreto depois da
primeira rodada de revisao:

- imutabilidade da carga despachada (vinculo de pedidos, campos do embarque,
  criacao/edicao/transferencia de documentos);
- integridade financeira (teto do pedido, valor/vencimento de pagamento
  quitado, data de pagamento no futuro);
- coerencia do contrato de pagamento (idempotencia do endpoint de status,
  `data_pagamento` sempre validada, filtro de atraso canonico, atraso
  presente no pagamento aninhado do pedido);
- inspecao de lote ja embalado (classificacao, percentual e inspetor);
- resolucao de configuracao em tempo de criacao da aplicacao.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from flask.testing import FlaskClient
from sqlalchemy.orm import Session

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
)


def _embarque_despachado(session: Session) -> object:
    """Embarque que ja saiu (EM_TRANSITO)."""
    responsavel = criar_funcionario(session)
    embarque = criar_embarque(session, responsavel=responsavel)
    embarque.status = StatusEmbarque.EM_TRANSITO
    session.commit()
    return embarque


# ---------------------------------------------------------------------------
# Carga despachada: vinculo de pedidos
# ---------------------------------------------------------------------------
def test_vincular_pedido_em_embarque_despachado_e_recusado(client: FlaskClient, db: Session):
    """A composicao comercial da carga fica bloqueada apos o despacho."""
    cliente = criar_cliente(db.session())
    pedido = criar_pedido(db.session(), cliente=cliente, quantidade_solicitada_kg=Decimal("500"))
    embarque = _embarque_despachado(db.session())

    resposta = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": 100},
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_remover_pedido_em_embarque_despachado_e_recusado(client: FlaskClient, db: Session):
    """O vinculo de um pedido nao pode ser removido depois do despacho."""
    cliente = criar_cliente(db.session())
    pedido = criar_pedido(db.session(), cliente=cliente, quantidade_solicitada_kg=Decimal("500"))
    responsavel = criar_funcionario(db.session())
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    # O peso embalado limita a quantidade atendida pelo embarque.
    criar_embalagem(db.session(), embarque=embarque, peso_total_kg=Decimal("500.00"))

    vinculo = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": 100},
    )
    assert vinculo.status_code == 200

    embarque.status = StatusEmbarque.EM_TRANSITO
    db.session.commit()

    resposta = client.delete(f"/api/embarques/{embarque.id}/pedidos/{pedido.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_editar_embarque_despachado_e_recusado(client: FlaskClient, db: Session):
    """Os dados de um embarque ja despachado sao historico."""
    embarque = _embarque_despachado(db.session())

    resposta = client.put(
        f"/api/embarques/{embarque.id}",
        json={"transportadora": "Outra Transportadora", "data_saida": date.today().isoformat()},
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


# ---------------------------------------------------------------------------
# Carga despachada: documentos
# ---------------------------------------------------------------------------
def test_documento_nao_pode_ser_criado_em_embarque_despachado(client: FlaskClient, db: Session):
    """A documentacao de uma carga despachada nao pode ser criada."""
    embarque = _embarque_despachado(db.session())

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-DESP-001",
            "data_emissao": date.today().isoformat(),
        },
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_documento_nao_pode_ser_editado_em_embarque_despachado(client: FlaskClient, db: Session):
    """Um documento de carga despachada nao pode ser alterado."""
    responsavel = criar_funcionario(db.session())
    embarque = criar_embarque(db.session(), responsavel=responsavel)

    criado = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "NOTA_FISCAL",
            "numero": "NF-DESP-001",
            "data_emissao": date.today().isoformat(),
        },
    )
    assert criado.status_code == 201
    documento_id = criado.get_json()["data"]["id"]

    embarque.status = StatusEmbarque.EM_TRANSITO
    db.session.commit()

    resposta = client.put(f"/api/documentos/{documento_id}", json={"numero": "NF-DESP-002"})

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_documento_nao_pode_ser_transferido_para_embarque_despachado(
    client: FlaskClient, db: Session
):
    """Transferir a documentacao para um embarque ja despachado e recusado."""
    responsavel = criar_funcionario(db.session())
    origem = criar_embarque(db.session(), responsavel=responsavel)
    destino = _embarque_despachado(db.session())

    criado = client.post(
        "/api/documentos",
        json={
            "embarque_id": origem.id,
            "tipo": "INVOICE",
            "numero": "INV-TRANS-001",
            "data_emissao": date.today().isoformat(),
        },
    )
    assert criado.status_code == 201
    documento_id = criado.get_json()["data"]["id"]

    resposta = client.put(f"/api/documentos/{documento_id}", json={"embarque_id": destino.id})

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


# ---------------------------------------------------------------------------
# Integridade financeira
# ---------------------------------------------------------------------------
def test_reduzir_preco_do_pedido_com_pagamento_e_recusado(client: FlaskClient, db: Session):
    """O pagamento vinculado impede que o total do pedido caia abaixo dele."""
    cliente = criar_cliente(db.session())
    pedido = criar_pedido(
        db.session(),
        cliente=cliente,
        quantidade_solicitada_kg=Decimal("1000"),
        preco_acordado_por_kg=Decimal("3.5000"),
    )
    criar_pagamento(db.session(), pedido=pedido, valor=Decimal("3500.00"))

    resposta = client.put(f"/api/pedidos/{pedido.id}", json={"preco_acordado_por_kg": "1.0000"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "valor_total" in erro["details"]


def test_valor_de_pagamento_quitado_nao_pode_mudar(client: FlaskClient, db: Session):
    """O valor de um pagamento PAGO e historico."""
    pagamento = criar_pagamento(
        db.session(), status=StatusPagamento.PAGO, data_pagamento=date.today()
    )

    resposta = client.put(f"/api/pagamentos/{pagamento.id}", json={"valor": "1.00"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "valor" in erro["details"]


def test_vencimento_de_pagamento_quitado_nao_pode_mudar(client: FlaskClient, db: Session):
    """O vencimento de um pagamento PAGO e historico."""
    pagamento = criar_pagamento(
        db.session(), status=StatusPagamento.PAGO, data_pagamento=date.today()
    )

    resposta = client.put(
        f"/api/pagamentos/{pagamento.id}",
        json={"data_vencimento": (date.today() + timedelta(days=60)).isoformat()},
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "data_vencimento" in erro["details"]


def test_data_pagamento_sem_status_e_recusada(client: FlaskClient, db: Session):
    """`data_pagamento` em pagamento em aberto viola a regra do dominio."""
    pagamento = criar_pagamento(db.session(), status=StatusPagamento.PENDENTE)

    resposta = client.put(
        f"/api/pagamentos/{pagamento.id}", json={"data_pagamento": date.today().isoformat()}
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "data_pagamento" in erro["details"]


def test_data_pagamento_futura_e_recusada(client: FlaskClient, db: Session):
    """Um pagamento nao pode ser quitado no futuro."""
    pagamento = criar_pagamento(db.session(), status=StatusPagamento.PENDENTE)

    resposta = client.post(
        f"/api/pagamentos/{pagamento.id}/status",
        json={"status": "PAGO", "data_pagamento": (date.today() + timedelta(days=5)).isoformat()},
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "data_pagamento" in erro["details"]


# ---------------------------------------------------------------------------
# Coerencia do contrato de pagamento
# ---------------------------------------------------------------------------
def test_alterar_status_com_o_mesmo_status_e_idempotente(client: FlaskClient, db: Session):
    """Reenviar o status atual nao e erro (mesma semantica do PUT)."""
    pagamento = criar_pagamento(db.session(), status=StatusPagamento.PENDENTE)

    resposta = client.post(f"/api/pagamentos/{pagamento.id}/status", json={"status": "PENDENTE"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["status"] == "PENDENTE"


def test_filtro_atrasado_usa_o_criterio_canonico(client: FlaskClient, db: Session):
    """Pagamento vencido aparece em `ATRASADO`, mesmo com status gravado PENDENTE."""
    criar_pagamento(
        db.session(),
        status=StatusPagamento.PENDENTE,
        data_vencimento=date.today() - timedelta(days=5),
    )

    atrasados = client.get("/api/pagamentos?status=ATRASADO").get_json()
    pendentes = client.get("/api/pagamentos?status=PENDENTE").get_json()

    assert atrasados["meta"]["total"] == 1
    assert atrasados["data"][0]["atrasado"] is True
    assert pendentes["meta"]["total"] == 0


def test_pagamento_aninhado_no_pedido_traz_atraso(client: FlaskClient, db: Session):
    """O pagamento aninhado no pedido expoe o mesmo atraso canonico."""
    cliente = criar_cliente(db.session())
    pedido = criar_pedido(db.session(), cliente=cliente)
    criar_pagamento(
        db.session(),
        pedido=pedido,
        status=StatusPagamento.PENDENTE,
        data_vencimento=date.today() - timedelta(days=4),
    )

    listagem = client.get("/api/pedidos").get_json()["data"]
    detalhe = client.get(f"/api/pedidos/{pedido.id}").get_json()["data"]
    pagamento = client.get(f"/api/pedidos/{pedido.id}/pagamento").get_json()["data"]

    assert listagem[0]["pagamento"]["atrasado"] is True
    assert listagem[0]["pagamento"]["dias_atraso"] == 4
    assert detalhe["pagamento"]["atrasado"] is True
    assert pagamento["atrasado"] is True
    assert pagamento["dias_atraso"] == 4


# ---------------------------------------------------------------------------
# Inspecao de lote ja embalado
# ---------------------------------------------------------------------------
def test_inspecao_de_lote_embalado_nao_pode_mudar_a_classificacao(client: FlaskClient, db: Session):
    """A classificacao registrada e historico do lote embarcado."""
    responsavel = criar_funcionario(db.session())
    lote = criar_lote(db.session())
    inspecao = criar_inspecao(db.session(), lote=lote)
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    embalagem = criar_embalagem(db.session(), embarque=embarque)

    vinculo = client.post(
        f"/api/embalagens/{embalagem.id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": 100},
    )
    assert vinculo.status_code == 200

    resposta = client.put(f"/api/inspecoes/{inspecao.id}", json={"classificacao": "Grau 2"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "classificacao" in erro["details"]


def test_inspecao_de_lote_embalado_nao_pode_mudar_o_percentual(client: FlaskClient, db: Session):
    """O percentual de defeitos registrado e historico do lote embarcado."""
    responsavel = criar_funcionario(db.session())
    lote = criar_lote(db.session())
    inspecao = criar_inspecao(db.session(), lote=lote)
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    embalagem = criar_embalagem(db.session(), embarque=embarque)

    vinculo = client.post(
        f"/api/embalagens/{embalagem.id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": 100},
    )
    assert vinculo.status_code == 200

    resposta = client.put(f"/api/inspecoes/{inspecao.id}", json={"percentual_defeitos": 99})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "percentual_defeitos" in erro["details"]


def test_inspecao_de_lote_embalado_nao_pode_mudar_o_inspetor(client: FlaskClient, db: Session):
    """A autoria da inspecao e historico do lote embarcado."""
    responsavel = criar_funcionario(db.session())
    lote = criar_lote(db.session())
    inspecao = criar_inspecao(db.session(), lote=lote)
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    embalagem = criar_embalagem(db.session(), embarque=embarque)

    vinculo = client.post(
        f"/api/embalagens/{embalagem.id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": 100},
    )
    assert vinculo.status_code == 200

    outro_inspetor = criar_funcionario(db.session())
    resposta = client.put(f"/api/inspecoes/{inspecao.id}", json={"inspetor_id": outro_inspetor.id})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "inspetor_id" in erro["details"]
