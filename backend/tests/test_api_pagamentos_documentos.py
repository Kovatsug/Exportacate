"""Testes de API de Pagamento e Documento de Exportacao."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.exceptions import ValidationError
from app.models.enums import StatusPagamento
from app.services.pagamento_service import PagamentoService
from tests.factories import criar_embarque, criar_pedido

ID_INEXISTENTE = "00000000-0000-0000-0000-000000000000"


def _pedido_de_1000_kg(session):
    """Pedido de 1000 kg a 3.5000 USD/kg (valor total 3500.00)."""
    return criar_pedido(
        session,
        quantidade_solicitada_kg=Decimal("1000.00"),
        preco_acordado_por_kg=Decimal("3.5000"),
    )


# ----------------------------------------------------------------------
# Pagamento
# ----------------------------------------------------------------------
def test_criar_pagamento_retorna_201(client, db):
    """Pagamento pendente e criado com sucesso."""
    pedido = _pedido_de_1000_kg(db.session)

    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
            "forma_pagamento": "Transferencia",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["pedido_id"] == pedido.id
    assert dados["valor"] == 3500.0
    assert dados["status"] == "PENDENTE"
    assert dados["valor_total_pedido"] == 3500.0


def test_criar_pagamento_com_valor_igual_ao_total_e_aceito(client, db):
    """Valor igual ao total do pedido e o caso limite valido."""
    pedido = _pedido_de_1000_kg(db.session)

    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 201


def test_criar_pagamento_com_valor_acima_do_total_retorna_422(client, db):
    """Valor acima do total do pedido viola regra de negocio."""
    pedido = _pedido_de_1000_kg(db.session)

    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.01",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "valor" in erro["details"]


def test_criar_pagamento_com_valor_negativo_retorna_400(client, db):
    """Valor negativo esta fora do intervalo aceito."""
    pedido = _pedido_de_1000_kg(db.session)

    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "-10.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_pagamento_sem_data_vencimento_retorna_400(client, db):
    """Campo obrigatorio ausente e erro de validacao."""
    pedido = _pedido_de_1000_kg(db.session)

    resposta = client.post("/api/pagamentos", json={"pedido_id": pedido.id, "valor": "100.00"})

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "data_vencimento" in erro["details"]


def test_criar_pagamento_segundo_para_o_mesmo_pedido_retorna_409(client, db):
    """Um pedido aceita no maximo um pagamento."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "200.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_criar_pagamento_com_data_pagamento_em_status_nao_pago_retorna_400(client, db):
    """Somente pagamento PAGO aceita `data_pagamento`."""
    pedido = _pedido_de_1000_kg(db.session)

    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
            "status": "PENDENTE",
            "data_pagamento": date.today().isoformat(),
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "data_pagamento" in erro["details"]


def test_criar_pagamento_pago_sem_data_pagamento_retorna_400(client, db):
    """Pagamento PAGO exige `data_pagamento`."""
    pedido = _pedido_de_1000_kg(db.session)

    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
            "status": "PAGO",
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "data_pagamento" in erro["details"]


def test_criar_pagamento_com_pedido_inexistente_retorna_404(client):
    """Pagamento de pedido inexistente responde 404."""
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": ID_INEXISTENTE,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_criar_pagamento_com_campo_desconhecido_retorna_400(client, db):
    """Campo desconhecido e rejeitado pelo `reject_unknown`."""
    pedido = _pedido_de_1000_kg(db.session)

    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
            "extra": 1,
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_obter_pagamento_inexistente_retorna_404(client):
    """Pagamento inexistente responde 404."""
    resposta = client.get(f"/api/pagamentos/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_pagamento_retorna_dias_atraso_e_valor_total(client, db):
    """O detalhe calcula `dias_atraso` e `valor_total_pedido`."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() - timedelta(days=5)).isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    dados = client.get(f"/api/pagamentos/{pagamento_id}").get_json()["data"]

    assert dados["dias_atraso"] == 5
    assert dados["valor_total_pedido"] == 3500.0


def test_obter_pagamento_pago_nao_conta_dias_atraso(client, db):
    """Pagamento quitado nao possui dias de atraso (caso limite)."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() - timedelta(days=5)).isoformat(),
            "status": "PAGO",
            "data_pagamento": date.today().isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    dados = client.get(f"/api/pagamentos/{pagamento_id}").get_json()["data"]

    assert dados["dias_atraso"] == 0
    assert dados["status"] == "PAGO"


def test_listar_pagamentos_com_filtro_status_e_pedido(client, db):
    """Os filtros de listagem de pagamentos funcionam."""
    session = db.session
    pedido_pago = _pedido_de_1000_kg(session)
    pedido_pendente = _pedido_de_1000_kg(session)
    client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido_pago.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
            "status": "PAGO",
            "data_pagamento": date.today().isoformat(),
        },
    )
    client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido_pendente.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    corpo = client.get("/api/pagamentos?status=PAGO&pedido_id=" + pedido_pago.id).get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["pedido_id"] == pedido_pago.id
    assert corpo["meta"]["total"] == 1


def test_listar_pagamentos_com_status_invalido_retorna_400(client):
    """Status invalido no filtro deve ser erro de validacao."""
    resposta = client.get("/api/pagamentos?status=QUALQUER")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_atualizar_pagamento_retorna_200(client, db):
    """A atualizacao aplica somente os campos enviados."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.put(
        f"/api/pagamentos/{pagamento_id}",
        json={"valor": "250.00", "forma_pagamento": "Carta de Credito"},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["valor"] == 250.0
    assert dados["forma_pagamento"] == "Carta de Credito"


def test_atualizar_pagamento_com_valor_acima_do_total_retorna_422(client, db):
    """A atualizacao tambem respeita o limite do valor total do pedido."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.put(f"/api/pagamentos/{pagamento_id}", json={"valor": "3500.01"})

    assert resposta.status_code == 422
    assert resposta.get_json()["error"]["code"] == "BUSINESS_RULE_ERROR"


def test_alterar_status_de_pendente_para_pago(client, db):
    """Transicao PENDENTE -> PAGO com `data_pagamento`."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.post(
        f"/api/pagamentos/{pagamento_id}/status",
        json={"status": "PAGO", "data_pagamento": date.today().isoformat()},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["status"] == "PAGO"
    assert dados["data_pagamento"] == date.today().isoformat()


def test_alterar_status_de_pendente_para_atrasado(client, db):
    """Transicao PENDENTE -> ATRASADO."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.post(f"/api/pagamentos/{pagamento_id}/status", json={"status": "ATRASADO"})

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["status"] == "ATRASADO"
    assert dados["data_pagamento"] is None


def test_alterar_status_de_pago_para_pendente_retorna_422(client, db):
    """Transicao invalida PAGO -> PENDENTE viola regra de negocio."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
            "status": "PAGO",
            "data_pagamento": date.today().isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.post(f"/api/pagamentos/{pagamento_id}/status", json={"status": "PENDENTE"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "status" in erro["details"]


def test_alterar_status_com_data_pagamento_em_status_nao_pago_retorna_400(client, db):
    """Data de pagamento so e aceita na transicao para PAGO."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.post(
        f"/api/pagamentos/{pagamento_id}/status",
        json={"status": "ATRASADO", "data_pagamento": date.today().isoformat()},
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_alterar_status_com_status_invalido_retorna_400(client, db):
    """Status fora da enumeracao e erro de validacao."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.post(f"/api/pagamentos/{pagamento_id}/status", json={"status": "CANCELADO"})

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_excluir_pagamento_retorna_204(client, db):
    """Pagamento pendente pode ser excluido."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "100.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.delete(f"/api/pagamentos/{pagamento_id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/pagamentos/{pagamento_id}").status_code == 404


def test_excluir_pagamento_ja_quitado_retorna_409(client, db):
    """Pagamento com status PAGO nao pode ser excluido."""
    session = db.session
    pedido = _pedido_de_1000_kg(session)
    resposta = client.post(
        "/api/pagamentos",
        json={
            "pedido_id": pedido.id,
            "valor": "3500.00",
            "data_vencimento": (date.today() + timedelta(days=30)).isoformat(),
            "status": "PAGO",
            "data_pagamento": date.today().isoformat(),
        },
    )
    pagamento_id = resposta.get_json()["data"]["id"]

    resposta = client.delete(f"/api/pagamentos/{pagamento_id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_servico_pagamento_dispara_regra_de_data_pagamento(contexto_admin, db):
    """No dominio, PAGO sem `data_pagamento` levanta `ValidationError`."""
    pedido = _pedido_de_1000_kg(db.session)

    with pytest.raises(ValidationError, match="data de pagamento"):
        PagamentoService.criar(
            {
                "pedido_id": pedido.id,
                "valor": Decimal("100.00"),
                "data_vencimento": date.today() + timedelta(days=30),
                "status": StatusPagamento.PAGO,
            }
        )


# ----------------------------------------------------------------------
# Documento de exportacao
# ----------------------------------------------------------------------
def test_criar_documento_retorna_201(client, db):
    """Documento valido e criado."""
    embarque = criar_embarque(db.session)

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "CERTIFICADO_FITOSSANITARIO",
            "numero": "CF-2026-001",
            "data_emissao": "2026-08-20",
            "data_validade": "2027-08-20",
            "arquivo_url": "https://exemplo.com/cf-2026-001.pdf",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["embarque_id"] == embarque.id
    assert dados["tipo"] == "CERTIFICADO_FITOSSANITARIO"
    assert dados["numero"] == "CF-2026-001"
    assert dados["data_emissao"] == "2026-08-20"
    assert dados["data_validade"] == "2027-08-20"


def test_criar_documento_com_numero_duplicado_no_mesmo_tipo_retorna_409(client, db):
    """Numero e unico por tipo de documento."""
    session = db.session
    embarque = criar_embarque(session)
    client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-001",
            "data_emissao": "2026-08-20",
        },
    )

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-001",
            "data_emissao": "2026-08-21",
        },
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_criar_documento_com_mesmo_numero_e_tipo_diferente_retorna_201(client, db):
    """O mesmo numero em outro tipo de documento e aceito (caso limite)."""
    session = db.session
    embarque = criar_embarque(session)
    client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "DOC-001",
            "data_emissao": "2026-08-20",
        },
    )

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "NOTA_FISCAL",
            "numero": "DOC-001",
            "data_emissao": "2026-08-20",
        },
    )

    assert resposta.status_code == 201


def test_criar_documento_com_validade_antes_da_emissao_retorna_400(client, db):
    """Validade anterior a emissao e erro de validacao."""
    embarque = criar_embarque(db.session)

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-002",
            "data_emissao": "2026-08-20",
            "data_validade": "2026-08-19",
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "data_validade" in erro["details"]


def test_criar_documento_com_validade_igual_a_emissao_e_aceito(client, db):
    """Validade igual a emissao e o caso limite valido."""
    embarque = criar_embarque(db.session)

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-003",
            "data_emissao": "2026-08-20",
            "data_validade": "2026-08-20",
        },
    )

    assert resposta.status_code == 201


def test_criar_documento_sem_numero_retorna_400(client, db):
    """Campo obrigatorio ausente e erro de validacao."""
    embarque = criar_embarque(db.session)

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "data_emissao": "2026-08-20",
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "numero" in erro["details"]


def test_criar_documento_com_tipo_invalido_retorna_400(client, db):
    """Tipo fora da enumeracao e erro de validacao."""
    embarque = criar_embarque(db.session)

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "CONTRATO",
            "numero": "DOC-002",
            "data_emissao": "2026-08-20",
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_documento_com_embarque_inexistente_retorna_404(client):
    """Documento de embarque inexistente responde 404."""
    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": ID_INEXISTENTE,
            "tipo": "INVOICE",
            "numero": "INV-004",
            "data_emissao": "2026-08-20",
        },
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_documento_inexistente_retorna_404(client):
    """Documento inexistente responde 404."""
    resposta = client.get(f"/api/documentos/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_atualizar_documento_retorna_200(client, db):
    """A atualizacao aplica somente os campos enviados."""
    session = db.session
    embarque = criar_embarque(session)
    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-005",
            "data_emissao": "2026-08-20",
        },
    )
    documento_id = resposta.get_json()["data"]["id"]

    resposta = client.put(f"/api/documentos/{documento_id}", json={"numero": "INV-005-REV"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["numero"] == "INV-005-REV"


def test_atualizar_documento_com_validade_antes_da_emissao_retorna_400(client, db):
    """A atualizacao tambem valida a data de validade."""
    session = db.session
    embarque = criar_embarque(session)
    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-006",
            "data_emissao": "2026-08-20",
        },
    )
    documento_id = resposta.get_json()["data"]["id"]

    resposta = client.put(
        f"/api/documentos/{documento_id}",
        json={"data_validade": "2026-08-19"},
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_excluir_documento_retorna_204(client, db):
    """Documento e excluido."""
    session = db.session
    embarque = criar_embarque(session)
    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-007",
            "data_emissao": "2026-08-20",
        },
    )
    documento_id = resposta.get_json()["data"]["id"]

    resposta = client.delete(f"/api/documentos/{documento_id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/documentos/{documento_id}").status_code == 404


def test_listar_documentos_com_filtro_embarque_id_e_tipo(client, db):
    """Os filtros de listagem de documentos funcionam em conjunto."""
    session = db.session
    embarque = criar_embarque(session)
    outro_embarque = criar_embarque(session)
    client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-008",
            "data_emissao": "2026-08-20",
        },
    )
    client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "NOTA_FISCAL",
            "numero": "NF-008",
            "data_emissao": "2026-08-20",
        },
    )
    client.post(
        "/api/documentos",
        json={
            "embarque_id": outro_embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-009",
            "data_emissao": "2026-08-20",
        },
    )

    corpo = client.get(f"/api/documentos?embarque_id={embarque.id}&tipo=INVOICE").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["numero"] == "INV-008"
    assert corpo["meta"]["total"] == 1


def test_listar_documentos_com_tipo_invalido_retorna_400(client):
    """Tipo invalido no filtro deve ser erro de validacao."""
    resposta = client.get("/api/documentos?tipo=QUALQUER")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_obter_embarque_do_documento(client, db):
    """O documento expoe o embarque associado."""
    session = db.session
    embarque = criar_embarque(session)
    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-010",
            "data_emissao": "2026-08-20",
        },
    )
    documento_id = resposta.get_json()["data"]["id"]

    dados = client.get(f"/api/documentos/{documento_id}/embarque").get_json()["data"]

    assert dados["id"] == embarque.id
