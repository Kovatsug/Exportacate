"""Testes de API de Funcionario."""

from __future__ import annotations

import pytest

from app.exceptions import BusinessRuleError
from app.models.enums import CargoFuncionario
from app.services.funcionario_service import FuncionarioService
from tests.factories import (
    criar_embarque,
    criar_funcionario,
    criar_inspecao,
    criar_lote,
)

ID_INEXISTENTE = "00000000-0000-0000-0000-000000000000"


def test_criar_funcionario_retorna_201(client):
    """Funcionario valido e criado."""
    resposta = client.post(
        "/api/funcionarios",
        json={
            "nome": "Joao Inspetor",
            "cargo": "INSPECTOR",
            "email": "joao@exportacate.com.br",
            "telefone": "+55 19 99999-0000",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["nome"] == "Joao Inspetor"
    assert dados["cargo"] == "INSPECTOR"
    assert dados["email"] == "joao@exportacate.com.br"


def test_criar_funcionario_sem_nome_retorna_400(client):
    """Campo obrigatorio ausente e erro de validacao."""
    resposta = client.post("/api/funcionarios", json={"cargo": "INSPECTOR"})

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "nome" in erro["details"]


def test_criar_funcionario_sem_cargo_retorna_400(client):
    """Cargo e obrigatorio."""
    resposta = client.post("/api/funcionarios", json={"nome": "Sem Cargo"})

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "cargo" in erro["details"]


def test_criar_funcionario_com_cargo_invalido_retorna_400(client):
    """Cargo fora da enumeracao e erro de validacao."""
    resposta = client.post(
        "/api/funcionarios",
        json={"nome": "Cargo Invalido", "cargo": "SUPERVISOR"},
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_funcionario_com_email_invalido_retorna_400(client):
    """E-mail fora do formato aceito e erro de validacao."""
    resposta = client.post(
        "/api/funcionarios",
        json={"nome": "Email Invalido", "cargo": "INSPECTOR", "email": "email-invalido"},
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "email" in erro["details"]


def test_criar_funcionario_com_email_duplicado_retorna_409(client, db):
    """E-mail informado e unico."""
    criar_funcionario(db.session, email="duplicado@exportacate.com.br")

    resposta = client.post(
        "/api/funcionarios",
        json={
            "nome": "Outro Funcionario",
            "cargo": "INSPECTOR",
            "email": "duplicado@exportacate.com.br",
        },
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_listar_funcionarios_retorna_meta_de_paginacao(client, db):
    """A listagem de funcionarios devolve `meta` de paginacao."""
    session = db.session
    for indice in range(3):
        criar_funcionario(session, nome=f"Funcionario {indice}")

    corpo = client.get("/api/funcionarios?page=1&per_page=2").get_json()

    assert len(corpo["data"]) == 2
    assert corpo["meta"] == {"page": 1, "per_page": 2, "total": 3, "total_pages": 2}


def test_listar_funcionarios_com_filtro_cargo(client, db):
    """O filtro por cargo restringe a listagem."""
    session = db.session
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)

    corpo = client.get("/api/funcionarios?cargo=RESPONSAVEL_EMBARQUE").get_json()

    assert [item["id"] for item in corpo["data"]] == [responsavel.id]
    assert inspetor.id not in [item["id"] for item in corpo["data"]]


def test_listar_funcionarios_com_cargo_invalido_retorna_400(client):
    """Cargo invalido no filtro deve ser erro de validacao."""
    resposta = client.get("/api/funcionarios?cargo=QUALQUER")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_obter_funcionario_inexistente_retorna_404(client):
    """Funcionario inexistente responde 404."""
    resposta = client.get(f"/api/funcionarios/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_funcionario_retorna_inspecoes_e_embarques_count(client, db):
    """O detalhe conta inspecoes e embarques do funcionario."""
    session = db.session
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote, inspetor=inspetor)
    criar_embarque(session, responsavel=responsavel)

    dados_inspetor = client.get(f"/api/funcionarios/{inspetor.id}").get_json()["data"]
    dados_responsavel = client.get(f"/api/funcionarios/{responsavel.id}").get_json()["data"]

    assert dados_inspetor["inspecoes_count"] == 1
    assert dados_inspetor["embarques_count"] == 0
    assert dados_responsavel["embarques_count"] == 1
    assert dados_responsavel["inspecoes_count"] == 0


def test_atualizar_funcionario_retorna_200(client, db):
    """A atualizacao aplica somente os campos enviados."""
    funcionario = criar_funcionario(db.session, nome="Nome Antigo")

    resposta = client.put(
        f"/api/funcionarios/{funcionario.id}",
        json={"nome": "Nome Novo", "telefone": "+55 19 98888-0000"},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["nome"] == "Nome Novo"
    assert dados["telefone"] == "+55 19 98888-0000"
    assert dados["cargo"] == funcionario.cargo.value


def test_atualizar_funcionario_com_email_duplicado_retorna_409(client, db):
    """E-mail ja cadastrado bloqueia a atualizacao."""
    session = db.session
    criar_funcionario(session, email="ocupado@exportacate.com.br")
    funcionario = criar_funcionario(session)

    resposta = client.put(
        f"/api/funcionarios/{funcionario.id}",
        json={"email": "ocupado@exportacate.com.br"},
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_atualizar_funcionario_inexistente_retorna_404(client):
    """Atualizar funcionario inexistente responde 404."""
    resposta = client.put(f"/api/funcionarios/{ID_INEXISTENTE}", json={"nome": "X"})

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_alterar_cargo_de_inspetor_com_inspecoes_retorna_422(client, db):
    """Inspetor que ja registrou inspecoes nao pode ter o cargo alterado."""
    session = db.session
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote, inspetor=inspetor)

    resposta = client.put(f"/api/funcionarios/{inspetor.id}", json={"cargo": "OUTRO"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "cargo" in erro["details"]


def test_alterar_cargo_de_responsavel_com_embarques_retorna_422(client, db):
    """Responsavel que ja tem embarques nao pode ter o cargo alterado."""
    session = db.session
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)
    criar_embarque(session, responsavel=responsavel)

    resposta = client.put(f"/api/funcionarios/{responsavel.id}", json={"cargo": "OUTRO"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "cargo" in erro["details"]


def test_alterar_cargo_de_inspetor_sem_inspecoes_e_aceito(client, db):
    """Inspetor sem historico pode ter o cargo alterado."""
    inspetor = criar_funcionario(db.session, cargo=CargoFuncionario.INSPECTOR)

    resposta = client.put(f"/api/funcionarios/{inspetor.id}", json={"cargo": "OUTRO"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["cargo"] == "OUTRO"


def test_excluir_funcionario_retorna_204(client, db):
    """Funcionario sem dependencias e excluido."""
    funcionario = criar_funcionario(db.session)

    resposta = client.delete(f"/api/funcionarios/{funcionario.id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/funcionarios/{funcionario.id}").status_code == 404


def test_excluir_funcionario_com_inspecoes_retorna_409(client, db):
    """Funcionario com inspecoes registradas nao pode ser excluido."""
    session = db.session
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote, inspetor=inspetor)

    resposta = client.delete(f"/api/funcionarios/{inspetor.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_excluir_funcionario_com_embarques_retorna_409(client, db):
    """Funcionario com embarques sob responsabilidade nao pode ser excluido."""
    session = db.session
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)
    criar_embarque(session, responsavel=responsavel)

    resposta = client.delete(f"/api/funcionarios/{responsavel.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_inspecoes_do_funcionario(client, db):
    """O funcionario lista as inspecoes que realizou."""
    session = db.session
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)
    lote = criar_lote(session)
    inspecao = criar_inspecao(session, lote=lote, inspetor=inspetor)

    corpo = client.get(f"/api/funcionarios/{inspetor.id}/inspecoes").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["id"] == inspecao.id
    assert corpo["data"][0]["inspetor_nome"] == inspetor.nome


def test_embarques_do_funcionario(client, db):
    """O funcionario lista os embarques sob sua responsabilidade."""
    session = db.session
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)
    embarque = criar_embarque(session, responsavel=responsavel)

    corpo = client.get(f"/api/funcionarios/{responsavel.id}/embarques").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["id"] == embarque.id


def test_inspecoes_de_funcionario_inexistente_retorna_404(client):
    """Listar inspecoes de funcionario inexistente responde 404."""
    resposta = client.get(f"/api/funcionarios/{ID_INEXISTENTE}/inspecoes")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_servico_funcionario_dispara_regra_de_mudanca_de_cargo(contexto_admin, db):
    """No dominio, mudanca de cargo com historico levanta `BusinessRuleError`."""
    session = db.session
    inspetor = criar_funcionario(session, cargo=CargoFuncionario.INSPECTOR)
    lote = criar_lote(session)
    criar_inspecao(session, lote=lote, inspetor=inspetor)

    with pytest.raises(BusinessRuleError, match="cargo"):
        FuncionarioService.atualizar(inspetor.id, {"cargo": CargoFuncionario.OUTRO})
