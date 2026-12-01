"""Testes de API de Embarque."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.exceptions import BusinessRuleError
from app.models.enums import CargoFuncionario, StatusEmbarque
from app.services.embarque_service import EmbarqueService
from tests.factories import (
    criar_embalagem,
    criar_embarque,
    criar_funcionario,
    criar_pedido,
)

ID_INEXISTENTE = "00000000-0000-0000-0000-000000000000"


def _responsavel(session):
    """Funcionario com cargo de responsavel por embarque."""
    return criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)


def _embarque_com_peso(session, peso="500.00"):
    """Embarque em preparacao com uma embalagem do peso informado."""
    responsavel = _responsavel(session)
    embarque = criar_embarque(session, responsavel=responsavel)
    criar_embalagem(session, embarque=embarque, peso_total_kg=Decimal(peso))
    return embarque


def _payload_embarque(responsavel_id, **overrides):
    """Payload valido de criacao de embarque."""
    payload = {
        "data_saida": date.today().isoformat(),
        "data_prevista_chegada": (date.today() + timedelta(days=15)).isoformat(),
        "transportadora": "Transportadora Teste",
        "responsavel_id": responsavel_id,
    }
    payload.update(overrides)
    return payload


# ----------------------------------------------------------------------
# Embarque
# ----------------------------------------------------------------------
def test_criar_embarque_retorna_201(client, db):
    """Embarque valido e criado."""
    responsavel = _responsavel(db.session)

    resposta = client.post("/api/embarques", json=_payload_embarque(responsavel.id))

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["responsavel_id"] == responsavel.id
    assert dados["transportadora"] == "Transportadora Teste"
    assert dados["status"] == "PREPARACAO"
    assert dados["peso_total_kg"] == 0.0
    assert dados["embalagens_count"] == 0
    assert dados["documentos_count"] == 0
    assert dados["pedidos"] == []


def test_criar_embarque_com_responsavel_sem_cargo_retorna_422(client, db):
    """O responsavel precisa ter cargo RESPONSAVEL_EMBARQUE."""
    inspetor = criar_funcionario(db.session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.post("/api/embarques", json=_payload_embarque(inspetor.id))

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "responsavel_id" in erro["details"]


def test_criar_embarque_com_responsavel_inexistente_retorna_404(client):
    """Embarque com responsavel inexistente responde 404."""
    resposta = client.post("/api/embarques", json=_payload_embarque(ID_INEXISTENTE))

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_criar_embarque_com_chegada_antes_da_saida_retorna_400(client, db):
    """A data prevista de chegada nao pode anteceder a data de saida."""
    responsavel = _responsavel(db.session)

    resposta = client.post(
        "/api/embarques",
        json=_payload_embarque(
            responsavel.id,
            data_saida=(date.today() + timedelta(days=10)).isoformat(),
            data_prevista_chegada=(date.today() + timedelta(days=5)).isoformat(),
        ),
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "data_prevista_chegada" in erro["details"]


def test_criar_embarque_com_chegada_no_mesmo_dia_da_saida_e_aceito(client, db):
    """Chegada no mesmo dia da saida e o caso limite valido."""
    responsavel = _responsavel(db.session)

    resposta = client.post(
        "/api/embarques",
        json=_payload_embarque(
            responsavel.id,
            data_saida=date.today().isoformat(),
            data_prevista_chegada=date.today().isoformat(),
        ),
    )

    assert resposta.status_code == 201


def test_criar_embarque_sem_transportadora_retorna_400(client, db):
    """Campo obrigatorio ausente e erro de validacao."""
    responsavel = _responsavel(db.session)

    resposta = client.post(
        "/api/embarques",
        json={
            "data_saida": date.today().isoformat(),
            "responsavel_id": responsavel.id,
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "transportadora" in erro["details"]


def test_criar_embarque_com_campo_desconhecido_retorna_400(client, db):
    """Campo desconhecido e rejeitado pelo `reject_unknown`."""
    responsavel = _responsavel(db.session)

    resposta = client.post(
        "/api/embarques",
        json=_payload_embarque(responsavel.id, extra=1),
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_listar_embarques_retorna_meta_de_paginacao(client, db):
    """A listagem de embarques devolve `meta` de paginacao."""
    session = db.session
    responsavel = _responsavel(session)
    for _ in range(3):
        criar_embarque(session, responsavel=responsavel)

    corpo = client.get("/api/embarques?page=1&per_page=2").get_json()

    assert len(corpo["data"]) == 2
    assert corpo["meta"] == {"page": 1, "per_page": 2, "total": 3, "total_pages": 2}


def test_listar_embarques_com_filtro_status_e_responsavel(client, db):
    """Os filtros de listagem de embarques funcionam em conjunto."""
    session = db.session
    responsavel = _responsavel(session)
    outro = _responsavel(session)
    criar_embarque(session, responsavel=responsavel, status=StatusEmbarque.PREPARACAO)
    criar_embarque(session, responsavel=responsavel, status=StatusEmbarque.EM_TRANSITO)
    criar_embarque(session, responsavel=outro, status=StatusEmbarque.EM_TRANSITO)

    corpo = client.get(
        f"/api/embarques?status=EM_TRANSITO&responsavel_id={responsavel.id}"
    ).get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["responsavel_id"] == responsavel.id


def test_obter_embarque_inexistente_retorna_404(client):
    """Embarque inexistente responde 404."""
    resposta = client.get(f"/api/embarques/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_embarque_retorna_peso_e_contagens(client, db):
    """O detalhe traz peso total, contagens e pedidos vinculados."""
    session = db.session
    responsavel = _responsavel(session)
    embarque = criar_embarque(session, responsavel=responsavel)
    criar_embalagem(session, embarque=embarque, peso_total_kg=Decimal("800.00"))

    dados = client.get(f"/api/embarques/{embarque.id}").get_json()["data"]

    assert dados["peso_total_kg"] == 800.0
    assert dados["embalagens_count"] == 1
    assert dados["documentos_count"] == 0
    assert dados["pedidos"] == []
    assert dados["responsavel_nome"] == responsavel.nome


def test_atualizar_embarque_retorna_200(client, db):
    """A atualizacao aplica somente os campos enviados."""
    session = db.session
    responsavel = _responsavel(session)
    embarque = criar_embarque(session, responsavel=responsavel)

    resposta = client.put(
        f"/api/embarques/{embarque.id}",
        json={"transportadora": "Nova Transportadora"},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["transportadora"] == "Nova Transportadora"
    assert dados["responsavel_id"] == responsavel.id


def test_atualizar_embarque_inexistente_retorna_404(client):
    """Atualizar embarque inexistente responde 404."""
    resposta = client.put(f"/api/embarques/{ID_INEXISTENTE}", json={"transportadora": "X"})

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


# ----------------------------------------------------------------------
# Transicoes de status
# ----------------------------------------------------------------------
def test_transicao_de_preparacao_para_em_transito(client, db):
    """PREPARACAO -> EM_TRANSITO e uma transicao valida."""
    embarque = criar_embarque(db.session, responsavel=_responsavel(db.session))

    resposta = client.post(f"/api/embarques/{embarque.id}/status", json={"status": "EM_TRANSITO"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["status"] == "EM_TRANSITO"


def test_transicao_de_em_transito_para_entregue(client, db):
    """EM_TRANSITO -> ENTREGUE e uma transicao valida."""
    session = db.session
    embarque = criar_embarque(session, responsavel=_responsavel(session))
    client.post(f"/api/embarques/{embarque.id}/status", json={"status": "EM_TRANSITO"})

    resposta = client.post(f"/api/embarques/{embarque.id}/status", json={"status": "ENTREGUE"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["status"] == "ENTREGUE"


def test_transicao_de_preparacao_para_entregue_retorna_422(client, db):
    """PREPARACAO -> ENTREGUE viola regra de negocio."""
    embarque = criar_embarque(db.session, responsavel=_responsavel(db.session))

    resposta = client.post(f"/api/embarques/{embarque.id}/status", json={"status": "ENTREGUE"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "status" in erro["details"]


def test_transicao_voltar_para_preparacao_retorna_422(client, db):
    """Nao se pode voltar para PREPARACAO."""
    session = db.session
    embarque = criar_embarque(session, responsavel=_responsavel(session))
    client.post(f"/api/embarques/{embarque.id}/status", json={"status": "EM_TRANSITO"})

    resposta = client.post(f"/api/embarques/{embarque.id}/status", json={"status": "PREPARACAO"})

    assert resposta.status_code == 422
    assert resposta.get_json()["error"]["code"] == "BUSINESS_RULE_ERROR"


def test_transicao_para_cancelado_e_aceita(client, db):
    """PREPARACAO -> CANCELADO e uma transicao valida."""
    embarque = criar_embarque(db.session, responsavel=_responsavel(db.session))

    resposta = client.post(f"/api/embarques/{embarque.id}/status", json={"status": "CANCELADO"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["status"] == "CANCELADO"


def test_alterar_status_com_status_invalido_retorna_400(client, db):
    """Status fora da enumeracao e erro de validacao."""
    embarque = criar_embarque(db.session, responsavel=_responsavel(db.session))

    resposta = client.post(f"/api/embarques/{embarque.id}/status", json={"status": "AGUARDANDO"})

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


# ----------------------------------------------------------------------
# Vinculo de pedidos
# ----------------------------------------------------------------------
def test_vincular_pedido_retorna_200(client, db):
    """O pedido e vinculado ao embarque com a quantidade atendida."""
    session = db.session
    pedido = criar_pedido(session, quantidade_solicitada_kg=Decimal("1000.00"))
    embarque = _embarque_com_peso(session, peso="500.00")

    resposta = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "500.00"},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["pedidos"] == [{"pedido_id": pedido.id, "quantidade_atendida_kg": 500.0}]


def test_vincular_pedido_ultrapassando_a_quantidade_solicitada_retorna_422(client, db):
    """A quantidade atendida nao pode ultrapassar a quantidade solicitada."""
    session = db.session
    pedido = criar_pedido(session, quantidade_solicitada_kg=Decimal("1000.00"))
    embarque = _embarque_com_peso(session, peso="2000.00")

    resposta = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "1000.01"},
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "quantidade_atendida_kg" in erro["details"]


def test_vincular_pedido_ultrapassando_o_peso_embalado_retorna_422(client, db):
    """A quantidade atendida nao pode ultrapassar o peso total embalado."""
    session = db.session
    pedido = criar_pedido(session, quantidade_solicitada_kg=Decimal("1000.00"))
    embarque = _embarque_com_peso(session, peso="100.00")

    resposta = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "200.00"},
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "quantidade_atendida_kg" in erro["details"]


def test_vincular_pedido_inexistente_retorna_404(client, db):
    """Vincular pedido inexistente responde 404."""
    embarque = _embarque_com_peso(db.session)

    resposta = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": ID_INEXISTENTE, "quantidade_atendida_kg": "100.00"},
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_remover_pedido_do_embarque_retorna_200(client, db):
    """O vinculo de pedido pode ser removido."""
    session = db.session
    pedido = criar_pedido(session)
    embarque = _embarque_com_peso(session, peso="500.00")
    client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "100.00"},
    )

    resposta = client.delete(f"/api/embarques/{embarque.id}/pedidos/{pedido.id}")

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["pedidos"] == []


def test_remover_pedido_nao_vinculado_retorna_404(client, db):
    """Remover um pedido que nao esta vinculado responde 404."""
    session = db.session
    pedido = criar_pedido(session)
    embarque = _embarque_com_peso(session)

    resposta = client.delete(f"/api/embarques/{embarque.id}/pedidos/{pedido.id}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


# ----------------------------------------------------------------------
# Exclusao e listagens auxiliares
# ----------------------------------------------------------------------
def test_excluir_embarque_retorna_204(client, db):
    """Embarque sem vinculos e excluido."""
    embarque = criar_embarque(db.session, responsavel=_responsavel(db.session))

    resposta = client.delete(f"/api/embarques/{embarque.id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/embarques/{embarque.id}").status_code == 404


def test_excluir_embarque_com_pedidos_retorna_409(client, db):
    """Embarque com pedidos vinculados nao pode ser excluido."""
    session = db.session
    pedido = criar_pedido(session)
    embarque = _embarque_com_peso(session, peso="500.00")
    client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "100.00"},
    )

    resposta = client.delete(f"/api/embarques/{embarque.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_excluir_embarque_com_embalagens_retorna_409(client, db):
    """Embarque com embalagens vinculadas nao pode ser excluido."""
    session = db.session
    responsavel = _responsavel(session)
    embarque = criar_embarque(session, responsavel=responsavel)
    criar_embalagem(session, embarque=embarque, peso_total_kg=Decimal("100.00"))

    resposta = client.delete(f"/api/embarques/{embarque.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_excluir_embarque_que_ja_saiu_retorna_409(client, db):
    """Embarque fora de PREPARACAO nao pode ser excluido."""
    session = db.session
    embarque = criar_embarque(session, responsavel=_responsavel(session))
    embarque.status = StatusEmbarque.EM_TRANSITO
    session.commit()

    resposta = client.delete(f"/api/embarques/{embarque.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_listar_embalagens_do_embarque(client, db):
    """O embarque lista as proprias embalagens."""
    session = db.session
    responsavel = _responsavel(session)
    embarque = criar_embarque(session, responsavel=responsavel)
    criar_embalagem(session, embarque=embarque, peso_total_kg=Decimal("100.00"))
    criar_embalagem(session, embarque=embarque, peso_total_kg=Decimal("200.00"))

    corpo = client.get(f"/api/embarques/{embarque.id}/embalagens").get_json()

    assert len(corpo["data"]) == 2
    assert corpo["meta"]["total"] == 2


def test_listar_documentos_do_embarque(client, db):
    """O embarque lista os proprios documentos."""
    session = db.session
    embarque = criar_embarque(session, responsavel=_responsavel(session))
    client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-EMB-001",
            "data_emissao": "2026-08-20",
        },
    )

    corpo = client.get(f"/api/embarques/{embarque.id}/documentos").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["numero"] == "INV-EMB-001"


def test_listar_embalagens_de_embarque_inexistente_retorna_404(client):
    """Listar embalagens de embarque inexistente responde 404."""
    resposta = client.get(f"/api/embarques/{ID_INEXISTENTE}/embalagens")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_servico_embarque_dispara_regra_de_cargo_do_responsavel(contexto_admin, db):
    """No dominio, responsavel sem cargo levanta `BusinessRuleError`."""
    inspetor = criar_funcionario(db.session, cargo=CargoFuncionario.INSPECTOR)

    with pytest.raises(BusinessRuleError, match="RESPONSAVEL_EMBARQUE"):
        EmbarqueService.criar(
            {
                "data_saida": date.today(),
                "transportadora": "Transportadora Teste",
                "responsavel_id": inspetor.id,
            }
        )
