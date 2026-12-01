"""Testes de API de Lote de Colheita e Inspecao de Qualidade."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.exceptions import BusinessRuleError
from app.models.enums import CargoFuncionario, ResultadoInspecao
from app.services.lote_service import LoteService
from tests.factories import (
    criar_embarque,
    criar_fazenda,
    criar_funcionario,
    criar_inspecao,
    criar_lote,
    criar_pomar,
)

ID_INEXISTENTE = "00000000-0000-0000-0000-000000000000"


def _embalagem_do_lote(client, db, lote, quantidade="400.00"):
    """Cria um embarque com uma embalagem contendo o lote aprovado."""
    session = db.session
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)
    embarque = criar_embarque(session, responsavel=responsavel)
    resposta = client.post(
        "/api/embalagens",
        json={
            "embarque_id": embarque.id,
            "tipo": "CAIXA",
            "lotes": [{"lote_id": lote.id, "quantidade_kg": quantidade}],
        },
    )
    assert resposta.status_code == 201
    return embarque


# ----------------------------------------------------------------------
# Lote de colheita
# ----------------------------------------------------------------------
def test_criar_lote_herda_variedade_do_pomar(client, db):
    """Sem variedade informada, o lote herda a variedade do pomar."""
    pomar = criar_pomar(db.session, variedade="Hass")

    resposta = client.post(
        "/api/lotes",
        json={
            "pomar_id": pomar.id,
            "data_colheita": "2026-08-18",
            "quantidade_kg": "1000.00",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["variedade"] == "Hass"
    assert dados["pomar_id"] == pomar.id
    assert dados["quantidade_kg"] == 1000.0


def test_criar_lote_com_variedade_igual_a_do_pomar_retorna_201(client, db):
    """Informando a variedade do pomar, o lote e criado normalmente."""
    pomar = criar_pomar(db.session, variedade="Hass")

    resposta = client.post(
        "/api/lotes",
        json={
            "pomar_id": pomar.id,
            "data_colheita": "2026-08-18",
            "quantidade_kg": "1000.00",
            "variedade": "Hass",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["variedade"] == "Hass"
    assert dados["pomar_id"] == pomar.id


def test_criar_lote_com_variedade_divergente_retorna_422(client, db):
    """Variedade diferente da do pomar viola regra de negocio."""
    pomar = criar_pomar(db.session, variedade="Hass")

    resposta = client.post(
        "/api/lotes",
        json={
            "pomar_id": pomar.id,
            "data_colheita": "2026-08-18",
            "quantidade_kg": "1000.00",
            "variedade": "Breda",
        },
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "variedade" in erro["details"]


def test_criar_lote_sem_quantidade_retorna_400(client, db):
    """Campo obrigatorio ausente e erro de validacao."""
    pomar = criar_pomar(db.session)

    resposta = client.post(
        "/api/lotes",
        json={"pomar_id": pomar.id, "data_colheita": "2026-08-18"},
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "quantidade_kg" in erro["details"]


def test_criar_lote_com_quantidade_negativa_retorna_400(client, db):
    """Quantidade negativa esta fora do intervalo aceito."""
    pomar = criar_pomar(db.session)

    resposta = client.post(
        "/api/lotes",
        json={
            "pomar_id": pomar.id,
            "data_colheita": "2026-08-18",
            "quantidade_kg": "-10.00",
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_lote_com_data_invalida_retorna_400(client, db):
    """Data fora do formato YYYY-MM-DD e erro de validacao."""
    pomar = criar_pomar(db.session)

    resposta = client.post(
        "/api/lotes",
        json={
            "pomar_id": pomar.id,
            "data_colheita": "18-08-2026",
            "quantidade_kg": "1000.00",
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "data_colheita" in erro["details"]


def test_criar_lote_com_campo_desconhecido_retorna_400(client, db):
    """Campo desconhecido e rejeitado pelo `reject_unknown`."""
    pomar = criar_pomar(db.session)

    resposta = client.post(
        "/api/lotes",
        json={
            "pomar_id": pomar.id,
            "data_colheita": "2026-08-18",
            "quantidade_kg": "1000.00",
            "extra": True,
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_lote_com_pomar_inexistente_retorna_404(client):
    """Lote de pomar inexistente responde 404."""
    resposta = client.post(
        "/api/lotes",
        json={
            "pomar_id": ID_INEXISTENTE,
            "data_colheita": "2026-08-18",
            "quantidade_kg": "1000.00",
        },
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_lote_inexistente_retorna_404(client):
    """Lote inexistente responde 404."""
    resposta = client.get(f"/api/lotes/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_lote_retorna_status_e_quantidades(client, db):
    """O detalhe traz status de qualidade e saldo disponivel."""
    session = db.session
    lote = criar_lote(session, quantidade_kg=Decimal("1000.00"))
    criar_inspecao(session, lote=lote)

    dados = client.get(f"/api/lotes/{lote.id}").get_json()["data"]

    assert dados["status_qualidade"] == "APROVADO"
    assert dados["quantidade_embalada_kg"] == 0.0
    assert dados["quantidade_disponivel_kg"] == 1000.0
    assert dados["inspecoes_count"] == 1


def test_atualizar_lote_retorna_200(client, db):
    """A atualizacao do lote aplica os campos enviados."""
    lote = criar_lote(db.session, quantidade_kg=Decimal("1000.00"))

    resposta = client.put(f"/api/lotes/{lote.id}", json={"quantidade_kg": "1200.00"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["quantidade_kg"] == 1200.0


def test_atualizar_lote_abaixo_do_ja_embalado_retorna_422(client, db):
    """Nao se pode reduzir a quantidade abaixo do ja embalado."""
    session = db.session
    lote = criar_lote(session, quantidade_kg=Decimal("1000.00"))
    criar_inspecao(session, lote=lote)
    _embalagem_do_lote(client, db, lote, quantidade="400.00")

    resposta = client.put(f"/api/lotes/{lote.id}", json={"quantidade_kg": "399.99"})

    assert resposta.status_code == 422
    assert resposta.get_json()["error"]["code"] == "BUSINESS_RULE_ERROR"


def test_atualizar_lote_para_o_valor_ja_embalado_e_aceito(client, db):
    """Reduzir a quantidade ate o valor embalado e o caso limite valido."""
    session = db.session
    lote = criar_lote(session, quantidade_kg=Decimal("1000.00"))
    criar_inspecao(session, lote=lote)
    _embalagem_do_lote(client, db, lote, quantidade="400.00")

    resposta = client.put(f"/api/lotes/{lote.id}", json={"quantidade_kg": "400.00"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["quantidade_kg"] == 400.0


def test_excluir_lote_retorna_204(client, db):
    """Lote sem dependencias e excluido."""
    lote = criar_lote(db.session)

    resposta = client.delete(f"/api/lotes/{lote.id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/lotes/{lote.id}").status_code == 404


def test_excluir_lote_com_inspecao_retorna_409(client, db):
    """Lote com inspecao vinculada nao pode ser excluido."""
    session = db.session
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote)

    resposta = client.delete(f"/api/lotes/{lote.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_excluir_lote_com_embalagem_retorna_409(client, db):
    """Lote com embalagem vinculada nao pode ser excluido."""
    session = db.session
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote)
    _embalagem_do_lote(client, db, lote)

    resposta = client.delete(f"/api/lotes/{lote.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_listar_lotes_retorna_meta_de_paginacao(client, db):
    """A listagem de lotes devolve `meta` de paginacao."""
    session = db.session
    for _ in range(3):
        criar_lote(session)

    corpo = client.get("/api/lotes?page=1&per_page=2").get_json()

    assert len(corpo["data"]) == 2
    assert corpo["meta"] == {"page": 1, "per_page": 2, "total": 3, "total_pages": 2}


def test_filtro_status_qualidade_usa_inspecao_mais_recente(client, db):
    """O filtro usa a inspecao mais recente (data mais nova)."""
    session = db.session
    lote = criar_lote(session)
    criar_inspecao(
        session,
        lote=lote,
        resultado=ResultadoInspecao.REPROVADO,
        data_inspecao=date(2026, 8, 19),
    )
    criar_inspecao(
        session,
        lote=lote,
        resultado=ResultadoInspecao.APROVADO,
        data_inspecao=date(2026, 8, 20),
    )

    aprovados = client.get("/api/lotes?status_qualidade=APROVADO").get_json()
    reprovados = client.get("/api/lotes?status_qualidade=REPROVADO").get_json()

    assert [item["id"] for item in aprovados["data"]] == [lote.id]
    assert reprovados["data"] == []
    assert client.get(f"/api/lotes/{lote.id}").get_json()["data"]["status_qualidade"] == "APROVADO"


def test_filtro_status_qualidade_nao_inspecionado(client, db):
    """Lote sem inspecao aparece como NAO_INSPECIONADO."""
    session = db.session
    lote_inspecionado = criar_lote(session)
    criar_inspecao(session, lote=lote_inspecionado)
    lote_sem_inspecao = criar_lote(session)

    corpo = client.get("/api/lotes?status_qualidade=NAO_INSPECIONADO").get_json()

    assert [item["id"] for item in corpo["data"]] == [lote_sem_inspecao.id]


def test_filtro_status_qualidade_invalido_retorna_400(client):
    """Status de qualidade desconhecido e erro de validacao."""
    resposta = client.get("/api/lotes?status_qualidade=QUALQUER")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_filtro_por_fazenda_id(client, db):
    """O filtro por fazenda restringe os lotes retornados."""
    session = db.session
    fazenda = criar_fazenda(session)
    pomar = criar_pomar(session, fazenda=fazenda)
    lote_da_fazenda = criar_lote(session, pomar=pomar)
    criar_lote(session)

    corpo = client.get(f"/api/lotes?fazenda_id={fazenda.id}").get_json()

    assert [item["id"] for item in corpo["data"]] == [lote_da_fazenda.id]


def test_listar_inspecoes_do_lote(client, db):
    """O lote lista o proprio historico de inspecoes."""
    session = db.session
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote)
    criar_inspecao(session, lote=lote)

    corpo = client.get(f"/api/lotes/{lote.id}/inspecoes").get_json()

    assert len(corpo["data"]) == 2
    assert corpo["meta"]["total"] == 2


def test_listar_embalagens_do_lote(client, db):
    """O lote lista as embalagens que o contem."""
    session = db.session
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote)
    _embalagem_do_lote(client, db, lote)

    corpo = client.get(f"/api/lotes/{lote.id}/embalagens").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["quantidade_do_lote_kg"] == 400.0


def test_historico_do_lote_retorna_linha_do_tempo_completa(client, db):
    """O historico liga pomar, fazenda, inspecoes, embalagens e embarques."""
    session = db.session
    pomar = criar_pomar(session)
    lote = criar_lote(session, pomar=pomar)
    criar_inspecao(session, lote=lote)
    embarque = _embalagem_do_lote(client, db, lote)

    dados = client.get(f"/api/lotes/{lote.id}/historico").get_json()["data"]

    assert dados["lote"]["id"] == lote.id
    assert dados["pomar"]["id"] == pomar.id
    assert dados["fazenda"]["id"] == pomar.fazenda_id
    assert len(dados["inspecoes"]) == 1
    assert len(dados["embalagens"]) == 1
    assert len(dados["embarques"]) == 1
    assert dados["embarques"][0]["id"] == embarque.id


def test_historico_de_lote_inexistente_retorna_404(client):
    """Historico de lote inexistente responde 404."""
    resposta = client.get(f"/api/lotes/{ID_INEXISTENTE}/historico")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


# ----------------------------------------------------------------------
# Inspecao de qualidade
# ----------------------------------------------------------------------
def test_criar_inspecao_retorna_201(client, db):
    """Inspecao valida e registrada."""
    session = db.session
    lote = criar_lote(session)
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 1 - Premium",
            "percentual_defeitos": "2.50",
            "resultado": "APROVADO",
            "data_inspecao": "2026-08-19",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["lote_id"] == lote.id
    assert dados["resultado"] == "APROVADO"
    assert dados["percentual_defeitos"] == 2.5
    assert dados["inspetor_nome"] == inspetor.nome


def test_criar_inspecao_com_percentual_acima_de_100_retorna_400(client, db):
    """Percentual de defeitos acima de 100 e erro de validacao."""
    session = db.session
    lote = criar_lote(session)
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 1",
            "percentual_defeitos": "100.01",
            "resultado": "REPROVADO",
            "data_inspecao": "2026-08-19",
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_inspecao_com_percentual_negativo_retorna_400(client, db):
    """Percentual de defeitos negativo e erro de validacao."""
    session = db.session
    lote = criar_lote(session)
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 1",
            "percentual_defeitos": "-0.01",
            "resultado": "APROVADO",
            "data_inspecao": "2026-08-19",
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_inspecao_com_percentual_no_limite_suportado(client, db):
    """Percentuais 0 e 100 sao aceitos (casos limite)."""
    session = db.session
    lote = criar_lote(session)
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)
    corpo_base = {
        "lote_id": lote.id,
        "inspetor_id": inspetor.id,
        "classificacao": "Grau 1",
        "resultado": "APROVADO",
        "data_inspecao": "2026-08-19",
    }

    zero = client.post("/api/inspecoes", json={**corpo_base, "percentual_defeitos": "0"})
    cem = client.post("/api/inspecoes", json={**corpo_base, "percentual_defeitos": "100"})

    assert zero.status_code == 201
    assert cem.status_code == 201


def test_criar_inspecao_com_inspetor_sem_cargo_inspector_retorna_422(client, db):
    """Somente inspeutores podem registrar inspecoes."""
    session = db.session
    lote = criar_lote(session)
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": responsavel.id,
            "classificacao": "Grau 1",
            "percentual_defeitos": "2.00",
            "resultado": "APROVADO",
            "data_inspecao": "2026-08-19",
        },
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "inspetor_id" in erro["details"]


def test_criar_inspecao_reprovando_lote_embalado_retorna_422(client, db):
    """Lote ja embalado nao pode ser reprovado."""
    session = db.session
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote)
    _embalagem_do_lote(client, db, lote)
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 3",
            "percentual_defeitos": "40.00",
            "resultado": "REPROVADO",
            "data_inspecao": "2026-08-25",
        },
    )

    assert resposta.status_code == 422
    assert resposta.get_json()["error"]["code"] == "BUSINESS_RULE_ERROR"


def test_criar_inspecao_com_lote_inexistente_retorna_404(client, db):
    """Inspecao de lote inexistente responde 404."""
    inspetor = criar_funcionario(db.session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": ID_INEXISTENTE,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 1",
            "percentual_defeitos": "2.00",
            "resultado": "APROVADO",
            "data_inspecao": "2026-08-19",
        },
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_criar_inspecao_com_inspetor_inexistente_retorna_404(client, db):
    """Inspecao com inspetor inexistente responde 404."""
    lote = criar_lote(db.session)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": ID_INEXISTENTE,
            "classificacao": "Grau 1",
            "percentual_defeitos": "2.00",
            "resultado": "APROVADO",
            "data_inspecao": "2026-08-19",
        },
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_criar_inspecao_sem_classificacao_retorna_400(client, db):
    """Campo obrigatorio ausente e erro de validacao."""
    session = db.session
    lote = criar_lote(session)
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "percentual_defeitos": "2.00",
            "resultado": "APROVADO",
            "data_inspecao": "2026-08-19",
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_inspecao_com_resultado_invalido_retorna_400(client, db):
    """Resultado fora da enumeracao e erro de validacao."""
    session = db.session
    lote = criar_lote(session)
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 1",
            "percentual_defeitos": "2.00",
            "resultado": "EM_ANALISE",
            "data_inspecao": "2026-08-19",
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_obter_inspecao_retorna_inspetor_nome(client, db):
    """O detalhe da inspecao identifica o inspetor."""
    session = db.session
    lote = criar_lote(session)
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)
    inspecao = criar_inspecao(session, lote=lote, inspetor=inspetor)

    dados = client.get(f"/api/inspecoes/{inspecao.id}").get_json()["data"]

    assert dados["inspetor_nome"] == inspetor.nome
    assert dados["lote_id"] == lote.id


def test_obter_inspecao_inexistente_retorna_404(client):
    """Inspecao inexistente responde 404."""
    resposta = client.get(f"/api/inspecoes/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_atualizar_inspecao_retorna_200(client, db):
    """A atualizacao aplica somente os campos enviados."""
    session = db.session
    lote = criar_lote(session)
    inspecao = criar_inspecao(session, lote=lote)

    resposta = client.put(
        f"/api/inspecoes/{inspecao.id}",
        json={"percentual_defeitos": "7.25", "observacoes": "Revisada"},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["percentual_defeitos"] == 7.25
    assert dados["observacoes"] == "Revisada"


def test_atualizar_inspecao_de_lote_embalado_retorna_422(client, db):
    """Nao se pode reclassificar a inspecao de um lote ja embalado."""
    session = db.session
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote)
    _embalagem_do_lote(client, db, lote)
    inspecao = criar_inspecao(
        session,
        lote=lote,
        resultado=ResultadoInspecao.APROVADO,
        data_inspecao=date(2026, 8, 20),
    )

    resposta = client.put(f"/api/inspecoes/{inspecao.id}", json={"resultado": "REPROVADO"})

    assert resposta.status_code == 422
    assert resposta.get_json()["error"]["code"] == "BUSINESS_RULE_ERROR"


def test_excluir_inspecao_retorna_204(client, db):
    """Inspecao de lote ainda nao embalado pode ser excluida."""
    session = db.session
    lote = criar_lote(session)
    inspecao = criar_inspecao(session, lote=lote)

    resposta = client.delete(f"/api/inspecoes/{inspecao.id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/inspecoes/{inspecao.id}").status_code == 404


def test_listar_inspecoes_com_filtro_resultado_e_lote(client, db):
    """Os filtros de listagem de inspecoes funcionam em conjunto."""
    session = db.session
    lote = criar_lote(session)
    outro_lote = criar_lote(session)
    criar_inspecao(session, lote=lote, resultado=ResultadoInspecao.APROVADO)
    criar_inspecao(session, lote=lote, resultado=ResultadoInspecao.REPROVADO)
    criar_inspecao(session, lote=outro_lote, resultado=ResultadoInspecao.APROVADO)

    corpo = client.get(f"/api/inspecoes?lote_id={lote.id}&resultado=REPROVADO").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["lote_id"] == lote.id
    assert corpo["data"][0]["resultado"] == "REPROVADO"


def test_listar_inspecoes_com_resultado_invalido_retorna_400(client):
    """Resultado invalido no filtro e erro de validacao."""
    resposta = client.get("/api/inspecoes?resultado=QUALQUER")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_obter_lote_da_inspecao(client, db):
    """A inspecao expoe o lote inspecionado."""
    session = db.session
    lote = criar_lote(session)
    inspecao = criar_inspecao(session, lote=lote)

    dados = client.get(f"/api/inspecoes/{inspecao.id}/lote").get_json()["data"]

    assert dados["id"] == lote.id


def test_servico_lote_dispara_regra_de_variedade(contexto_admin, db):
    """No dominio, variedade divergente levanta `BusinessRuleError`."""
    pomar = criar_pomar(db.session, variedade="Hass")

    with pytest.raises(BusinessRuleError, match="diverge"):
        LoteService.criar(
            {
                "pomar_id": pomar.id,
                "data_colheita": date(2026, 8, 18),
                "quantidade_kg": Decimal("1000.00"),
                "variedade": "Breda",
            }
        )
