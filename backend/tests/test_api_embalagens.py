"""Testes de API de Embalagem."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.exceptions import BusinessRuleError
from app.models.enums import CargoFuncionario, ResultadoInspecao, StatusEmbarque, TipoEmbalagem
from app.services.embalagem_service import EmbalagemService
from tests.factories import (
    criar_embarque,
    criar_funcionario,
    criar_inspecao,
    criar_lote,
    criar_pomar,
)

ID_INEXISTENTE = "00000000-0000-0000-0000-000000000000"


def _embarque(session):
    """Embarque em preparacao com responsavel valido."""
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)
    return criar_embarque(session, responsavel=responsavel)


def _lote_aprovado(session, quantidade="1000.00", pomar=None):
    """Lote com inspecao aprovada."""
    lote = criar_lote(session, pomar=pomar, quantidade_kg=Decimal(quantidade))
    criar_inspecao(session, lote=lote, resultado=ResultadoInspecao.APROVADO)
    return lote


def test_criar_embalagem_com_lote_aprovado_recalcula_peso(client, db):
    """O peso total e sempre a soma das quantidades dos lotes."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "400.00"}],
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["peso_total_kg"] == 400.0
    assert dados["tipo"] == "CAIXA"
    assert dados["lotes"] == [{"lote_id": lote.id, "quantidade_kg": 400.0}]


def test_criar_embalagem_com_peso_informado_divergente_retorna_422(client, db):
    """Peso informado diferente do calculado viola regra de negocio."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "peso_total_kg": "500.00",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "400.00"}],
        },
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "peso_total_kg" in erro["details"]


def test_criar_embalagem_com_peso_informado_igual_ao_calculado_e_aceito(client, db):
    """Peso informado igual ao calculado e o caso limite valido."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "peso_total_kg": "400.00",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "400.00"}],
        },
    )

    assert resposta.status_code == 201
    assert resposta.get_json()["data"]["peso_total_kg"] == 400.0


def test_criar_embalagem_com_lote_reprovado_retorna_422(client, db):
    """Somente lotes aprovados podem ser embalados."""
    session = db.session
    embarque = _embarque(session)
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote, resultado=ResultadoInspecao.REPROVADO)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "100.00"}],
        },
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "lote_id" in erro["details"]


def test_criar_embalagem_com_lote_sem_inspecao_retorna_422(client, db):
    """Lote sem inspecao nao pode ser embalado."""
    session = db.session
    embarque = _embarque(session)
    lote = criar_lote(session)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "100.00"}],
        },
    )

    assert resposta.status_code == 422
    assert resposta.get_json()["error"]["code"] == "BUSINESS_RULE_ERROR"


def test_criar_embalagem_ultrapassando_a_quantidade_do_lote_retorna_422(client, db):
    """A quantidade nao pode ultrapassar a colhida no lote."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session, quantidade="1000.00")

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "1000.01"}],
        },
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "quantidade_kg" in erro["details"]


def test_criar_embalagem_com_a_quantidade_total_do_lote_e_aceito(client, db):
    """Embalar exatamente a quantidade colhida e o caso limite valido."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session, quantidade="1000.00")

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "1000.00"}],
        },
    )

    assert resposta.status_code == 201
    assert resposta.get_json()["data"]["peso_total_kg"] == 1000.0


def test_criar_embalagem_com_quantidade_unidades_em_caixa_retorna_400(client, db):
    """`quantidade_unidades` so e aceito para PALETE."""
    session = db.session
    embarque = _embarque(session)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "quantidade_unidades": 10,
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "quantidade_unidades" in erro["details"]


def test_criar_embalagem_palete_com_quantidade_unidades_retorna_201(client, db):
    """Palete aceita a quantidade de unidades."""
    session = db.session
    embarque = _embarque(session)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "PALETE",
            "quantidade_unidades": 12,
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["tipo"] == "PALETE"
    assert dados["quantidade_unidades"] == 12


def test_criar_embalagem_com_embarque_inexistente_retorna_404(client):
    """Embalagem de embarque inexistente responde 404."""
    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": ID_INEXISTENTE, "tipo": "CAIXA"},
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_criar_embalagem_com_lote_inexistente_retorna_404(client, db):
    """Embalagem com lote inexistente responde 404."""
    session = db.session
    embarque = _embarque(session)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": ID_INEXISTENTE, "quantidade_kg": "100.00"}],
        },
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_criar_embalagem_sem_tipo_retorna_400(client, db):
    """Campo obrigatorio ausente e erro de validacao."""
    session = db.session
    embarque = _embarque(session)

    resposta = client.post("/api/embalagens", json={"embarque_id": embarque.id})

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "tipo" in erro["details"]


def test_criar_embalagem_com_campo_desconhecido_retorna_400(client, db):
    """Campo desconhecido e rejeitado pelo `reject_unknown`."""
    session = db.session
    embarque = _embarque(session)

    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": embarque.id, "tipo": "CAIXA", "extra": 1},
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_listar_embalagens_retorna_meta_de_paginacao(client, db):
    """A listagem de embalagens devolve `meta` de paginacao."""
    session = db.session
    embarque = _embarque(session)
    for _ in range(3):
        client.post(
            "/api/embalagens",
            json={"embarque_id": embarque.id, "tipo": "CAIXA"},
        )

    corpo = client.get("/api/embalagens?page=1&per_page=2").get_json()

    assert len(corpo["data"]) == 2
    assert corpo["meta"] == {"page": 1, "per_page": 2, "total": 3, "total_pages": 2}


def test_listar_embalagens_com_filtro_embarque_id_e_tipo(client, db):
    """Os filtros de listagem de embalagens funcionam em conjunto."""
    session = db.session
    embarque = _embarque(session)
    outro_embarque = _embarque(session)
    client.post("/api/embalagens", json={"embarque_id": embarque.id, "tipo": "CAIXA"})
    client.post("/api/embalagens", json={"embarque_id": embarque.id, "tipo": "PALETE"})
    client.post("/api/embalagens", json={"embarque_id": outro_embarque.id, "tipo": "CAIXA"})

    corpo = client.get(f"/api/embalagens?embarque_id={embarque.id}&tipo=CAIXA").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["embarque_id"] == embarque.id
    assert corpo["meta"]["total"] == 1


def test_listar_embalagens_com_tipo_invalido_retorna_400(client):
    """Tipo fora da enumeracao no filtro e erro de validacao."""
    resposta = client.get("/api/embalagens?tipo=ENVELOPE")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_obter_embalagem_inexistente_retorna_404(client):
    """Embalagem inexistente responde 404."""
    resposta = client.get(f"/api/embalagens/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_embalagem_retorna_lotes_e_rastreabilidade(client, db):
    """O detalhe traz os lotes e o rastro textual da embalagem."""
    session = db.session
    pomar = criar_pomar(session, variedade="Hass")
    lote = _lote_aprovado(session, pomar=pomar)
    embarque = _embarque(session)

    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "400.00"}],
        },
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    dados = client.get(f"/api/embalagens/{embalagem_id}").get_json()["data"]

    assert len(dados["lotes"]) == 1
    assert "Hass" in dados["rastreabilidade"]


def test_atualizar_embalagem_retorna_200(client, db):
    """A atualizacao troca o tipo e a quantidade de unidades."""
    session = db.session
    embarque = _embarque(session)
    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": embarque.id, "tipo": "CAIXA"},
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    resposta = client.put(
        f"/api/embalagens/{embalagem_id}",
        json={"tipo": "PALETE", "quantidade_unidades": 8},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["tipo"] == "PALETE"
    assert dados["quantidade_unidades"] == 8


def test_atualizar_embalagem_inexistente_retorna_404(client):
    """Atualizar embalagem inexistente responde 404."""
    resposta = client.put(f"/api/embalagens/{ID_INEXISTENTE}", json={"tipo": "PALETE"})

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_adicionar_lote_recalcula_o_peso(client, db):
    """Adicionar lote a embalagem recalcula o peso total."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session)
    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": embarque.id, "tipo": "CAIXA"},
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    resposta = client.post(
        f"/api/embalagens/{embalagem_id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": "250.00"},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["peso_total_kg"] == 250.0
    assert dados["lotes"] == [{"lote_id": lote.id, "quantidade_kg": 250.0}]


def test_adicionar_lote_inexistente_retorna_404(client, db):
    """Adicionar lote inexistente a embalagem responde 404."""
    session = db.session
    embarque = _embarque(session)
    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": embarque.id, "tipo": "CAIXA"},
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    resposta = client.post(
        f"/api/embalagens/{embalagem_id}/lotes",
        json={"lote_id": ID_INEXISTENTE, "quantidade_kg": "250.00"},
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_adicionar_lote_reprovado_retorna_422(client, db):
    """Adicionar lote reprovado viola regra de negocio."""
    session = db.session
    embarque = _embarque(session)
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote, resultado=ResultadoInspecao.REPROVADO)
    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": embarque.id, "tipo": "CAIXA"},
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    resposta = client.post(
        f"/api/embalagens/{embalagem_id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": "250.00"},
    )

    assert resposta.status_code == 422
    assert resposta.get_json()["error"]["code"] == "BUSINESS_RULE_ERROR"


def test_remover_lote_recalcula_o_peso(client, db):
    """Remover o lote da embalagem zera o peso recalculado."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session)
    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "400.00"}],
        },
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    resposta = client.delete(f"/api/embalagens/{embalagem_id}/lotes/{lote.id}")

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["peso_total_kg"] == 0.0
    assert dados["lotes"] == []


def test_remover_lote_nao_vinculado_retorna_404(client, db):
    """Remover um lote que nao esta na embalagem responde 404."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session)
    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": embarque.id, "tipo": "CAIXA"},
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    resposta = client.delete(f"/api/embalagens/{embalagem_id}/lotes/{lote.id}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_excluir_embalagem_retorna_204(client, db):
    """Embalagem de embarque em preparacao e excluida."""
    session = db.session
    embarque = _embarque(session)
    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": embarque.id, "tipo": "CAIXA"},
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    resposta = client.delete(f"/api/embalagens/{embalagem_id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/embalagens/{embalagem_id}").status_code == 404


def test_excluir_embalagem_de_embarque_que_saiu_retorna_409(client, db):
    """Embalagem de embarque que ja saiu nao pode ser excluida."""
    session = db.session
    embarque = _embarque(session)
    resposta = client.post(
        "/api/embalagens",
        json={"embarque_id": embarque.id, "tipo": "CAIXA"},
    )
    embalagem_id = resposta.get_json()["data"]["id"]
    embarque.status = StatusEmbarque.EM_TRANSITO
    session.commit()

    resposta = client.delete(f"/api/embalagens/{embalagem_id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_rastreabilidade_da_embalagem(client, db):
    """A rastreabilidade traz embalagem, lotes e embarque."""
    session = db.session
    pomar = criar_pomar(session, variedade="Breda")
    lote = _lote_aprovado(session, pomar=pomar)
    embarque = _embarque(session)
    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": "400.00"}],
        },
    )
    embalagem_id = resposta.get_json()["data"]["id"]

    dados = client.get(f"/api/embalagens/{embalagem_id}/rastreabilidade").get_json()["data"]

    assert dados["embalagem"]["id"] == embalagem_id
    assert len(dados["lotes"]) == 1
    assert dados["lotes"][0]["lote_id"] == lote.id
    assert dados["lotes"][0]["ultima_inspecao"]["resultado"] == "APROVADO"
    assert dados["embarque"]["id"] == embarque.id


def test_servico_embalagem_dispara_regra_de_peso_divergente(contexto_admin, db):
    """No dominio, peso divergente levanta `BusinessRuleError`."""
    session = db.session
    embarque = _embarque(session)
    lote = _lote_aprovado(session)

    with pytest.raises(BusinessRuleError, match="recalculado"):
        EmbalagemService.criar(
            {
                "embarque_id": embarque.id,
                "tipo": TipoEmbalagem.CAIXA,
                "peso_total_kg": Decimal("500.00"),
                "lotes": [{"lote_id": lote.id, "quantidade_kg": Decimal("400.00")}],
            }
        )
