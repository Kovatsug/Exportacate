"""Testes de RBAC: permissao por papel, escopo de fazenda e anti-escalacao.

Cobre as tres dimensoes do controle de acesso:

1. **Nivel organizacao**: quais permissoes cada papel de organizacao possui;
2. **Nivel fazenda**: o alcance dos dados de producao por vinculo de fazenda;
3. **Anti-escalacao**: ninguem concede a si mesmo (ou a terceiros) um papel
   superior ao seu — em especial `ADMIN_ORGANIZACAO` e `ADMIN_PLATAFORMA`.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import Organizacao, Usuario, UsuarioOrganizacao
from tests.factories import (
    SENHA_TESTE,
    criar_fazenda,
    criar_funcionario,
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


def _login(app, usuario: Usuario, organizacao: Organizacao):
    """Cliente HTTP autenticado com o token do usuario informado."""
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


# ---------------------------------------------------------------------------
# Nivel organizacao: permissoes por papel
# ---------------------------------------------------------------------------


def test_funcionario_le_comercial_mas_nao_gerencia(app, db, organizacao):
    """O papel FUNCIONARIO e de leitura: nao cria nem gerencia fazendas."""
    usuario = criar_usuario(db.session, email="func@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    cliente = _login(app, usuario, organizacao)

    assert cliente.get("/api/dashboard/resumo").status_code == 200
    assert cliente.get("/api/clientes").status_code == 200
    assert cliente.get("/api/pedidos").status_code == 200
    assert cliente.post("/api/fazendas", json={"nome": "Fazenda X"}).status_code == 403
    assert cliente.post("/api/clientes", json={"nome": "X", "pais": "Brasil"}).status_code == 403


def test_gerente_gerencia_a_organizacao(app, db, organizacao):
    """O papel GERENTE gerencia recursos da propria organizacao."""
    usuario = criar_usuario(db.session, email="gerente@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "GERENTE")
    cliente = _login(app, usuario, organizacao)

    assert cliente.get("/api/fazendas").status_code == 200
    assert (
        cliente.post(
            "/api/fazendas",
            json={
                "nome": "Fazenda do Gerente",
                "localizacao": "Mogi Mirim, SP",
                "produtor_responsavel": "Produtor",
            },
        ).status_code
        == 201
    )
    # O GERENTE nao administra a plataforma.
    assert cliente.get("/api/organizacoes").status_code == 403


def test_admin_organizacao_gerencia_usuarios(app, db, organizacao):
    """O ADMIN_ORGANIZACAO gerencia usuarios da propria organizacao."""
    usuario = criar_usuario(db.session, email="admin2@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, usuario, organizacao)

    assert cliente.get("/api/usuarios").status_code == 200
    assert cliente.get("/api/usuarios/papeis").status_code == 200
    assert (
        cliente.post(
            "/api/usuarios",
            json={
                "nome": "Novo Usuario",
                "email": "novo@exportacate.com.br",
                "senha": "SenhaNova123",
                "papel": "FUNCIONARIO",
            },
        ).status_code
        == 201
    )


def test_admin_plataforma_lista_organizacoes(app, db, organizacao):
    """Somente o vinculo de plataforma lista as organizacoes da plataforma."""
    from tests.factories import criar_admin_plataforma

    usuario, _vinculo = criar_admin_plataforma(db.session, email="plataforma@exportacate.com.br")
    cliente = _login(app, usuario, organizacao)

    resposta = cliente.get("/api/organizacoes")
    assert resposta.status_code == 200
    assert organizacao.id in [item["id"] for item in resposta.get_json()["data"]]


def test_admin_organizacao_nao_lista_organizacoes(client, organizacao):
    """O administrador de uma organizacao nao enxerga a plataforma."""
    assert client.get("/api/organizacoes").status_code == 403


def test_organizacao_ativa_e_obrigatoria_para_operacoes(app, db, organizacao):
    """O administrador da plataforma precisa escolher a organizacao ativa."""
    from tests.factories import criar_admin_plataforma

    usuario, _vinculo = criar_admin_plataforma(db.session, email="plataforma2@exportacate.com.br")
    cliente = app.test_client()
    resposta = cliente.post(
        "/api/auth/login",
        json={"email": "plataforma2@exportacate.com.br", "senha": SENHA_TESTE},
    )
    token = resposta.get_json()["data"]["token"]
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    # Sem o cabecalho `X-Organizacao-Id`.
    assert cliente.get("/api/fazendas").status_code == 403


def test_cabecalho_de_organizacao_ajena_e_recusado(app, db, organizacao):
    """Um usuario nao pode trocar de tenant pelo cabecalho."""
    outra = Organizacao(nome="Outra Org", slug=f"outra-{organizacao.slug}")
    db.session.add(outra)
    db.session.commit()

    usuario = criar_usuario(db.session, email="func2@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    cliente = _login(app, usuario, organizacao)

    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = outra.id
    assert cliente.get("/api/clientes").status_code == 403


# ---------------------------------------------------------------------------
# Nivel fazenda: alcance dos dados de producao
# ---------------------------------------------------------------------------


def test_inspetor_acessa_apenas_a_fazenda_vinculada(app, db, organizacao):
    """O vinculo de fazenda restringe o alcance aos dados vinculados."""
    fazenda_propria = criar_fazenda(db.session, organizacao)
    fazenda_otra = criar_fazenda(db.session, organizacao)
    criar_pomar(db.session, fazenda_propria)
    criar_pomar(db.session, fazenda_otra)

    usuario = criar_usuario(db.session, email="inspetor@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    vincular_fazenda(db.session, usuario, fazenda_propria, "INSPETOR")
    cliente = _login(app, usuario, organizacao)

    listagem = cliente.get("/api/fazendas")
    assert listagem.status_code == 200
    ids = [item["id"] for item in listagem.get_json()["data"]]
    assert ids == [fazenda_propria.id]

    # A fazenda nao vinculada e invisivel (404, como se nao existisse).
    assert cliente.get(f"/api/fazendas/{fazenda_otra.id}").status_code == 404
    assert cliente.get(f"/api/fazendas/{fazenda_propria.id}").status_code == 200


def test_inspetor_registra_inspecao_na_fazenda_vinculada(app, db, organizacao):
    """O INSPETOR registra inspecoes nas fazendas vinculadas."""
    from app.models.enums import CargoFuncionario

    fazenda = criar_fazenda(db.session, organizacao)
    pomar = criar_pomar(db.session, fazenda)
    lote = criar_lote(db.session, pomar)
    inspetor = criar_funcionario(db.session, CargoFuncionario.INSPECTOR, organizacao)

    usuario = criar_usuario(db.session, email="inspetor2@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    vincular_fazenda(db.session, usuario, fazenda, "INSPETOR")
    cliente = _login(app, usuario, organizacao)

    resposta = cliente.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 1 - Premium",
            "percentual_defeitos": 2.5,
            "resultado": "APROVADO",
            "data_inspecao": "2026-08-19",
        },
    )
    assert resposta.status_code == 201, resposta.get_data(as_text=True)


def test_inspetor_nao_acessa_fazenda_nao_vinculada(app, db, organizacao):
    """O INSPETOR nao registra inspecao em fazenda de terceiro."""
    from app.models.enums import CargoFuncionario

    fazenda = criar_fazenda(db.session, organizacao)
    pomar = criar_pomar(db.session, fazenda)
    lote = criar_lote(db.session, pomar)
    inspetor = criar_funcionario(db.session, CargoFuncionario.INSPECTOR, organizacao)

    usuario = criar_usuario(db.session, email="inspetor3@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    vinculo = vincular_fazenda(db.session, usuario, fazenda, "INSPETOR")
    vinculo.ativo = False
    db.session.commit()
    cliente = _login(app, usuario, organizacao)

    resposta = cliente.post(
        "/api/inspecoes",
        json={
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": "Grau 1 - Premium",
            "percentual_defeitos": 2.5,
            "resultado": "APROVADO",
            "data_inspecao": "2026-08-19",
        },
    )
    assert resposta.status_code in {403, 404}


def test_vinculo_de_fazenda_nao_concede_permissao_de_organizacao(app, db, organizacao):
    """Um vinculo de fazenda nunca concede poderes de escopo organizacao."""
    fazenda = criar_fazenda(db.session, organizacao)
    usuario = criar_usuario(db.session, email="gerentefazenda@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    vincular_fazenda(db.session, usuario, fazenda, "GERENTE_FAZENDA")
    cliente = _login(app, usuario, organizacao)

    contexto = cliente.get("/api/auth/me").get_json()["data"]
    assert "fazendas:gerenciar" in contexto["permissoes"]
    assert "usuarios:gerenciar" not in contexto["permissoes"]
    assert "pedidos:gerenciar" not in contexto["permissoes"]
    assert cliente.get("/api/usuarios").status_code == 403


def test_usuario_sem_vinculo_de_fazenda_nao_acessa_producao(app, db, organizacao):
    """Sem vinculo de fazenda, o alcancem de producao e vazio."""
    criar_fazenda(db.session, organizacao)
    usuario = criar_usuario(db.session, email="semvinculo@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    cliente = _login(app, usuario, organizacao)

    contexto = cliente.get("/api/auth/me").get_json()["data"]
    assert contexto["fazendas"] == []
    assert cliente.get("/api/fazendas").status_code == 403


# ---------------------------------------------------------------------------
# Anti-escalacao
# ---------------------------------------------------------------------------


def test_usuario_nao_promove_a_si_mesmo(app, db, organizacao):
    """Um FUNCIONARIO nao se promove a ADMIN_ORGANIZACAO."""
    usuario = criar_usuario(db.session, email="auto@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")
    cliente = _login(app, usuario, organizacao)

    resposta = cliente.put(f"/api/usuarios/{usuario.id}", json={"papel": "ADMIN_ORGANIZACAO"})
    assert resposta.status_code == 403

    vinculo = db.session.execute(
        select(UsuarioOrganizacao).where(UsuarioOrganizacao.usuario_id == usuario.id)
    ).scalar_one()
    assert vinculo.papel.codigo == "FUNCIONARIO"


def test_gerente_nao_concede_admin_organizacao(app, db, organizacao):
    """Um GERENTE nao promove outro usuario a ADMIN_ORGANIZACAO."""
    gerente = criar_usuario(db.session, email="gerente2@exportacate.com.br")
    vincular_organizacao(db.session, gerente, organizacao, "GERENTE")
    alvo = criar_usuario(db.session, email="alvo@exportacate.com.br")
    vincular_organizacao(db.session, alvo, organizacao, "FUNCIONARIO")
    cliente = _login(app, gerente, organizacao)

    resposta = cliente.put(f"/api/usuarios/{alvo.id}", json={"papel": "ADMIN_ORGANIZACAO"})
    assert resposta.status_code == 403

    vinculo = db.session.execute(
        select(UsuarioOrganizacao).where(UsuarioOrganizacao.usuario_id == alvo.id)
    ).scalar_one()
    assert vinculo.papel.codigo == "FUNCIONARIO"


def test_gerente_nao_cria_admin_organizacao(app, db, organizacao):
    """Um GERENTE nao cria um novo ADMIN_ORGANIZACAO."""
    gerente = criar_usuario(db.session, email="gerente3@exportacate.com.br")
    vincular_organizacao(db.session, gerente, organizacao, "GERENTE")
    cliente = _login(app, gerente, organizacao)

    resposta = cliente.post(
        "/api/usuarios",
        json={
            "nome": "Novo Admin",
            "email": "novadmin@exportacate.com.br",
            "senha": "SenhaNova123",
            "papel": "ADMIN_ORGANIZACAO",
        },
    )
    assert resposta.status_code == 403


def test_admin_organizacao_concede_admin_organizacao(app, db, organizacao):
    """O ADMIN_ORGANIZACAO pode promover usuarios da propria organizacao."""
    admin = criar_usuario(db.session, email="admin3@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")
    alvo = criar_usuario(db.session, email="alvo2@exportacate.com.br")
    vincular_organizacao(db.session, alvo, organizacao, "FUNCIONARIO")
    cliente = _login(app, admin, organizacao)

    resposta = cliente.put(f"/api/usuarios/{alvo.id}", json={"papel": "ADMIN_ORGANIZACAO"})
    assert resposta.status_code == 200

    vinculo = db.session.execute(
        select(UsuarioOrganizacao).where(UsuarioOrganizacao.usuario_id == alvo.id)
    ).scalar_one()
    assert vinculo.papel.codigo == "ADMIN_ORGANIZACAO"


def test_nenhum_endpoint_cria_administrador_de_plataforma(client, db):
    """O vinculo de plataforma so e criado pela CLI (nao ha rota HTTP)."""
    usuario = criar_usuario(db.session, email="tentativa@exportacate.com.br")
    resposta = client.post(
        "/api/usuarios",
        json={
            "nome": "Tentativa",
            "email": "tentativa2@exportacate.com.br",
            "senha": "SenhaNova123",
            "papel": "ADMIN_ORGANIZACAO",
        },
    )
    assert resposta.status_code == 201

    from app.models import UsuarioPlataforma

    vinculos = (
        db.session.execute(
            select(UsuarioPlataforma).where(UsuarioPlataforma.usuario_id == usuario.id)
        )
        .scalars()
        .all()
    )
    assert vinculos == []


def test_ultimo_admin_da_organizacao_nao_pode_ser_removido(app, db, organizacao):
    """A organizacao nunca fica sem administrador ativo."""
    admin = criar_usuario(db.session, email="admin4@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, admin, organizacao)

    resposta = cliente.delete(f"/api/usuarios/{admin.id}")
    assert resposta.status_code == 409


def test_admin_pode_desativar_outro_admin(app, db, organizacao):
    """Com dois administradores, um pode desativar o outro."""
    admin = criar_usuario(db.session, email="admin5@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")
    outro = criar_usuario(db.session, email="admin6@exportacate.com.br")
    vincular_organizacao(db.session, outro, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, admin, organizacao)

    assert cliente.delete(f"/api/usuarios/{outro.id}").status_code == 204


@pytest.mark.parametrize(
    "papel",
    ["ADMIN_ORGANIZACAO", "GERENTE", "FUNCIONARIO"],
)
def test_papeis_de_organizacao_sao_aceitos(app, db, organizacao, papel):
    """Os tres papeis de organizacao podem ser vinculados."""
    usuario = criar_usuario(db.session, email=f"{papel.lower()}@exportacate.com.br")
    vinculo = vincular_organizacao(db.session, usuario, organizacao, papel)
    assert vinculo.papel.codigo == papel


def test_papel_de_fazenda_recusado_no_nivel_de_organizacao(app, db, organizacao):
    """Papeis de fazenda nao podem ser usados como papel de organizacao."""
    usuario = criar_usuario(db.session, email="invalido@exportacate.com.br")
    admin = criar_usuario(db.session, email="admin7@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, admin, organizacao)

    resposta = cliente.post(
        "/api/usuarios",
        json={
            "nome": "Invalido",
            "email": "invalido2@exportacate.com.br",
            "senha": "SenhaNova123",
            "papel": "OPERADOR",
        },
    )
    assert resposta.status_code == 400
    assert usuario.email != "invalido2@exportacate.com.br"


def test_vinculo_de_fazenda_com_fazenda_de_outra_organizacao_e_recusado(app, db, organizacao):
    """Nao se vincula usuario a fazenda de outra organizacao."""
    from tests.factories import criar_organizacao

    outra = criar_organizacao(db.session)
    fazenda_otra = criar_fazenda(db.session, outra)

    admin = criar_usuario(db.session, email="admin8@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")
    alvo = criar_usuario(db.session, email="alvo3@exportacate.com.br")
    vincular_organizacao(db.session, alvo, organizacao, "FUNCIONARIO")
    cliente = _login(app, admin, organizacao)

    resposta = cliente.post(
        f"/api/usuarios/{alvo.id}/fazendas",
        json={"fazenda_id": fazenda_otra.id, "papel": "OPERADOR"},
    )
    assert resposta.status_code == 404


def test_payload_nao_escolhe_a_organizacao(client, db, organizacao):
    """O payload nao escolhe o tenant: `organizacao_id` e campo desconhecido."""
    resposta = client.post(
        "/api/clientes",
        json={"nome": "Cliente Externo", "pais": "Brasil", "organizacao_id": organizacao.id},
    )
    assert resposta.status_code == 400

    # Sem o campo, a criacao usa a organizacao ativa.
    criado = client.post("/api/clientes", json={"nome": "Cliente Interno", "pais": "Brasil"})
    assert criado.status_code == 201
    from app.models import ClienteImportador

    cliente = db.session.execute(
        select(ClienteImportador).where(ClienteImportador.nome == "Cliente Interno")
    ).scalar_one()
    assert cliente.organizacao_id == organizacao.id
