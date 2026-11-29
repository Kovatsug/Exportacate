"""Testes de regressao da terceira rodada de revisao independente.

Achados cobertos:
- `PUT` nao pode aceitar campos que seriam silenciosamente ignorados
  (`pedidos` no embarque, `embarque_id`/`lotes` na embalagem, `pedido_id` no
  pagamento);
- nao se registra nova inspecao em lote ja embalado;
- filtro `status_pagamento` dos pedidos usa o mesmo criterio canonico de
  atraso de `/api/pagamentos`;
- dashboard: `pendentes` e o complemento canonico de `atrasados` e `pagos`;
- lote ja embalado nao pode ter a quantidade aumentada nem a origem alterada.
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


def _lote_embalado(client: FlaskClient, db: Session, quantidade: str = "100"):
    """Lote aprovado e embalado (100 kg) em um embarque em preparacao."""
    responsavel = criar_funcionario(db.session())
    lote = criar_lote(db.session(), quantidade_kg=Decimal("1000.00"))
    criar_inspecao(db.session(), lote=lote)
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    embalagem = criar_embalagem(db.session(), embarque=embarque)
    vinculo = client.post(
        f"/api/embalagens/{embalagem.id}/lotes",
        json={"lote_id": lote.id, "quantidade_kg": quantidade},
    )
    assert vinculo.status_code == 200
    return lote, embarque, embalagem


# ---------------------------------------------------------------------------
# Campos aceitos e silenciosamente ignorados
# ---------------------------------------------------------------------------
def test_put_embarque_nao_aceita_pedidos(client: FlaskClient, db: Session):
    """`pedidos` tem sub-recurso proprio: o PUT nao pode ignora-lo."""
    responsavel = criar_funcionario(db.session())
    embarque = criar_embarque(db.session(), responsavel=responsavel)

    resposta = client.put(
        f"/api/embarques/{embarque.id}",
        json={"pedidos": [{"pedido_id": "x", "quantidade_atendida_kg": 1}]},
    )

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "pedidos" in erro["details"]


def test_put_embalagem_nao_aceita_embarque_id_nem_lotes(client: FlaskClient, db: Session):
    """A embalagem nao e transferivel e seus lotes tem sub-recurso proprio."""
    responsavel = criar_funcionario(db.session())
    lote = criar_lote(db.session())
    criar_inspecao(db.session(), lote=lote)
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    outro = criar_embarque(db.session(), responsavel=responsavel)
    embalagem = criar_embalagem(db.session(), embarque=embarque)

    transferida = client.put(f"/api/embalagens/{embalagem.id}", json={"embarque_id": outro.id})
    recomposta = client.put(
        f"/api/embalagens/{embalagem.id}",
        json={"lotes": [{"lote_id": lote.id, "quantidade_kg": 10}]},
    )

    assert transferida.status_code == 400
    assert "embarque_id" in transferida.get_json()["error"]["details"]
    assert recomposta.status_code == 400
    assert "lotes" in recomposta.get_json()["error"]["details"]


def test_put_pagamento_nao_aceita_pedido_id(client: FlaskClient, db: Session):
    """O pagamento nao pode ser transferido para outro pedido."""
    pagamento = criar_pagamento(db.session(), status=StatusPagamento.PENDENTE)
    outro_pedido = criar_pedido(db.session())

    resposta = client.put(f"/api/pagamentos/{pagamento.id}", json={"pedido_id": outro_pedido.id})

    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "VALIDATION_ERROR"
    assert "pedido_id" in erro["details"]


# ---------------------------------------------------------------------------
# Inspecao de lote ja embalado
# ---------------------------------------------------------------------------
def test_nao_registra_nova_inspecao_em_lote_embalado(client: FlaskClient, db: Session):
    """Uma nova inspecao reescreveria o historico de qualidade da carga."""
    lote, _, _ = _lote_embalado(client, db)
    inspetor = criar_funcionario(db.session())

    resposta = client.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 9 - Fraudado",
            "percentual_defeitos": 50,
            "resultado": "APROVADO",
            "data_inspecao": date.today().isoformat(),
        },
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "lote_id" in erro["details"]


# ---------------------------------------------------------------------------
# Filtro canonico de atraso
# ---------------------------------------------------------------------------
def test_filtro_de_pedidos_usa_o_criterio_canonico_de_atraso(client: FlaskClient, db: Session):
    """`status_pagamento` dos pedidos usa o mesmo criterio de `/api/pagamentos`."""
    cliente = criar_cliente(db.session())
    vencido = criar_pedido(db.session(), cliente=cliente)
    em_dia = criar_pedido(db.session(), cliente=cliente)
    criar_pagamento(
        db.session(),
        pedido=vencido,
        status=StatusPagamento.PENDENTE,
        data_vencimento=date.today() - timedelta(days=5),
    )
    criar_pagamento(
        db.session(),
        pedido=em_dia,
        status=StatusPagamento.PENDENTE,
        data_vencimento=date.today() + timedelta(days=5),
    )

    atrasados = client.get("/api/pedidos?status_pagamento=ATRASADO").get_json()
    pendentes = client.get("/api/pedidos?status_pagamento=PENDENTE").get_json()

    ids_atrasados = {item["id"] for item in atrasados["data"]}
    ids_pendentes = {item["id"] for item in pendentes["data"]}
    assert ids_atrasados == {vencido.id}
    assert ids_pendentes == {em_dia.id}
    assert atrasados["data"][0]["pagamento"]["atrasado"] is True


def test_dashboard_pendentes_e_complemento_de_atrasados_e_pagos(client: FlaskClient, db: Session):
    """`total = pendentes + atrasados + pagos` (criterio canonico)."""
    cliente = criar_cliente(db.session())
    pedido = criar_pedido(db.session(), cliente=cliente)
    criar_pagamento(
        db.session(),
        pedido=pedido,
        status=StatusPagamento.PENDENTE,
        data_vencimento=date.today() - timedelta(days=3),
    )

    resumo = client.get("/api/dashboard/resumo").get_json()["data"]["pagamentos"]
    detalhe = client.get("/api/dashboard/pagamentos").get_json()["data"]["contagem"]

    for bloco in (resumo, detalhe):
        assert bloco["total"] == bloco["pendentes"] + bloco["atrasados"] + bloco["pagos"]
        assert bloco["atrasados"] == 1
        assert bloco["pendentes"] == 0


# ---------------------------------------------------------------------------
# Lote ja embalado
# ---------------------------------------------------------------------------
def test_lote_embalado_nao_pode_aumentar_a_quantidade(client: FlaskClient, db: Session):
    """Aumentar a quantidade criaria disponibilidade fantasma."""
    lote, _, _ = _lote_embalado(client, db)

    resposta = client.put(f"/api/lotes/{lote.id}", json={"quantidade_kg": "5000.00"})

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "quantidade_kg" in erro["details"]


def test_lote_embalado_nao_pode_mudar_a_origem(client: FlaskClient, db: Session):
    """Pomar, data de colheita e variedade sao historico da carga embalada."""
    lote, _, _ = _lote_embalado(client, db)

    resposta = client.put(
        f"/api/lotes/{lote.id}",
        json={"data_colheita": (date.today() - timedelta(days=60)).isoformat()},
    )

    assert resposta.status_code == 422
    erro = resposta.get_json()["error"]
    assert erro["code"] == "BUSINESS_RULE_ERROR"
    assert "data_colheita" in erro["details"]


def test_lote_embalado_pode_reduzir_ate_o_embalado(client: FlaskClient, db: Session):
    """Corrigir a quantidade colhida para o valor embalado continua valido."""
    lote, _, _ = _lote_embalado(client, db, quantidade="400")

    resposta = client.put(f"/api/lotes/{lote.id}", json={"quantidade_kg": "400.00"})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["quantidade_kg"] == 400.0


def test_embarque_despachado_bloqueia_vinculo_de_pedido_e_pedido_com_pagamento(
    client: FlaskClient, db: Session
):
    """Sanidade: a guarda de carga despachada cobre o vinculo de pedidos."""
    cliente = criar_cliente(db.session())
    pedido = criar_pedido(db.session(), cliente=cliente, quantidade_solicitada_kg=Decimal("100"))
    responsavel = criar_funcionario(db.session())
    embarque = criar_embarque(db.session(), responsavel=responsavel)
    criar_embalagem(db.session(), embarque=embarque, peso_total_kg=Decimal("500.00"))

    embarque.status = StatusEmbarque.EM_TRANSITO
    db.session.commit()

    resposta = client.post(
        f"/api/embarques/{embarque.id}/pedidos",
        json={"pedido_id": pedido.id, "quantidade_atendida_kg": 50},
    )

    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"
