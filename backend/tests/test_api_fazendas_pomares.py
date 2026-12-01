"""Testes de API de Fazenda e Pomar."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.exceptions import ValidationError
from app.models.enums import ResultadoInspecao
from app.services.pomar_service import PomarService
from tests.factories import criar_fazenda, criar_inspecao, criar_lote, criar_pomar

ID_INEXISTENTE = "00000000-0000-0000-0000-000000000000"


# ----------------------------------------------------------------------
# Fazenda
# ----------------------------------------------------------------------
def test_criar_fazenda_retorna_201(client):
    """Fazenda valida e criada."""
    resposta = client.post(
        "/api/fazendas",
        json={
            "nome": "Fazenda Boa Vista",
            "localizacao": "Mogi Mirim, SP",
            "produtor_responsavel": "Joao Produtor",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["nome"] == "Fazenda Boa Vista"
    assert dados["localizacao"] == "Mogi Mirim, SP"
    assert dados["produtor_responsavel"] == "Joao Produtor"
    assert dados["id"]


def test_criar_fazenda_sem_nome_retorna_400(client):
    """Campo obrigatorio ausente e erro de validacao."""
    resposta = client.post(
        "/api/fazendas",
        json={"localizacao": "Mogi Mirim, SP", "produtor_responsavel": "Joao"},
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "nome" in erro["details"]


def test_criar_fazenda_com_nome_de_tipo_errado_retorna_400(client):
    """Tipo invalido no campo textual e erro de validacao."""
    resposta = client.post(
        "/api/fazendas",
        json={"nome": 123, "localizacao": "Mogi Mirim, SP", "produtor_responsavel": "Joao"},
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_fazenda_com_campo_desconhecido_retorna_400(client):
    """Campo desconhecido e rejeitado pelo `reject_unknown`."""
    resposta = client.post(
        "/api/fazendas",
        json={
            "nome": "Fazenda Sem Campo Extra",
            "localizacao": "Mogi Mirim, SP",
            "produtor_responsavel": "Joao",
            "campo_desconhecido": "valor",
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "campo_desconhecido" in erro["details"]


def test_criar_fazenda_com_nome_duplicado_retorna_409(client, db):
    """Nome de fazenda e unico."""
    criar_fazenda(db.session, nome="Fazenda Repetida")

    resposta = client.post(
        "/api/fazendas",
        json={
            "nome": "Fazenda Repetida",
            "localizacao": "Mogi Mirim, SP",
            "produtor_responsavel": "Joao",
        },
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_listar_fazendas_retorna_meta_de_paginacao(client, db):
    """A listagem devolve `meta` com paginacao."""
    session = db.session
    for indice in range(3):
        criar_fazenda(session, nome=f"Fazenda {indice}")

    resposta = client.get("/api/fazendas?page=1&per_page=2")

    assert resposta.status_code == 200
    corpo = resposta.get_json()
    assert len(corpo["data"]) == 2
    assert corpo["meta"] == {"page": 1, "per_page": 2, "total": 3, "total_pages": 2}


def test_listar_fazendas_ultima_pagina_retorna_ultimo_item(client, db):
    """A ultima pagina devolve apenas os itens restantes (caso limite)."""
    session = db.session
    for indice in range(3):
        criar_fazenda(session, nome=f"Fazenda {indice}")

    corpo = client.get("/api/fazendas?page=2&per_page=2").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["meta"]["page"] == 2
    assert corpo["meta"]["total_pages"] == 2


def test_listar_fazendas_com_page_invalido_retorna_400(client):
    """`page` precisa ser maior ou igual a 1."""
    resposta = client.get("/api/fazendas?page=0")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_listar_fazendas_com_per_page_acima_do_limite_retorna_400(client):
    """`per_page` acima de 100 e rejeitado (caso limite)."""
    resposta = client.get("/api/fazendas?per_page=101")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_listar_fazendas_com_filtro_q(client, db):
    """O filtro textual busca por nome ou localizacao."""
    session = db.session
    criar_fazenda(session, nome="Fazenda Aurora", localizacao="Pindamonhangaba, SP")
    criar_fazenda(session, nome="Fazenda Apolo", localizacao="Holambra, SP")

    corpo = client.get("/api/fazendas?q=Aurora").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["nome"] == "Fazenda Aurora"


def test_obter_fazenda_inexistente_retorna_404(client):
    """Fazenda inexistente responde 404."""
    resposta = client.get(f"/api/fazendas/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_fazenda_retorna_contadores_de_pomares_e_lotes(client, db):
    """O detalhe traz `pomares_count` e `lotes_count` reais."""
    session = db.session
    fazenda = criar_fazenda(session)
    pomar = criar_pomar(session, fazenda=fazenda)
    criar_lote(session, pomar=pomar)
    criar_lote(session, pomar=pomar)

    dados = client.get(f"/api/fazendas/{fazenda.id}").get_json()["data"]

    assert dados["pomares_count"] == 1
    assert dados["lotes_count"] == 2


def test_atualizar_fazenda_retorna_200(client, db):
    """A atualizacao aplica somente os campos enviados."""
    fazenda = criar_fazenda(db.session, nome="Fazenda Antiga")

    resposta = client.put(f"/api/fazendas/{fazenda.id}", json={"nome": "Fazenda Nova"})

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["nome"] == "Fazenda Nova"
    assert dados["localizacao"] == fazenda.localizacao


def test_atualizar_fazenda_inexistente_retorna_404(client):
    """Atualizar fazenda inexistente responde 404."""
    resposta = client.put(f"/api/fazendas/{ID_INEXISTENTE}", json={"nome": "X"})

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_excluir_fazenda_retorna_204(client, db):
    """Fazenda sem dependencias e excluida."""
    fazenda = criar_fazenda(db.session)

    resposta = client.delete(f"/api/fazendas/{fazenda.id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/fazendas/{fazenda.id}").status_code == 404


def test_excluir_fazenda_com_pomares_retorna_409(client, db):
    """Fazenda com pomares vinculados nao pode ser excluida."""
    session = db.session
    fazenda = criar_fazenda(session)
    criar_pomar(session, fazenda=fazenda)

    resposta = client.delete(f"/api/fazendas/{fazenda.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_listar_pomares_da_fazenda(client, db):
    """A fazenda lista apenas os proprios pomares."""
    session = db.session
    fazenda = criar_fazenda(session)
    criar_pomar(session, fazenda=fazenda)
    criar_pomar(session)

    corpo = client.get(f"/api/fazendas/{fazenda.id}/pomares").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["fazenda_id"] == fazenda.id


def test_listar_lotes_da_fazenda(client, db):
    """A fazenda lista os lotes dos seus pomares."""
    session = db.session
    fazenda = criar_fazenda(session)
    pomar = criar_pomar(session, fazenda=fazenda)
    criar_lote(session, pomar=pomar)

    corpo = client.get(f"/api/fazendas/{fazenda.id}/lotes").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["pomar_id"] == pomar.id


def test_resumo_da_fazenda_reflete_dados_reais(client, db):
    """O resumo consolida a producao real dos lotes."""
    session = db.session
    fazenda = criar_fazenda(session)
    pomar = criar_pomar(session, fazenda=fazenda)
    lote_aprovado = criar_lote(session, pomar=pomar, quantidade_kg=Decimal("500.00"))
    criar_inspecao(session, lote=lote_aprovado, resultado=ResultadoInspecao.APROVADO)
    lote_reprovado = criar_lote(session, pomar=pomar, quantidade_kg=Decimal("1000.00"))
    criar_inspecao(session, lote=lote_reprovado, resultado=ResultadoInspecao.REPROVADO)

    dados = client.get(f"/api/fazendas/{fazenda.id}/resumo").get_json()["data"]

    assert dados["fazenda_id"] == fazenda.id
    assert dados["total_pomares"] == 1
    assert dados["total_lotes"] == 2
    assert dados["quantidade_colhida_kg"] == 1500.0
    assert dados["lotes_aprovados"] == 1
    assert dados["lotes_reprovados"] == 1
    assert dados["quantidade_aprovada_kg"] == 500.0


def test_resumo_de_fazenda_inexistente_retorna_404(client):
    """Resumo de fazenda inexistente responde 404."""
    resposta = client.get(f"/api/fazendas/{ID_INEXISTENTE}/resumo")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


# ----------------------------------------------------------------------
# Pomar
# ----------------------------------------------------------------------
def test_criar_pomar_retorna_201(client, db):
    """Pomar valido e criado."""
    fazenda = criar_fazenda(db.session)

    resposta = client.post(
        "/api/pomares",
        json={
            "fazenda_id": fazenda.id,
            "variedade": "Hass",
            "area_hectares": "12.50",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["fazenda_id"] == fazenda.id
    assert dados["variedade"] == "Hass"
    assert dados["area_hectares"] == 12.5


def test_criar_pomar_sem_variedade_retorna_400(client, db):
    """Campo obrigatorio ausente e erro de validacao."""
    fazenda = criar_fazenda(db.session)

    resposta = client.post(
        "/api/pomares",
        json={"fazenda_id": fazenda.id, "area_hectares": "10.00"},
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "variedade" in erro["details"]


def test_criar_pomar_com_area_negativa_retorna_400(client, db):
    """Decimal negativo esta fora do intervalo aceito."""
    fazenda = criar_fazenda(db.session)

    resposta = client.post(
        "/api/pomares",
        json={"fazenda_id": fazenda.id, "variedade": "Hass", "area_hectares": "-5.00"},
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_pomar_com_area_zerada_retorna_400(client, db):
    """Area zerada e rejeitada como valor fora do intervalo (caso limite)."""
    fazenda = criar_fazenda(db.session)

    resposta = client.post(
        "/api/pomares",
        json={"fazenda_id": fazenda.id, "variedade": "Hass", "area_hectares": "0"},
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "area_hectares" in erro["details"]


def test_criar_pomar_com_area_minima_valida_retorna_201(client, db):
    """Area positiva minima e aceita (caso limite)."""
    fazenda = criar_fazenda(db.session)

    resposta = client.post(
        "/api/pomares",
        json={"fazenda_id": fazenda.id, "variedade": "Hass", "area_hectares": "0.01"},
    )

    assert resposta.status_code == 201
    assert resposta.get_json()["data"]["area_hectares"] == 0.01


def test_criar_pomar_com_variedade_duplicada_na_fazenda_retorna_409(client, db):
    """Variedade e unica dentro da mesma fazenda."""
    session = db.session
    fazenda = criar_fazenda(session)
    criar_pomar(session, fazenda=fazenda, variedade="Hass")

    resposta = client.post(
        "/api/pomares",
        json={"fazenda_id": fazenda.id, "variedade": "Hass", "area_hectares": "10.00"},
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_criar_pomar_com_variedade_repetida_em_outra_fazenda_retorna_201(client, db):
    """A unicidade da variedade vale apenas por fazenda (caso limite)."""
    session = db.session
    primeira = criar_fazenda(session)
    segunda = criar_fazenda(session)
    criar_pomar(session, fazenda=primeira, variedade="Hass")

    resposta = client.post(
        "/api/pomares",
        json={"fazenda_id": segunda.id, "variedade": "Hass", "area_hectares": "10.00"},
    )

    assert resposta.status_code == 201


def test_criar_pomar_com_fazenda_inexistente_retorna_404(client):
    """Pomar de fazenda inexistente responde 404."""
    resposta = client.post(
        "/api/pomares",
        json={"fazenda_id": ID_INEXISTENTE, "variedade": "Hass", "area_hectares": "10.00"},
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_criar_pomar_com_campo_desconhecido_retorna_400(client, db):
    """Campo desconhecido e rejeitado pelo `reject_unknown`."""
    fazenda = criar_fazenda(db.session)

    resposta = client.post(
        "/api/pomares",
        json={
            "fazenda_id": fazenda.id,
            "variedade": "Hass",
            "area_hectares": "10.00",
            "extra": 1,
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_obter_pomar_retorna_fazenda_nome_e_lotes_count(client, db):
    """O detalhe do pomar traz `fazenda_nome` e `lotes_count`."""
    session = db.session
    fazenda = criar_fazenda(session, nome="Fazenda Sol")
    pomar = criar_pomar(session, fazenda=fazenda)
    criar_lote(session, pomar=pomar)

    dados = client.get(f"/api/pomares/{pomar.id}").get_json()["data"]

    assert dados["fazenda_nome"] == "Fazenda Sol"
    assert dados["lotes_count"] == 1


def test_obter_pomar_inexistente_retorna_404(client):
    """Pomar inexistente responde 404."""
    resposta = client.get(f"/api/pomares/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_atualizar_pomar_retorna_200(client, db):
    """A atualizacao do pomar aplica os campos enviados."""
    pomar = criar_pomar(db.session, area_hectares=Decimal("10.00"))

    resposta = client.put(f"/api/pomares/{pomar.id}", json={"area_hectares": "15.00"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["area_hectares"] == 15.0


def test_atualizar_pomar_inexistente_retorna_404(client):
    """Atualizar pomar inexistente responde 404."""
    resposta = client.put(f"/api/pomares/{ID_INEXISTENTE}", json={"area_hectares": "15.00"})

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_excluir_pomar_retorna_204(client, db):
    """Pomar sem lotes e excluido."""
    pomar = criar_pomar(db.session)

    resposta = client.delete(f"/api/pomares/{pomar.id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/pomares/{pomar.id}").status_code == 404


def test_excluir_pomar_com_lotes_retorna_409(client, db):
    """Pomar com lotes vinculados nao pode ser excluido."""
    session = db.session
    pomar = criar_pomar(session)
    criar_lote(session, pomar=pomar)

    resposta = client.delete(f"/api/pomares/{pomar.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_listar_pomares_com_filtro_fazenda_id(client, db):
    """O filtro por fazenda restringe a listagem."""
    session = db.session
    fazenda = criar_fazenda(session)
    criar_pomar(session, fazenda=fazenda)
    criar_pomar(session)

    corpo = client.get(f"/api/pomares?fazenda_id={fazenda.id}").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["fazenda_id"] == fazenda.id


def test_listar_lotes_do_pomar(client, db):
    """O pomar lista apenas os proprios lotes."""
    session = db.session
    pomar = criar_pomar(session)
    criar_lote(session, pomar=pomar)
    criar_lote(session)

    corpo = client.get(f"/api/pomares/{pomar.id}/lotes").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["pomar_id"] == pomar.id


def test_servico_pomar_rejeita_area_zerada_com_erro_de_dominio(contexto_admin, db):
    """No dominio, area zerada levanta `ValidationError`."""
    fazenda = criar_fazenda(db.session)

    with pytest.raises(ValidationError, match="area_hectares"):
        PomarService.criar(
            {
                "fazenda_id": fazenda.id,
                "variedade": "Hass",
                "area_hectares": Decimal("0"),
            }
        )
