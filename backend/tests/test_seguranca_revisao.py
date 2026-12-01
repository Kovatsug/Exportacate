"""Regressao dos achados da revisao final de seguranca (multi-tenancy/RBAC).

Cada teste desta suite cobre um defeito **verificado** durante a revisao
independente do codigo:

1. redefinir a senha de um usuario **compartilhado** entre organizacoes
  Allowava tomar conta da conta dele em **outros** tenants (escalada
   cross-tenant) — a senha e uma credencial global;
2. um `GERENTE` podia redefinir a senha de um `ADMIN_ORGANIZACAO` da propria
   organizacao (escalada intra-tenant);
3. rebaixar o **unico** `ADMIN_ORGANIZACAO` deixava a organizacao sem
   administrador (lockout);
4. desativar um usuario numa organizacao desligava a conta **global** e
   derrubava as sessoes dos outros tenants;
5. o administrador da plataforma nao conseguia listar as organizacoes (a rota
   exigia organizacao ativa — que e justamente o que ele precisa escolher);
6. a troca de senha obrigatoria nao era exigida pela API;
7. a listagem de responsaveis expunha o e-mail de usuarios que nao administram
   usuarios;
8. o status de qualidade por lote gerava um produto cartesiano.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import Organizacao, Usuario, UsuarioOrganizacao
from tests.factories import (
    SENHA_TESTE,
    criar_admin_plataforma,
    criar_fazenda,
    criar_inspecao,
    criar_lote,
    criar_organizacao,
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


def _login(app, usuario: Usuario, organizacao: Organizacao | None = None):
    """Cliente HTTP autenticado (com organizacao ativa, quando informada)."""
    cliente = _login_bruto(app, usuario, organizacao)
    assert cliente.environ_base["HTTP_AUTHORIZATION"].startswith("Bearer ")
    return cliente


def _login_bruto(app, usuario: Usuario, organizacao: Organizacao | None = None):
    """Cliente HTTP autenticado, sem exigir sucesso no login."""
    cliente = app.test_client()
    resposta = cliente.post(
        "/api/auth/login",
        json={"email": usuario.email, "senha": SENHA_TESTE},
    )
    if resposta.status_code == 201:
        token = resposta.get_json()["data"]["token"]
        cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    if organizacao is not None:
        cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
    return cliente


# ---------------------------------------------------------------------------
# 1 e 2. Redefinicao de senha (escalada cross-tenant e intra-tenant)
# ---------------------------------------------------------------------------


def test_gerente_nao_redefine_senha_de_admin(app, db, organizacao):
    """Um GERENTE nao pode tomar conta da conta de um administrador."""
    alvo = criar_usuario(db.session, email="alvo@exportacate.com.br")
    vincular_organizacao(db.session, alvo, organizacao, "ADMIN_ORGANIZACAO")

    gerente = criar_usuario(db.session, email="gerente@exportacate.com.br")
    vincular_organizacao(db.session, gerente, organizacao, "GERENTE")
    cliente = _login(app, gerente, organizacao)

    resposta = cliente.put(f"/api/usuarios/{alvo.id}/senha", json={"senha": "SenhaNova123"})
    assert resposta.status_code == 403
    assert resposta.get_json()["error"]["code"] == "FORBIDDEN"

    # A senha do alvo continua valendo.
    assert _login(app, alvo, organizacao).get("/api/auth/me").status_code == 200


def test_admin_nao_redefine_senha_de_usuario_compartilhado(app, db, organizacao):
    """A senha e global: nao pode ser redefinida por um tenant isolado."""
    outra = criar_organizacao(db.session)
    alvo = criar_usuario(db.session, email="compartilhado@exportacate.com.br")
    vincular_organizacao(db.session, alvo, organizacao, "FUNCIONARIO")
    vincular_organizacao(db.session, alvo, outra, "FUNCIONARIO")

    admin = criar_usuario(db.session, email="admin@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, admin, organizacao)

    resposta = cliente.put(f"/api/usuarios/{alvo.id}/senha", json={"senha": "SenhaNova123"})
    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"

    # O acesso do alvo na **outra** organizacao continua intacto.
    assert _login(app, alvo, outra).get("/api/auth/me").status_code == 200


def test_admin_redefine_senha_de_usuario_da_propria_organizacao(app, db, organizacao):
    """Sem vinculo com outra organizacao, a redefinicao e permitida."""
    alvo = criar_usuario(db.session, email="da_org@exportacate.com.br")
    vincular_organizacao(db.session, alvo, organizacao, "FUNCIONARIO")

    admin = criar_usuario(db.session, email="admin_ok@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, admin, organizacao)

    resposta = cliente.put(f"/api/usuarios/{alvo.id}/senha", json={"senha": "SenhaNova123"})
    assert resposta.status_code == 204, resposta.get_data(as_text=True)

    # A senha antiga nao vale mais; a nova, sim.
    assert _login_bruto(app, alvo, organizacao).get("/api/auth/me").status_code == 401
    cliente_novo = app.test_client()
    login = cliente_novo.post(
        "/api/auth/login",
        json={"email": alvo.email, "senha": "SenhaNova123"},
    )
    assert login.status_code == 201


# ---------------------------------------------------------------------------
# 3. Rebaixamento do ultimo administrador
# ---------------------------------------------------------------------------


def test_rebaixar_ultimo_admin_e_recusado(app, db, organizacao):
    """A organizacao nao pode ficar sem administrador ativo."""
    admin = criar_usuario(db.session, email="unico_admin@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")

    outro = criar_usuario(db.session, email="outro_admin@exportacate.com.br")
    vincular_organizacao(db.session, outro, organizacao, "ADMIN_ORGANIZACAO")

    cliente = _login(app, outro, organizacao)

    # Rebaixar o **outro** administrador: ainda resta um.
    ok = cliente.put(f"/api/usuarios/{admin.id}", json={"papel": "FUNCIONARIO"})
    assert ok.status_code == 200, ok.get_data(as_text=True)

    # Agora o rebaixado e o unico admin: a operacao e recusada.
    resposta = cliente.put(f"/api/usuarios/{outro.id}", json={"papel": "FUNCIONARIO"})
    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"


def test_gerente_nao_rebaixa_administrador(app, db, organizacao):
    """Somente o administrador da organizacao altera o papel de um admin."""
    admin = criar_usuario(db.session, email="admin3@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")

    gerente = criar_usuario(db.session, email="gerente2@exportacate.com.br")
    vincular_organizacao(db.session, gerente, organizacao, "GERENTE")
    cliente = _login(app, gerente, organizacao)

    resposta = cliente.put(f"/api/usuarios/{admin.id}", json={"papel": "FUNCIONARIO"})
    assert resposta.status_code == 403


# ---------------------------------------------------------------------------
# 4. Desativacao por organizacao (nao derruba outros tenants)
# ---------------------------------------------------------------------------


def test_desativar_em_uma_org_nao_derruba_a_outra(app, db, organizacao):
    """Desativar o vinculo de uma org preserva o acesso do usuario na outra."""
    outra = criar_organizacao(db.session)
    alvo = criar_usuario(db.session, email="multiorg@exportacate.com.br")
    vincular_organizacao(db.session, alvo, organizacao, "FUNCIONARIO")
    vincular_organizacao(db.session, alvo, outra, "FUNCIONARIO")

    # Sessao aberta na **outra** organizacao.
    cliente_outra = _login(app, alvo, outra)
    assert cliente_outra.get("/api/auth/me").status_code == 200

    admin = criar_usuario(db.session, email="admin4@exportacate.com.br")
    vincular_organizacao(db.session, admin, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, admin, organizacao)

    resposta = cliente.delete(f"/api/usuarios/{alvo.id}")
    assert resposta.status_code == 204, resposta.get_data(as_text=True)

    # O vinculo da organizacao ativa foi desativado...
    vinculo = db.session.execute(
        select(UsuarioOrganizacao).where(
            UsuarioOrganizacao.usuario_id == alvo.id,
            UsuarioOrganizacao.organizacao_id == organizacao.id,
        )
    ).scalar_one()
    assert vinculo.ativo is False

    # ... mas o acesso a **outra** organizacao continua funcionando.
    assert _login(app, alvo, outra).get("/api/auth/me").status_code == 200
    assert cliente_outra.get("/api/auth/me").status_code == 200


def test_desativar_ultimo_admin_e_recusado(client, db, organizacao, admin):
    """A organizacao nao pode ficar sem administrador ativo."""
    resposta = client.delete(f"/api/usuarios/{admin.id}")
    assert resposta.status_code == 409


# ---------------------------------------------------------------------------
# 5. Administrador da plataforma sem organizacao ativa
# ---------------------------------------------------------------------------


def test_admin_plataforma_lista_organizacoes_sem_tenant_ativo(app, db, organizacao):
    """A rota que permite **escolher** o tenant nao pode exigir um tenant."""
    usuario, _vinculo = criar_admin_plataforma(db.session, email="plataforma@exportacate.com.br")
    cliente = _login(app, usuario)  # sem `X-Organizacao-Id`

    resposta = cliente.get("/api/organizacoes")
    assert resposta.status_code == 200, resposta.get_data(as_text=True)
    ids = [item["id"] for item in resposta.get_json()["data"]]
    assert organizacao.id in ids


def test_admin_plataforma_precisa_de_tenant_para_operar(app, db, organizacao):
    """Listar as organizacoes nao da acesso aos dados delas."""
    usuario, _vinculo = criar_admin_plataforma(db.session, email="plataforma2@exportacate.com.br")
    cliente = _login(app, usuario)

    assert cliente.get("/api/organizacoes").status_code == 200
    assert cliente.get("/api/fazendas").status_code == 403
    # Com o tenant escolhido, passa a operar.
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
    assert cliente.get("/api/fazendas").status_code == 200


# ---------------------------------------------------------------------------
# 6. Troca de senha obrigatoria
# ---------------------------------------------------------------------------


def test_troca_de_senha_obrigatoria_bloqueia_negocio(app, db, organizacao):
    """Com `deve_trocar_senha`, so a troca de senha fica disponivel."""
    usuario = criar_usuario(
        db.session,
        email="primeiro_acesso@exportacate.com.br",
        deve_trocar_senha=True,
    )
    vincular_organizacao(db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, usuario, organizacao)

    bloqueado = cliente.get("/api/clientes")
    assert bloqueado.status_code == 403
    assert bloqueado.get_json()["error"]["details"].get("deve_trocar_senha") is True

    # `/auth/me` e a propria troca de senha continuam disponiveis.
    assert cliente.get("/api/auth/me").status_code == 200
    troca = cliente.post(
        "/api/auth/senha",
        json={"senha_atual": SENHA_TESTE, "nova_senha": "SenhaNova123"},
    )
    assert troca.status_code == 200, troca.get_data(as_text=True)


# ---------------------------------------------------------------------------
# 7. Listagem de responsaveis sem e-mail
# ---------------------------------------------------------------------------


def test_responsaveis_nao_expoem_e_mail(app, db, organizacao):
    """Quem atribui nao precisa (nao deve) ver o e-mail de todos."""
    fazenda = criar_fazenda(db.session, organizacao)
    inspetor = criar_usuario(db.session, email="inspetor@exportacate.com.br")
    vincular_organizacao(db.session, inspetor, organizacao, "FUNCIONARIO")
    vincular_fazenda(db.session, inspetor, fazenda, "INSPETOR")

    gerente = criar_usuario(db.session, email="gerente3@exportacate.com.br")
    vincular_organizacao(db.session, gerente, organizacao, "GERENTE")
    cliente = _login(app, gerente, organizacao)

    resposta = cliente.get("/api/atribuicoes/responsaveis")
    assert resposta.status_code == 200, resposta.get_data(as_text=True)
    itens = resposta.get_json()["data"]
    assert itens, "a listagem deveria devolver o inspetor vinculado"
    for item in itens:
        assert "email" not in item
    assert inspetor.id in [item["id"] for item in itens]


# ---------------------------------------------------------------------------
# 8. Status de qualidade por lote sem produto cartesiano
# ---------------------------------------------------------------------------


def test_status_qualidade_sem_produto_cartesiano(db, organizacao, contexto_admin):
    """A consulta de status nao pode multiplicar as linhas de inspecao."""
    from sqlalchemy import event

    fazenda = criar_fazenda(db.session, organizacao)
    lote = criar_lote(db.session, criar_pomar(db.session, fazenda))
    criar_inspecao(db.session, lote)

    engine = db.session.get_bind()
    statements: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _registrar(conn, cursor, statement, parameters, context, executemany):  # type: ignore[no-untyped-def]
        statements.append(statement)

    try:
        from app.services.lote_service import status_qualidade_por_lote

        resultado = status_qualidade_por_lote([lote.id])
    finally:
        event.remove(engine, "before_cursor_execute", _registrar)

    assert lote.id in resultado
    for sql in statements:
        if "inspecao_qualidade" in sql:
            # Um unico FROM: `FROM inspecao_qualidade` (ou `FROM (SELECT ...)`).
            assert sql.count("FROM inspecao_qualidade") <= 1, sql
            assert "), inspecao_qualidade" not in sql, sql


# ---------------------------------------------------------------------------
# 9. Normalizacao do e-mail
# ---------------------------------------------------------------------------


def test_login_ignora_caixa_do_e_mail(app, db, organizacao):
    """O e-mail e unico sem distincao de caixa."""
    usuario = criar_usuario(db.session, email="Caixa.Alta@Exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "FUNCIONARIO")

    cliente = app.test_client()
    resposta = cliente.post(
        "/api/auth/login",
        json={"email": "caixa.alta@exportacate.com.br", "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 201, resposta.get_data(as_text=True)


def test_e_mail_duplicado_por_caixa_e_recusado(client, db, admin):
    """Nao se cria um segundo usuario com o mesmo e-mail em outra caixa."""
    resposta = client.post(
        "/api/usuarios",
        json={
            "nome": "Duplicado",
            "email": admin.email.upper(),
            "senha": "SenhaNova123",
            "papel": "FUNCIONARIO",
        },
    )
    assert resposta.status_code == 409
    assert resposta.get_json()["error"]["code"] == "CONFLICT"
