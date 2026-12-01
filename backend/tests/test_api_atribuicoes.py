"""Testes das atribuicoes de inspecao (`/api/atribuicoes`).

Cobre o ciclo de vida da tarefa (criar, concluir, cancelar), o controle de
acesso por papel e a listagem de responsaveis elegiveis.

Lembretes da matriz de RBAC:

- `ADMIN_ORGANIZACAO` e `GERENTE` tem alcance total de fazendas e as
  permissoes de producao (inclui `inspecoes:atribuir`);
- `FUNCIONARIO` so tem leitura da organizacao: o acesso a producao vem do
  **vinculo de fazenda** (INSPETOR, OPERADOR, GERENTE_FAZENDA);
- `INSPETOR` registra inspecoes e conclui atribuicoes, mas nao atribui.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select, text

from app.models import InspecaoAtribuicao
from tests.factories import (
    SENHA_TESTE,
    criar_fazenda,
    criar_inspecao,
    criar_lote,
    criar_pomar,
    criar_usuario,
    vincular_fazenda,
    vincular_organizacao,
)


@pytest.fixture(autouse=True)
def catalogo_de_papeis(db):
    """Catalogo de papeis do RBAC (dado de referencia, como no banco migrado)."""
    from app.services.usuario_service import UsuarioService

    UsuarioService.sincronizar_catalogo_papeis()
    return db


def _login(app, usuario, organizacao):
    """Cliente HTTP autenticado no tenant informado."""
    cliente = app.test_client()
    resposta = cliente.post(
        "/api/auth/login",
        json={"email": usuario.email, "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 201, resposta.get_data(as_text=True)
    token = resposta.get_json()["data"]["token"]
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
    return cliente


def _inspetor(session, organizacao, fazenda, email):
    """Funcionario com vinculo de organizacao (FUNCIONARIO) e de fazenda (INSPETOR)."""
    usuario = criar_usuario(session, email=email)
    vincular_organizacao(session, usuario, organizacao, "FUNCIONARIO")
    vincular_fazenda(session, usuario, fazenda, "INSPETOR")
    return usuario


# ---------------------------------------------------------------------------
# Ciclo de vida
# ---------------------------------------------------------------------------


def test_criar_atribuicao(client, db, organizacao):
    """A atribuicao nasce pendente, com o responsavel informado."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")

    resposta = client.post(
        "/api/atribuicoes",
        json={
            "lote_id": lote.id,
            "responsavel_id": responsavel.id,
            "prazo": "2026-12-01",
            "observacoes": "Conferir caliber e maturacao.",
        },
    )
    assert resposta.status_code == 201, resposta.get_data(as_text=True)
    dados = resposta.get_json()["data"]
    assert dados["status"] == "PENDENTE"
    assert dados["lote_id"] == lote.id
    assert dados["responsavel_id"] == responsavel.id
    assert dados["responsavel_nome"] == responsavel.nome
    assert dados["prazo"] == "2026-12-01"


def test_criar_atribuicao_exige_campos(client, db, organizacao):
    """`lote_id` e `responsavel_id` sao obrigatorios (um erro por vez)."""
    sem_lote = client.post("/api/atribuicoes", json={})
    assert sem_lote.status_code == 400
    assert "lote_id" in sem_lote.get_json()["error"]["details"]

    lote = criar_lote(db.session, criar_pomar(db.session, criar_fazenda(db.session, organizacao)))
    sem_responsavel = client.post("/api/atribuicoes", json={"lote_id": lote.id})
    assert sem_responsavel.status_code == 400
    assert "responsavel_id" in sem_responsavel.get_json()["error"]["details"]


def test_atribuicao_duplicada_e_conflicto(client, db, organizacao):
    """Nao se atribui o mesmo lote duas vezes ao mesmo responsavel."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")
    payload = {"lote_id": lote.id, "responsavel_id": responsavel.id}

    assert client.post("/api/atribuicoes", json=payload).status_code == 201
    assert client.post("/api/atribuicoes", json=payload).status_code == 409


def test_concluir_atribuicao(client, db, organizacao):
    """Concluir marca a tarefa como concluida."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")
    criacao = client.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    ).get_json()["data"]

    resposta = client.post(f"/api/atribuicoes/{criacao['id']}/concluir", json={})
    assert resposta.status_code == 200, resposta.get_data(as_text=True)
    assert resposta.get_json()["data"]["status"] == "CONCLUIDA"

    # Ja concluida: nao conclui de novo.
    assert client.post(f"/api/atribuicoes/{criacao['id']}/concluir", json={}).status_code == 409


def test_concluir_vincula_inspecao(client, db, organizacao):
    """A inspecao registrada pode ser vinculada a atribuicao do mesmo lote."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")
    criacao = client.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    ).get_json()["data"]
    inspecao = criar_inspecao(db.session, lote)

    resposta = client.post(
        f"/api/atribuicoes/{criacao['id']}/concluir", json={"inspecao_id": inspecao.id}
    )
    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["inspecao_id"] == inspecao.id


def test_concluir_rejeita_inspecao_de_outro_lote(client, db, organizacao):
    """A inspecao informada precisa pertencer ao mesmo lote da atribuicao."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    outro_lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")
    criacao = client.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    ).get_json()["data"]
    inspecao = criar_inspecao(db.session, outro_lote)

    resposta = client.post(
        f"/api/atribuicoes/{criacao['id']}/concluir", json={"inspecao_id": inspecao.id}
    )
    assert resposta.status_code == 400


def test_cancelar_atribuicao(client, db, organizacao):
    """Cancelar exige que a atribuicao ainda esteja pendente."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")
    criacao = client.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    ).get_json()["data"]

    resposta = client.post(
        f"/api/atribuicoes/{criacao['id']}/cancelar", json={"motivo": "Lote reclassificado."}
    )
    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["status"] == "CANCELADA"
    assert client.post(f"/api/atribuicoes/{criacao['id']}/cancelar", json={}).status_code == 409


def test_listar_filtra_por_status(client, db, organizacao):
    """O filtro de status funciona na listagem."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")
    criacao = client.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    ).get_json()["data"]
    client.post(f"/api/atribuicoes/{criacao['id']}/cancelar", json={})

    pendentes = client.get("/api/atribuicoes?status=PENDENTE").get_json()["data"]
    canceladas = client.get("/api/atribuicoes?status=CANCELADA").get_json()["data"]
    assert pendentes == []
    assert [item["id"] for item in canceladas] == [criacao["id"]]


# ---------------------------------------------------------------------------
# Controle de acesso
# ---------------------------------------------------------------------------


def test_rota_exige_sessao(client_anonimo):
    """Sem credencial, a listagem e recusada."""
    assert client_anonimo.get("/api/atribuicoes").status_code == 401


def test_leitura_exige_permissao(app, db, organizacao):
    """Quem nao tem `atribuicoes:ler` nao ve a lista."""
    usuario = criar_usuario(db.session, email="comercial@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    cliente = _login(app, usuario, organizacao)
    assert cliente.get("/api/atribuicoes").status_code == 403


def test_gerente_pode_atribuir(app, db, organizacao):
    """O GERENTE tem `inspecoes:atribuir` e alcanca todas as fazendas."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")

    gerente = criar_usuario(db.session, email="gerente@exportacate.com.br")
    vincular_organizacao(db.session, gerente, organizacao, "GERENTE")
    cliente = _login(app, gerente, organizacao)

    resposta = cliente.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    )
    assert resposta.status_code == 201, resposta.get_data(as_text=True)


def test_inspetor_nao_atribui(app, db, organizacao):
    """O INSPETOR conclui atribuicoes, mas nao cria novas."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "inspetor@exportacate.com.br")

    cliente = _login(app, responsavel, organizacao)
    resposta = cliente.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    )
    assert resposta.status_code == 403


def test_responsavel_sem_vinculo_com_a_fazenda_e_recusado(client, db, organizacao):
    """Quem nao alcanca a fazenda do lote nao pode ser o responsavel."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = criar_usuario(db.session, email="sem_fazenda@exportacate.com.br")
    vincular_organizacao(db.session, responsavel, organizacao, "FUNCIONARIO")

    resposta = client.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    )
    assert resposta.status_code == 403


def test_responsavel_de_outra_organizacao_e_recusado(client, db, organizacao):
    """O responsavel precisa pertencer a organizacao do lote."""
    from tests.factories import criar_organizacao

    outra = criar_organizacao(db.session)
    lote = criar_lote(db.session, criar_pomar(db.session, criar_fazenda(db.session, organizacao)))
    responsavel = criar_usuario(db.session, email="externo@exportacate.com.br")
    vincular_organizacao(db.session, responsavel, outra, "FUNCIONARIO")

    resposta = client.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    )
    assert resposta.status_code == 403


def test_apenas_responsavel_conclui(app, db, organizacao):
    """Somente o responsavel (ou quem tem `inspecoes:gerenciar`) conclui."""
    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    responsavel = _inspetor(db.session, organizacao, fazenda, "responsavel@exportacate.com.br")
    outro = _inspetor(db.session, organizacao, fazenda, "outro@exportacate.com.br")

    # Quem atribui e o GERENTE (alcance total).
    gerente = criar_usuario(db.session, email="gerente@exportacate.com.br")
    vincular_organizacao(db.session, gerente, organizacao, "GERENTE")
    cliente_gerente = _login(app, gerente, organizacao)
    criacao = cliente_gerente.post(
        "/api/atribuicoes", json={"lote_id": lote.id, "responsavel_id": responsavel.id}
    ).get_json()["data"]

    cliente_outro = _login(app, outro, organizacao)
    assert (
        cliente_outro.post(f"/api/atribuicoes/{criacao['id']}/concluir", json={}).status_code == 403
    )

    cliente_responsavel = _login(app, responsavel, organizacao)
    resposta = cliente_responsavel.post(f"/api/atribuicoes/{criacao['id']}/concluir", json={})
    assert resposta.status_code == 200, resposta.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Responsaveis elegiveis
# ---------------------------------------------------------------------------


def test_listar_responsaveis_filtra_por_fazenda_do_lote(app, db, organizacao):
    """A listagem de responsaveis respeita o vinculo com a fazenda do lote."""
    fazenda_a = criar_fazenda(db.session, organizacao)
    fazenda_b = criar_fazenda(db.session, organizacao)
    lote_a = criar_lote(db.session, criar_pomar(db.session, fazenda_a))

    da_a = _inspetor(db.session, organizacao, fazenda_a, "a@exportacate.com.br")
    da_b = _inspetor(db.session, organizacao, fazenda_b, "b@exportacate.com.br")

    gerente = criar_usuario(db.session, email="gerente@exportacate.com.br")
    vincular_organizacao(db.session, gerente, organizacao, "GERENTE")
    cliente = _login(app, gerente, organizacao)

    resposta = cliente.get(f"/api/atribuicoes/responsaveis?lote_id={lote_a.id}")
    assert resposta.status_code == 200, resposta.get_data(as_text=True)
    ids = [item["id"] for item in resposta.get_json()["data"]]
    assert da_a.id in ids
    assert da_b.id not in ids


def test_listar_responsaveis_inclui_alcance_total(app, db, organizacao):
    """Quem tem alcance total de fazendas e sempre elegivel."""
    fazenda = criar_fazenda(db.session, organizacao)
    criar_lote(db.session, criar_pomar(db.session, fazenda))

    gestor = criar_usuario(db.session, email="gestor@exportacate.com.br")
    vincular_organizacao(db.session, gestor, organizacao, "GERENTE")

    cliente = _login(app, gestor, organizacao)
    ids = [item["id"] for item in cliente.get("/api/atribuicoes/responsaveis").get_json()["data"]]
    assert gestor.id in ids


def test_listar_responsaveis_exige_inspecoes_atribuir(app, db, organizacao):
    """A listagem exige `inspecoes:atribuir`."""
    usuario = criar_usuario(db.session, email="comercial@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    cliente = _login(app, usuario, organizacao)
    assert cliente.get("/api/atribuicoes/responsaveis").status_code == 403


def test_listar_responsaveis_nao_atravessa_tenants(app, db, organizacao):
    """Usuarios de outra organizacao nunca aparecem."""
    from tests.factories import criar_organizacao

    outra = criar_organizacao(db.session)
    externo = criar_usuario(db.session, email="externo@exportacate.com.br")
    vincular_organizacao(db.session, externo, outra, "FUNCIONARIO")

    gestor = criar_usuario(db.session, email="gestor@exportacate.com.br")
    vincular_organizacao(db.session, gestor, organizacao, "GERENTE")
    cliente = _login(app, gestor, organizacao)

    ids = [item["id"] for item in cliente.get("/api/atribuicoes/responsaveis").get_json()["data"]]
    assert externo.id not in ids


def test_atribuicao_de_outra_organizacao_nao_e_visivel(app, db, organizacao, contexto_admin):
    """Atribuicoes de outro tenant nao aparecem nem podem ser alteradas."""
    from tests.factories import criar_organizacao

    outra = criar_organizacao(db.session)
    lote = criar_lote(db.session, criar_pomar(db.session, criar_fazenda(db.session, outra)))
    responsavel = criar_usuario(db.session, email="outro@exportacate.com.br")
    vincular_organizacao(db.session, responsavel, outra, "FUNCIONARIO")
    atribuicao = InspecaoAtribuicao(
        organizacao_id=outra.id,
        lote_id=lote.id,
        responsavel_id=responsavel.id,
        atribuida_por_id=responsavel.id,
        status="PENDENTE",
    )
    db.session.add(atribuicao)
    db.session.commit()

    gestor = criar_usuario(db.session, email="gestor@exportacate.com.br")
    vincular_organizacao(db.session, gestor, organizacao, "GERENTE")
    cliente = _login(app, gestor, organizacao)

    assert cliente.get(f"/api/atribuicoes/{atribuicao.id}").status_code == 404
    assert cliente.post(f"/api/atribuicoes/{atribuicao.id}/cancelar", json={}).status_code == 404

    # A linha alheia continua intacta: o cancelamento foi recusado.
    # (A leitura crua ignora o filtro automatico do ORM — que tambem impede
    # que a linha alheia seja lida por uma consulta de coluna.)
    status = db.session.execute(
        text("SELECT status FROM inspecao_atribuicao WHERE id = :id"),
        {"id": atribuicao.id},
    ).scalar_one()
    assert status == "PENDENTE"

    # E o filtro automatico do ORM tambem barra a leitura por coluna —
    # desde que exista um **contexto de acesso** ativo (o fixture
    # `contexto_admin`): o filtro e derivado do tenant do contexto, e nao
    # de um estado global.
    assert (
        db.session.execute(
            select(InspecaoAtribuicao.status).where(InspecaoAtribuicao.id == atribuicao.id)
        ).scalar_one_or_none()
        is None
    )
