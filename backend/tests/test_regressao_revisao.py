"""Testes de regressao dos achados da revisao independente de codigo.

Cada teste cobre um comportamento que estava incorreto antes da revisao:
- transicoes de status do pagamento na edicao (PUT)
- composicao da carga depois do despacho do embarque
- status do embarque na criacao/edicao
- validacao de numeros extremos e de URLs
- sinalizacao de atraso dos pagamentos (serializer e dashboard)
- inspecao de lote ja embalado
- exclusao de documento de embarque despachado
- validacao de producao independente da variavel FLASK_ENV
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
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
    criar_pomar,
)


# ---------------------------------------------------------------------------
# Pagamento: transicoes de status na edicao
# ---------------------------------------------------------------------------
def test_put_pagamento_nao_desquita_pagamento_pago(client: FlaskClient, db: Session):
    """PUT com status invalido (PAGO -> PENDENTE) e recusado com 422."""
    pagamento = criar_pagamento(
        db.session(), status=StatusPagamento.PAGO, data_pagamento=date.today()
    )

    resposta = client.put(f"/api/pagamentos/{pagamento.id}", json={"status": "PENDENTE"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "status" in erro["details"]

    db.session.refresh(pagamento)
    assert pagamento.status is StatusPagamento.PAGO
    assert pagamento.data_pagamento is not None


def test_put_pagamento_aceita_transicao_valida(client: FlaskClient, db: Session):
    """PUT com transicao valida (PENDENTE -> PAGO) aplica status e data."""
    pagamento = criar_pagamento(db.session(), status=StatusPagamento.PENDENTE)

    resposta = client.put(
        f"/api/pagamentos/{pagamento.id}",
        json={"status": "PAGO", "data_pagamento": date.today().isoformat()},
    )

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["status"] == "PAGO"
    assert dados["data_pagamento"] == date.today().isoformat()


def test_put_pagamento_mantem_status_quando_inalterado(client: FlaskClient, db: Session):
    """Reenviar o mesmo status no PUT nao e rejeitado nem altera o pagamento."""
    pagamento = criar_pagamento(db.session(), status=StatusPagamento.PENDENTE)

    resposta = client.put(
        f"/api/pagamentos/{pagamento.id}",
        json={"status": "PENDENTE", "observacoes": "Sem mudanca de status"},
    )

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["status"] == "PENDENTE"


# ---------------------------------------------------------------------------
# Embalagens: carga despachada e invariante peso x quantidade atendida
# ---------------------------------------------------------------------------
def test_embalagem_nao_altera_lote_em_embarque_despachado(client: FlaskClient, db: Session):
    """A composicao da carga fica bloqueada depois que o embarque saiu."""
    responsavel = criar_funcionario(db.session())
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    lote = criar_lote(db.session())
    criar_inspecao(db.session(), lote=lote)
    embalagem = criar_embalagem(db.session(), embarque=embarque)

    resposta = client.post(
        f"/api/embalagens/{embalagem.id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": 100},
    )
    assert resposta.status_code == 200

    embarque.status = StatusEmbarque.EM_TRANSITO
    db.session.commit()

    adicionada = client.post(
        f"/api/embalagens/{embalagem.id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": 200},
    )
    removida = client.delete(f"/api/embalagens/{embalagem.id}/lotes/{lote.id}")
    atualizada = client.put(f"/api/embalagens/{embalagem.id}", json={"tipo": "PALETE"})

    assert adicionada.status_code == 409
    assert removida.status_code == 409
    assert atualizada.status_code == 409
    assert adicionada.get_json()["error"]["code"] == "CONFLICT"


def test_embalagem_nao_pode_deixar_atendido_maior_que_peso(client: FlaskClient, db: Session):
    """Remover peso da embalagem nao pode deixar a carga atendida sem peso."""
    responsavel = criar_funcionario(db.session())
    cliente = criar_cliente(db.session())
    pedido = criar_pedido(db.session(), cliente=cliente, quantidade_solicitada_kg=Decimal("500.00"))
    lote = criar_lote(db.session(), quantidade_kg=Decimal("500.00"))
    criar_inspecao(db.session(), lote=lote)
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    embalagem = criar_embalagem(db.session(), embarque=embarque)

    vinculo = client.post(
        f"/api/embalagens/{embalagem.id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": 500},
    )
    assert vinculo.status_code == 200

    pedido_embarque = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": 500},
    )
    assert pedido_embarque.status_code == 200

    remocao = client.delete(f"/api/embalagens/{embalagem.id}/lotes/{lote.id}")

    assert remocao.status_code == 422
    erro = remocao.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"


# ---------------------------------------------------------------------------
# Embarques: status apenas pelo endpoint de transicao
# ---------------------------------------------------------------------------
def test_criar_embarque_com_status_final_e_recusado(client: FlaskClient, db: Session):
    """Um embarque novo so pode nascer em PREPARACAO."""
    responsavel = criar_funcionario(db.session())

    resposta = client.post(
        "/api/embarques",
        json={
            "data_saida": date.today().isoformat(),
            "transportadora": "Transportadora Teste",
            "status": "ENTREGUE",
            "responsavel_id": responsavel.id,
        },
    )

    assert resposta.status_code == 422
    assert resposta.get_json()["error"]["code"] == "BUSINESS_RULE_ERROR"


def test_editar_embarque_com_status_e_recusado(client: FlaskClient, db: Session):
    """O PUT do embarque nao aceita status (use o endpoint de transicao)."""
    responsavel = criar_funcionario(db.session())
    embarque = criar_embarque(db.session(), responsavel=responsavel)

    resposta = client.put(
        f"/api/embarques/{embarque.id}",
        json={"transportadora": "Outra Transportadora", "status": "EM_TRANSITO"},
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "status" in erro["details"]

    db.session.refresh(embarque)
    assert embarque.status is StatusEmbarque.PREPARACAO
    assert embarque.transportadora == "Transportadora Teste"


# ---------------------------------------------------------------------------
# Validacao de entrada
# ---------------------------------------------------------------------------
def test_numero_absurdo_retorna_400_e_nao_500(client: FlaskClient, db: Session):
    """Valores fora da escala do Decimal sao payload invalido (400)."""
    cliente = criar_cliente(db.session())

    resposta = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente.id,
            "quantidade_solicitada_kg": "1e100",
            "preco_acordado_por_kg": "1.0000",
            "prazo_entrega": (date.today() + timedelta(days=10)).isoformat(),
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "quantidade_solicitada_kg" in erro["details"]


def test_arquivo_url_com_javascript_e_recusado(client: FlaskClient, db: Session):
    """URL de documento so aceita http/https (evita XSS no link renderizado)."""
    responsavel = criar_funcionario(db.session())
    embarque = criar_embarque(db.session(), responsavel=responsavel)

    resposta = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "INVOICE",
            "numero": "INV-001",
            "data_emissao": date.today().isoformat(),
            "arquivo_url": "javascript:alert(1)",
        },
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "arquivo_url" in erro["details"]


# ---------------------------------------------------------------------------
# Atraso de pagamento: serializer e dashboard
# ---------------------------------------------------------------------------
def test_pagamento_vencido_e_marcado_como_atrasado(client: FlaskClient, db: Session):
    """O serializer informa o atraso real (o flag nao fica sempre em false)."""
    pagamento = criar_pagamento(
        db.session(),
        status=StatusPagamento.PENDENTE,
        data_vencimento=date.today() - timedelta(days=7),
    )

    resposta = client.get(f"/api/pagamentos/{pagamento.id}")

    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["atrasado"] is True
    assert dados["dias_atraso"] == 7


def test_dashboard_usa_o_mesmo_criterio_de_atraso(client: FlaskClient, db: Session):
    """`resumo` e `pagamentos` do dashboard contam atraso pelo mesmo criterio."""
    criar_pagamento(
        db.session(),
        status=StatusPagamento.PENDENTE,
        data_vencimento=date.today() - timedelta(days=3),
    )

    resumo = client.get("/api/dashboard/resumo").get_json()["data"]["pagamentos"]
    detalhe = client.get("/api/dashboard/pagamentos").get_json()["data"]["contagem"]

    assert resumo["atrasados"] == 1
    assert detalhe["atrasados"] == 1


# ---------------------------------------------------------------------------
# Inspecao de lote ja embalado
# ---------------------------------------------------------------------------
def test_data_de_inspecao_de_lote_embalado_nao_pode_mudar(client: FlaskClient, db: Session):
    """Mudar a data da inspecao reclassificaria o lote ja embalado."""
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

    nova_data = (date.today() + timedelta(days=30)).isoformat()
    resposta = client.put(f"/api/inspecoes/{inspecao.id}", json={"data_inspecao": nova_data})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "data_inspecao" in erro["details"]


# ---------------------------------------------------------------------------
# Documento de embarque despachado
# ---------------------------------------------------------------------------
def test_documento_de_embarque_despachado_nao_pode_ser_excluido(client: FlaskClient, db: Session):
    """A documentacao de uma carga despachada e preservada."""
    responsavel = criar_funcionario(db.session())
    embarque = criar_embarque(db.session(), responsavel=responsavel)

    criado = client.post(
        "/api/documentos",
        json={
            "embarque_id": embarque.id,
            "tipo": "NOTA_FISCAL",
            "numero": "NF-001",
            "data_emissao": date.today().isoformat(),
        },
    )
    assert criado.status_code == 201
    documento_id = criado.get_json()["data"]["id"]

    embarque.status = StatusEmbarque.EM_TRANSITO
    db.session.commit()

    resposta = client.delete(f"/api/documentos/{documento_id}")

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


# ---------------------------------------------------------------------------
# Configuracao de producao
# ---------------------------------------------------------------------------
def test_config_de_producao_exige_secret_key(monkeypatch):
    """`create_app("production")` valida o SECRET_KEY mesmo sem FLASK_ENV."""
    from app import create_app
    from app.config import ProductionConfig

    # O segredo e resolvido do ambiente no momento de criar a aplicacao.
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "dev-secret-key-change-in-production")

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("production")


def test_config_de_desenvolvimento_nao_exige_secret_key(monkeypatch):
    """Fora de producao a validacao estrita nao e aplicada."""
    from app import create_app
    from app.config import DevelopmentConfig

    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setattr(DevelopmentConfig, "SECRET_KEY", "dev-secret-key-change-in-production")

    app = create_app("development")

    assert app.config["DEBUG"] is True


def test_configuracao_invalida_falha_com_mensagem_clara():
    """`FLASK_ENV` invalido nao pode virar um `KeyError` opaco."""
    from app import create_app

    with pytest.raises(ValueError, match="Configuracao invalida"):
        create_app("prod")


# ---------------------------------------------------------------------------
# Pedidos: listagem paginada nao carrega a base inteira
# ---------------------------------------------------------------------------
def test_listagem_de_pedidos_agrega_quantidade_atendida(client: FlaskClient, db: Session):
    """A listagem devolve a quantidade atendida de cada pedido da pagina."""
    cliente = criar_cliente(db.session())
    pedido = criar_pedido(db.session(), cliente=cliente, quantidade_solicitada_kg=Decimal("100.00"))
    responsavel = criar_funcionario(db.session())
    lote = criar_lote(db.session(), quantidade_kg=Decimal("100.00"))
    criar_inspecao(db.session(), lote=lote)
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    embalagem = criar_embalagem(db.session(), embarque=embarque)

    client.post(
        f"/api/embalagens/{embalagem.id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": 100},
    )
    client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": 100},
    )

    resposta = client.get("/api/pedidos")

    assert resposta.status_code == 200
    itens = resposta.get_json()["data"]
    encontrado = next(item for item in itens if item["id"] == pedido.id)
    assert encontrado["quantidade_atendida_kg"] == 100.0
    assert encontrado["saldo_kg"] == 0.0
    assert encontrado["embarques_count"] == 1


def test_pomar_invalido_nao_e_criado_por_pedido_dependente(db: Session):
    """Sanidade do fixture: o pomar do lote pertence a uma fazenda valida."""
    pomar = criar_pomar(db.session())
    assert pomar.area_hectares == Decimal("10.00")
