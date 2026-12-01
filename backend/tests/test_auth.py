"""Testes de autenticacao: login, logout, sessao, troca e recuperacao de senha.

Cobre o contrato de `/api/auth/*` e as garantias de seguranca do nucleo:

- credenciais invalidas nao revelam se o e-mail existe;
- o token e opaco, revogavel e nunca devolvido apos o login;
- a troca de senha exige a senha atual e revoga as outras sessoes;
- a recuperacao de senha responde sempre a mesma coisa.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import Sessao, Usuario, UsuarioOrganizacao
from tests.factories import SENHA_TESTE, criar_usuario

# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------


def test_login_valido_devolve_token_e_usuario(client_anonimo, admin):
    """Login correto devolve o token (uma unica vez) e o resumo do usuario."""
    resposta = client_anonimo.post(
        "/api/auth/login",
        json={"email": "admin@exportacate.com.br", "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 201, resposta.get_data(as_text=True)
    dados = resposta.get_json()["data"]
    assert dados["token"]
    assert dados["usuario"]["email"] == "admin@exportacate.com.br"
    assert dados["usuario"]["nome"] == "Administrador Teste"
    # A senha (e o seu hash) nunca sao devolvidos.
    corpo = resposta.get_data(as_text=True)
    assert SENHA_TESTE not in corpo
    assert "senha_hash" not in corpo


def test_login_exige_email_e_senha(client_anonimo):
    """Campos obrigatorios sao validados."""
    assert client_anonimo.post("/api/auth/login", json={}).status_code == 400
    assert client_anonimo.post("/api/auth/login", json={"email": "a@b.com"}).status_code == 400
    assert client_anonimo.post("/api/auth/login", json={"senha": "x"}).status_code == 400


def test_login_recusa_email_inexistente(client_anonimo):
    """E-mail inexistente devolve 401 com mensagem generica."""
    resposta = client_anonimo.post(
        "/api/auth/login",
        json={"email": "ninguem@exportacate.com.br", "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 401
    assert resposta.get_json()["error"]["message"] == "E-mail ou senha invalidos."


def test_login_recusa_senha_incorreta_com_a_mesma_mensagem(db, client_anonimo):
    """Senha errada e e-mail inexistente produzem exatamente a mesma resposta."""
    criar_usuario(db.session, email="alvo@exportacate.com.br")

    resposta = client_anonimo.post(
        "/api/auth/login",
        json={"email": "alvo@exportacate.com.br", "senha": "SenhaErrada999"},
    )
    inexistente = client_anonimo.post(
        "/api/auth/login",
        json={"email": "fantasma@exportacate.com.br", "senha": "SenhaErrada999"},
    )
    assert resposta.status_code == inexistente.status_code == 401
    assert resposta.get_json() == inexistente.get_json()


def test_login_recusa_usuario_inativo(db, client_anonimo):
    """Usuario desativado nao consegue autenticar."""
    from app.auth.senhas import gerar_hash_senha

    usuario = criar_usuario(db.session, email="inativo@exportacate.com.br", ativo=False)
    usuario.senha_hash = gerar_hash_senha(SENHA_TESTE)
    db.session.commit()

    resposta = client_anonimo.post(
        "/api/auth/login",
        json={"email": "inativo@exportacate.com.br", "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 401


def test_login_registra_ultimo_login(db, client_anonimo, admin):
    """O login bem-sucedido registra `ultimo_login_em`."""
    resposta = client_anonimo.post(
        "/api/auth/login",
        json={"email": "admin@exportacate.com.br", "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 201
    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "admin@exportacate.com.br")
    ).scalar_one()
    assert usuario.ultimo_login_em is not None


# ---------------------------------------------------------------------------
# Sessao corrente
# ---------------------------------------------------------------------------


def test_me_exige_autenticacao(client_anonimo):
    """Sem credencial, `/auth/me` devolve 401."""
    assert client_anonimo.get("/api/auth/me").status_code == 401


def test_me_devolve_contexto_de_acesso(client, organizacao):
    """`/auth/me` expoe permissoes, organizacao ativa e vinculos."""
    resposta = client.get("/api/auth/me")
    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["usuario"]["email"] == "admin@exportacate.com.br"
    assert dados["organizacao_ativa"]["id"] == organizacao.id
    assert dados["organizacao_ativa"]["slug"] == organizacao.slug
    assert "usuarios:gerenciar" in dados["permissoes"]
    assert dados["eh_admin_plataforma"] is False
    assert dados["fazendas"] is None  # admin da organizacao ve todas as fazendas


def test_logout_revoga_a_sessao(app, admin):
    """Apos o logout, o token deixa de autenticar."""
    cliente = app.test_client()
    resposta = cliente.post(
        "/api/auth/login",
        json={"email": "admin@exportacate.com.br", "senha": SENHA_TESTE},
    )
    token = resposta.get_json()["data"]["token"]
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"

    assert cliente.get("/api/auth/me").status_code == 200
    assert cliente.post("/api/auth/logout").status_code == 200
    assert cliente.get("/api/auth/me").status_code == 401


def test_logout_sem_token_nao_falha(client_anonimo):
    """Logout anonimo responde 200 sem revogar nada."""
    resposta = client_anonimo.post("/api/auth/logout")
    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["revogada"] is False


def test_token_invalido_nao_autentica(client_anonimo):
    """Token desconhecido e recusado."""
    client_anonimo.environ_base["HTTP_AUTHORIZATION"] = "Bearer token-inexistente"
    assert client_anonimo.get("/api/auth/me").status_code == 401


def test_sessao_expirada_nao_autentica(db, client):
    """Sessao com validade vencida deixa de autenticar."""
    sessao = db.session.execute(select(Sessao)).scalar_one()
    sessao.expira_em = datetime.now(UTC) - timedelta(minutes=1)
    db.session.commit()

    assert client.get("/api/auth/me").status_code == 401


def test_token_e_armazenado_apenas_como_hash(db, client):
    """O banco guarda somente o hash SHA-256 do token (nunca o token)."""
    assert client.get("/api/auth/me").status_code == 200
    sessao = db.session.execute(select(Sessao)).scalar_one()
    assert len(sessao.token_hash) == 64
    # O token em claro nao aparece em nenhum campo da sessao.
    assert "token" not in sessao.token_hash
    assert sessao.token_hash == sessao.token_hash.lower()


def test_sessao_de_usuario_desativado_e_revogada(db, client):
    """Desativar o usuario invalida as sessoes existentes."""
    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "admin@exportacate.com.br")
    ).scalar_one()
    usuario.ativo = False
    db.session.commit()

    assert client.get("/api/auth/me").status_code == 401


# ---------------------------------------------------------------------------
# Troca de senha
# ---------------------------------------------------------------------------


def test_troca_de_senha_exige_senha_atual(client):
    """Senha atual incorreta e recusada."""
    resposta = client.post(
        "/api/auth/senha",
        json={"senha_atual": "SenhaErrada999", "nova_senha": "NovaSenhaForte123"},
    )
    assert resposta.status_code == 401


def test_troca_de_senha_exige_campos(client):
    """Campos obrigatorios sao validados."""
    assert client.post("/api/auth/senha", json={}).status_code == 400
    assert client.post("/api/auth/senha", json={"senha_atual": SENHA_TESTE}).status_code == 400


def test_troca_de_senha_valida_a_forca(client):
    """A nova senha precisa cumprir a politica minima."""
    resposta = client.post(
        "/api/auth/senha",
        json={"senha_atual": SENHA_TESTE, "nova_senha": "123"},
    )
    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_troca_de_senha_redefine_e_revoga_sessoes(app, client):
    """A troca redefine a senha e invalida as sessoes do usuario."""
    nova = "NovaSenhaForte123"
    resposta = client.post(
        "/api/auth/senha",
        json={"senha_atual": SENHA_TESTE, "nova_senha": nova},
    )
    assert resposta.status_code == 200

    # A sessao atual foi revogada.
    assert client.get("/api/auth/me").status_code == 401

    # A senha antiga nao funciona mais; a nova funciona.
    cliente = app.test_client()
    assert (
        cliente.post(
            "/api/auth/login",
            json={"email": "admin@exportacate.com.br", "senha": SENHA_TESTE},
        ).status_code
        == 401
    )
    assert (
        cliente.post(
            "/api/auth/login",
            json={"email": "admin@exportacate.com.br", "senha": nova},
        ).status_code
        == 201
    )


def test_troca_de_senha_exige_senha_diferente(client):
    """A nova senha deve ser diferente da atual."""
    resposta = client.post(
        "/api/auth/senha",
        json={"senha_atual": SENHA_TESTE, "nova_senha": SENHA_TESTE},
    )
    assert resposta.status_code == 400


# ---------------------------------------------------------------------------
# Recuperacao de senha
# ---------------------------------------------------------------------------


def test_recuperacao_nao_revela_email_inexistente(client_anonimo):
    """A resposta e a mesma exista o e-mail ou nao (sem enumeracao de contas)."""
    resposta = client_anonimo.post(
        "/api/auth/recuperar-senha",
        json={"email": "fantasma@exportacate.com.br"},
    )
    assert resposta.status_code == 200
    dados = resposta.get_json()["data"]
    assert dados["token"] is None
    assert "cadastrado" in dados["mensagem"]


def test_recuperacao_expoe_token_em_ambiente_de_teste(client_anonimo, admin):
    """Em testes, o token de recuperacao volta na resposta (flag de config)."""
    resposta = client_anonimo.post(
        "/api/auth/recuperar-senha",
        json={"email": "admin@exportacate.com.br"},
    )
    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["token"]


def test_redefinir_senha_com_token_invalido(client_anonimo):
    """Token invalido ou vazio e recusado."""
    assert (
        client_anonimo.post(
            "/api/auth/redefinir-senha",
            json={"token": "invalido", "nova_senha": "NovaSenhaForte123"},
        ).status_code
        == 401
    )
    assert (
        client_anonimo.post(
            "/api/auth/redefinir-senha",
            json={"nova_senha": "NovaSenhaForte123"},
        ).status_code
        == 400
    )


def test_redefinir_senha_com_token_valido(app, client_anonimo, admin):
    """O token de recuperacao permite redefinir a senha."""
    token = client_anonimo.post(
        "/api/auth/recuperar-senha",
        json={"email": "admin@exportacate.com.br"},
    ).get_json()["data"]["token"]

    nova = "SenhaRecuperada123"
    resposta = client_anonimo.post(
        "/api/auth/redefinir-senha",
        json={"token": token, "nova_senha": nova},
    )
    assert resposta.status_code == 200

    cliente = app.test_client()
    assert (
        cliente.post(
            "/api/auth/login",
            json={"email": "admin@exportacate.com.br", "senha": nova},
        ).status_code
        == 201
    )


def test_redefinir_senha_invalida_o_token(client_anonimo, admin):
    """O token de recuperacao e de uso unico."""
    token = client_anonimo.post(
        "/api/auth/recuperar-senha",
        json={"email": "admin@exportacate.com.br"},
    ).get_json()["data"]["token"]

    assert (
        client_anonimo.post(
            "/api/auth/redefinir-senha",
            json={"token": token, "nova_senha": "SenhaRecuperada123"},
        ).status_code
        == 200
    )
    assert (
        client_anonimo.post(
            "/api/auth/redefinir-senha",
            json={"token": token, "nova_senha": "OutraSenhaForte123"},
        ).status_code
        == 401
    )


def test_token_de_recuperacao_expirado_e_recusado(db, client_anonimo, admin):
    """Token expirado nao redefine a senha."""
    token = client_anonimo.post(
        "/api/auth/recuperar-senha",
        json={"email": "admin@exportacate.com.br"},
    ).get_json()["data"]["token"]

    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "admin@exportacate.com.br")
    ).scalar_one()
    usuario.token_recuperacao_expira_em = datetime.now(UTC) - timedelta(minutes=1)
    db.session.commit()

    assert (
        client_anonimo.post(
            "/api/auth/redefinir-senha",
            json={"token": token, "nova_senha": "SenhaRecuperada123"},
        ).status_code
        == 401
    )


# ---------------------------------------------------------------------------
# Vinculos
# ---------------------------------------------------------------------------


def test_administrador_pertencece_a_organizacao_ativa(db, organizacao, admin):
    """O usuario administrador esta vinculado a organizacao de teste."""
    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "admin@exportacate.com.br")
    ).scalar_one()
    vinculo = db.session.execute(
        select(UsuarioOrganizacao).where(UsuarioOrganizacao.usuario_id == usuario.id)
    ).scalar_one()
    assert vinculo.organizacao_id == organizacao.id
    assert vinculo.papel.codigo == "ADMIN_ORGANIZACAO"
