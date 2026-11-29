"""Testes do envelope de erro padronizado da API."""

from flask.testing import FlaskClient


def test_rota_inexistente_retorna_404_json(client: FlaskClient):
    """Rota desconhecida responde 404 no envelope padronizado."""
    resposta = client.get("/api/nao-existe")

    assert resposta.status_code == 404
    erro = resposta.get_json()["error"]
    assert erro["code"] == "NOT_FOUND"
    assert erro["message"]


def test_metodo_nao_permitido_retorna_405_json(client: FlaskClient):
    """Metodo HTTP nao suportado responde 405 no envelope padronizado."""
    resposta = client.delete("/api/fazendas")

    assert resposta.status_code == 405
    erro = resposta.get_json()["error"]
    assert erro["code"] == "METHOD_NOT_ALLOWED"
    assert erro["message"]


def test_json_malformado_retorna_400_json(client: FlaskClient):
    """Corpo JSON invalido responde 400 no envelope padronizado."""
    resposta = client.post(
        "/api/fazendas",
        data="{nao-e-json}",
        content_type="application/json",
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BAD_REQUEST"


def test_json_valido_que_nao_e_objeto_retorna_400_validacao(client: FlaskClient):
    """JSON valido fora do formato objeto responde 400 VALIDATION_ERROR."""
    resposta = client.post("/api/fazendas", json=[1, 2, 3])

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "body" in erro["details"]


def test_content_type_invalido_retorna_415(client: FlaskClient):
    """Content-Type diferente de application/json responde 415."""
    resposta = client.post(
        "/api/fazendas",
        data='{"nome": "Fazenda Teste"}',
        content_type="text/plain",
    )

    assert resposta.status_code == 415
    erro = resposta.get_json()["error"]
    assert erro["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_campo_desconhecido_retorna_400_validacao(client: FlaskClient):
    """Campo fora do contrato e recusado com 400."""
    resposta = client.post(
        "/api/fazendas",
        json={
            "nome": "Fazenda Teste",
            "localizacao": "Local",
            "produtor_responsavel": "Produtor",
            "campo_inexistente": "valor",
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "campo_inexistente" in erro["details"]


def test_erro_nao_expoe_detalhe_interno(client: FlaskClient, monkeypatch):
    """Erro inesperado vira 500 generico, sem stack trace na resposta."""
    from app.services import fazenda_service

    def _explodir(*args, **kwargs):
        raise RuntimeError("detalhe sensivel do banco")

    monkeypatch.setattr(fazenda_service.FazendaService, "listar", staticmethod(_explodir))

    resposta = client.get("/api/fazendas")

    assert resposta.status_code == 500
    erro = resposta.get_json()["error"]
    assert erro["code"] == "INTERNAL_SERVER_ERROR"
    assert "detalhe sensivel" not in resposta.get_data(as_text=True)
