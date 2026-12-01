"""Testes de API de Cliente Importador e Pedido."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.exceptions import BusinessRuleError
from app.models.enums import CargoFuncionario, StatusPagamento
from app.services.pedido_service import PedidoService
from tests.factories import (
    criar_cliente,
    criar_embalagem,
    criar_embarque,
    criar_funcionario,
    criar_pagamento,
    criar_pedido,
)

ID_INEXISTENTE = "00000000-0000-0000-0000-000000000000"


def _embarque_com_peso(client, db, peso="500.00"):
    """Cria um embarque com uma embalagem de peso informado."""
    session = db.session
    responsavel = criar_funcionario(session, cargo=CargoFuncionario.RESPONSAVEL_EMBARQUE)
    embarque = criar_embarque(session, responsavel=responsavel)
    criar_embalagem(session, embarque=embarque, peso_total_kg=Decimal(peso))
    return embarque


# ----------------------------------------------------------------------
# Cliente importador
# ----------------------------------------------------------------------
def test_criar_cliente_retorna_201(client):
    """Cliente valido e criado."""
    resposta = client.post(
        "/api/clientes",
        json={
            "nome": "Importadora Aurora",
            "pais": "Estados Unidos",
            "contato_nome": "Maria Souza",
            "contato_email": "maria@aurora.com",
            "contato_telefone": "+1 555 0100",
            "endereco": "123 Export Street",
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["nome"] == "Importadora Aurora"
    assert dados["pais"] == "Estados Unidos"
    assert dados["contato_email"] == "maria@aurora.com"
    assert dados["pedidos_count"] == 0


def test_criar_cliente_sem_nome_retorna_400(client):
    """Campo obrigatorio ausente e erro de validacao."""
    resposta = client.post("/api/clientes", json={"pais": "Estados Unidos"})

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "nome" in erro["details"]


def test_criar_cliente_com_email_invalido_retorna_400(client):
    """E-mail fora do formato aceito e erro de validacao."""
    resposta = client.post(
        "/api/clientes",
        json={
            "nome": "Importadora Sem Email",
            "pais": "Holanda",
            "contato_email": "email-invalido",
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "contato_email" in erro["details"]


def test_criar_cliente_com_nome_duplicado_retorna_409(client, db):
    """Nome de cliente e unico."""
    criar_cliente(db.session, nome="Importadora Repetida")

    resposta = client.post(
        "/api/clientes",
        json={"nome": "Importadora Repetida", "pais": "Estados Unidos"},
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_listar_clientes_retorna_meta_de_paginacao(client, db):
    """A listagem de clientes devolve `meta` de paginacao."""
    session = db.session
    for indice in range(3):
        criar_cliente(session, nome=f"Importadora {indice}")

    corpo = client.get("/api/clientes?page=1&per_page=2").get_json()

    assert len(corpo["data"]) == 2
    assert corpo["meta"] == {"page": 1, "per_page": 2, "total": 3, "total_pages": 2}


def test_listar_clientes_com_filtro_pais(client, db):
    """O filtro por pais restringe a listagem."""
    session = db.session
    criar_cliente(session, nome="Cliente USA", pais="Estados Unidos")
    criar_cliente(session, nome="Cliente NL", pais="Holanda")

    corpo = client.get("/api/clientes?pais=Holanda").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["nome"] == "Cliente NL"


def test_obter_cliente_inexistente_retorna_404(client):
    """Cliente inexistente responde 404."""
    resposta = client.get(f"/api/clientes/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_cliente_retorna_pedidos_count(client, db):
    """O detalhe do cliente conta os pedidos vinculados."""
    session = db.session
    cliente = criar_cliente(session)
    criar_pedido(session, cliente=cliente)
    criar_pedido(session, cliente=cliente)

    dados = client.get(f"/api/clientes/{cliente.id}").get_json()["data"]

    assert dados["pedidos_count"] == 2


def test_atualizar_cliente_retorna_200(client, db):
    """A atualizacao aplica somente os campos enviados."""
    cliente = criar_cliente(db.session, nome="Nome Antigo")

    resposta = client.put(f"/api/clientes/{cliente.id}", json={"nome": "Nome Novo"})

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["nome"] == "Nome Novo"
    assert dados["pais"] == cliente.pais


def test_atualizar_cliente_inexistente_retorna_404(client):
    """Atualizar cliente inexistente responde 404."""
    resposta = client.put(f"/api/clientes/{ID_INEXISTENTE}", json={"nome": "X"})

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_excluir_cliente_retorna_204(client, db):
    """Cliente sem pedidos e excluido."""
    cliente = criar_cliente(db.session)

    resposta = client.delete(f"/api/clientes/{cliente.id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/clientes/{cliente.id}").status_code == 404


def test_excluir_cliente_com_pedidos_retorna_409(client, db):
    """Cliente com pedidos vinculados nao pode ser excluido."""
    session = db.session
    cliente = criar_cliente(session)
    criar_pedido(session, cliente=cliente)

    resposta = client.delete(f"/api/clientes/{cliente.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_listar_pedidos_do_cliente(client, db):
    """O cliente lista apenas os proprios pedidos."""
    session = db.session
    cliente = criar_cliente(session)
    pedido = criar_pedido(session, cliente=cliente)
    criar_pedido(session)

    corpo = client.get(f"/api/clientes/{cliente.id}/pedidos").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["id"] == pedido.id


# ----------------------------------------------------------------------
# Pedido
# ----------------------------------------------------------------------
def test_criar_pedido_retorna_201(client, db):
    """Pedido valido e criado com o valor total calculado."""
    cliente = criar_cliente(db.session)

    resposta = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente.id,
            "quantidade_solicitada_kg": "1000.00",
            "preco_acordado_por_kg": "3.5000",
            "prazo_entrega": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 201
    dados = resposta.get_json()["data"]
    assert dados["cliente_id"] == cliente.id
    assert dados["quantidade_solicitada_kg"] == 1000.0
    assert dados["preco_acordado_por_kg"] == 3.5
    assert dados["valor_total"] == 3500.0
    assert dados["saldo_kg"] == 1000.0
    assert dados["quantidade_atendida_kg"] == 0.0


def test_criar_pedido_sem_cliente_retorna_400(client):
    """Campo obrigatorio ausente e erro de validacao."""
    resposta = client.post(
        "/api/pedidos",
        json={
            "quantidade_solicitada_kg": "1000.00",
            "preco_acordado_por_kg": "3.5000",
            "prazo_entrega": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "cliente_id" in erro["details"]


def test_criar_pedido_com_quantidade_negativa_retorna_400(client, db):
    """Quantidade negativa esta fora do intervalo aceito."""
    cliente = criar_cliente(db.session)

    resposta = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente.id,
            "quantidade_solicitada_kg": "-100.00",
            "preco_acordado_por_kg": "3.5000",
            "prazo_entrega": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_pedido_com_preco_negativo_retorna_400(client, db):
    """Preco negativo esta fora do intervalo aceito."""
    cliente = criar_cliente(db.session)

    resposta = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente.id,
            "quantidade_solicitada_kg": "1000.00",
            "preco_acordado_por_kg": "-3.5000",
            "prazo_entrega": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_criar_pedido_com_prazo_no_passado_retorna_422(client, db):
    """Prazo de entrega anterior a hoje viola regra de negocio."""
    cliente = criar_cliente(db.session)

    resposta = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente.id,
            "quantidade_solicitada_kg": "1000.00",
            "preco_acordado_por_kg": "3.5000",
            "prazo_entrega": (date.today() - timedelta(days=1)).isoformat(),
        },
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "prazo_entrega" in erro["details"]


def test_criar_pedido_com_prazo_hoje_e_aceito(client, db):
    """Prazo igual a hoje e o caso limite valido."""
    cliente = criar_cliente(db.session)

    resposta = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente.id,
            "quantidade_solicitada_kg": "1000.00",
            "preco_acordado_por_kg": "3.5000",
            "prazo_entrega": date.today().isoformat(),
        },
    )

    assert resposta.status_code == 201


def test_criar_pedido_com_cliente_inexistente_retorna_404(client):
    """Pedido de cliente inexistente responde 404."""
    resposta = client.post(
        "/api/pedidos",
        json={
            "cliente_id": ID_INEXISTENTE,
            "quantidade_solicitada_kg": "1000.00",
            "preco_acordado_por_kg": "3.5000",
            "prazo_entrega": (date.today() + timedelta(days=30)).isoformat(),
        },
    )

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_criar_pedido_com_campo_desconhecido_retorna_400(client, db):
    """Campo desconhecido e rejeitado pelo `reject_unknown`."""
    cliente = criar_cliente(db.session)

    resposta = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente.id,
            "quantidade_solicitada_kg": "1000.00",
            "preco_acordado_por_kg": "3.5000",
            "prazo_entrega": (date.today() + timedelta(days=30)).isoformat(),
            "extra": 1,
        },
    )

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_listar_pedidos_com_filtro_cliente_id(client, db):
    """O filtro por cliente restringe a listagem."""
    session = db.session
    cliente = criar_cliente(session)
    pedido = criar_pedido(session, cliente=cliente)
    criar_pedido(session)

    corpo = client.get(f"/api/pedidos?cliente_id={cliente.id}").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["id"] == pedido.id


def test_listar_pedidos_sem_pagamento_conta_como_pendente(client, db):
    """Pedido sem pagamento aparece no filtro PENDENTE."""
    session = db.session
    pedido = criar_pedido(session)

    corpo = client.get("/api/pedidos?status_pagamento=PENDENTE").get_json()

    assert [item["id"] for item in corpo["data"]] == [pedido.id]


def test_listar_pedidos_com_filtro_status_pagamento(client, db):
    """O filtro por status de pagamento usa o pagamento do pedido."""
    session = db.session
    pedido_pago = criar_pedido(session)
    criar_pagamento(
        session, pedido=pedido_pago, status=StatusPagamento.PAGO, data_pagamento=date.today()
    )
    pedido_pendente = criar_pedido(session)
    criar_pagamento(session, pedido=pedido_pendente, status=StatusPagamento.PENDENTE)

    pagos = client.get("/api/pedidos?status_pagamento=PAGO").get_json()
    pendentes = client.get("/api/pedidos?status_pagamento=PENDENTE").get_json()

    assert [item["id"] for item in pagos["data"]] == [pedido_pago.id]
    assert [item["id"] for item in pendentes["data"]] == [pedido_pendente.id]


def test_listar_pedidos_com_status_pagamento_invalido_retorna_400(client):
    """Status de pagamento invalido no filtro deve ser erro de validacao."""
    resposta = client.get("/api/pedidos?status_pagamento=QUALQUER")

    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_obter_pedido_inexistente_retorna_404(client):
    """Pedido inexistente responde 404."""
    resposta = client.get(f"/api/pedidos/{ID_INEXISTENTE}")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_obter_pedido_retorna_valor_total_saldo_e_atendido(client, db):
    """O detalhe traz valor total, saldo e quantidade ja atendida."""
    session = db.session
    pedido = criar_pedido(
        session,
        quantidade_solicitada_kg=Decimal("1000.00"),
        preco_acordado_por_kg=Decimal("3.5000"),
    )
    embarque = _embarque_com_peso(client, db, peso="500.00")
    resposta = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "500.00"},
    )
    assert resposta.status_code == 200

    dados = client.get(f"/api/pedidos/{pedido.id}").get_json()["data"]

    assert dados["valor_total"] == 3500.0
    assert dados["quantidade_atendida_kg"] == 500.0
    assert dados["saldo_kg"] == 500.0


def test_atualizar_pedido_retorna_200(client, db):
    """A atualizacao do pedido aplica os campos enviados."""
    pedido = criar_pedido(db.session, quantidade_solicitada_kg=Decimal("1000.00"))

    resposta = client.put(
        f"/api/pedidos/{pedido.id}",
        json={"quantidade_solicitada_kg": "1500.00", "preco_acordado_por_kg": "4.0000"},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["quantidade_solicitada_kg"] == 1500.0
    assert dados["valor_total"] == 6000.0


def test_atualizar_pedido_abaixo_do_ja_atendido_retorna_422(client, db):
    """Nao se pode reduzir a quantidade abaixo do ja atendido."""
    session = db.session
    pedido = criar_pedido(session, quantidade_solicitada_kg=Decimal("1000.00"))
    embarque = _embarque_com_peso(client, db, peso="500.00")
    client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "500.00"},
    )

    resposta = client.put(
        f"/api/pedidos/{pedido.id}",
        json={"quantidade_solicitada_kg": "499.99"},
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "quantidade_solicitada_kg" in erro["details"]


def test_atualizar_pedido_para_o_valor_ja_atendido_e_aceito(client, db):
    """Reduzir a quantidade ate o valor atendido e o caso limite valido."""
    session = db.session
    pedido = criar_pedido(session, quantidade_solicitada_kg=Decimal("1000.00"))
    embarque = _embarque_com_peso(client, db, peso="500.00")
    client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "500.00"},
    )

    resposta = client.put(
        f"/api/pedidos/{pedido.id}",
        json={"quantidade_solicitada_kg": "500.00"},
    )

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["saldo_kg"] == 0.0


def test_excluir_pedido_retorna_204(client, db):
    """Pedido sem dependencias e excluido."""
    pedido = criar_pedido(db.session)

    resposta = client.delete(f"/api/pedidos/{pedido.id}")

    assert resposta.status_code == 204
    assert client.get(f"/api/pedidos/{pedido.id}").status_code == 404


def test_excluir_pedido_com_pagamento_retorna_409(client, db):
    """Pedido com pagamento vinculado nao pode ser excluido."""
    session = db.session
    pedido = criar_pedido(session)
    criar_pagamento(session, pedido=pedido)

    resposta = client.delete(f"/api/pedidos/{pedido.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_excluir_pedido_com_embarque_retorna_409(client, db):
    """Pedido atendido por embarque nao pode ser excluido."""
    session = db.session
    pedido = criar_pedido(session)
    embarque = _embarque_com_peso(client, db, peso="500.00")
    client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "100.00"},
    )

    resposta = client.delete(f"/api/pedidos/{pedido.id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_pagamento_do_pedido_inexistente_retorna_404(client, db):
    """Pedido sem pagamento responde 404 no endpoint de pagamento."""
    pedido = criar_pedido(db.session)

    resposta = client.get(f"/api/pedidos/{pedido.id}/pagamento")

    assert resposta.status_code == 404
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_pagamento_do_pedido_retorna_o_pagamento(client, db):
    """O endpoint devolve o pagamento do pedido."""
    session = db.session
    pedido = criar_pedido(session)
    pagamento = criar_pagamento(session, pedido=pedido)

    dados = client.get(f"/api/pedidos/{pedido.id}/pagamento").get_json()["data"]

    assert dados["id"] == pagamento.id
    assert dados["status"] == "PENDENTE"


def test_embarques_do_pedido(client, db):
    """O pedido lista os embarques que o atendem."""
    session = db.session
    pedido = criar_pedido(session)
    embarque = _embarque_com_peso(client, db, peso="500.00")
    client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": "200.00"},
    )

    corpo = client.get(f"/api/pedidos/{pedido.id}/embarques").get_json()

    assert len(corpo["data"]) == 1
    assert corpo["data"][0]["id"] == embarque.id
    assert corpo["data"][0]["quantidade_atendida_kg"] == 200.0


def test_servico_pedido_dispara_regra_de_prazo(contexto_admin, db):
    """No dominio, prazo no passado levanta `BusinessRuleError`."""
    cliente = criar_cliente(db.session)

    with pytest.raises(BusinessRuleError, match="prazo de entrega"):
        PedidoService.criar(
            {
                "cliente_id": cliente.id,
                "quantidade_solicitada_kg": Decimal("1000.00"),
                "preco_acordado_por_kg": Decimal("3.5000"),
                "prazo_entrega": date.today() - timedelta(days=1),
            }
        )
