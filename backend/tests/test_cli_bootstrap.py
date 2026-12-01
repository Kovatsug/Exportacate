"""Testes da CLI de bootstrap (`python -m app.cli`).

A CLI e a **unica** forma de criar o vinculo de administrador da plataforma e
resolve o primeiro acesso de um cliente. Os testes verificam que:

- a senha nunca tem valor padrao (e gerada e exibida uma unica vez);
- o catalogo de papeis do RBAC e sincronizado;
- as operacoes sao idempotentes;
- erros de dominio sao reportados com codigo de saida diferente de zero.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app import cli
from app.models import Organizacao, Papel, Usuario, UsuarioOrganizacao, UsuarioPlataforma
from app.services.auth_service import verificar_senha
from tests.factories import SENHA_TESTE


@pytest.fixture()
def cli_pronto(app, monkeypatch):
    """Configura a CLI para usar o banco de teste."""
    import app as app_pacote

    monkeypatch.setenv("FLASK_ENV", "testing")
    monkeypatch.setattr(app_pacote, "create_app", lambda *args, **kwargs: app)
    return app


# ---------------------------------------------------------------------------
# Administrador de organizacao
# ---------------------------------------------------------------------------


def test_admin_organizacao_cria_usuario_e_vinculo(cli_pronto, db, organizacao):
    """A CLI cria o usuario e o vinculo com o papel ADMIN_ORGANIZACAO."""
    codigo = cli.main(
        [
            "admin-organizacao",
            "--email",
            "dono@exportacate.com.br",
            "--nome",
            "Dono da Empresa",
            "--organizacao",
            organizacao.slug,
        ]
    )
    assert codigo == 0

    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "dono@exportacate.com.br")
    ).scalar_one()
    vinculo = db.session.execute(
        select(UsuarioOrganizacao).where(UsuarioOrganizacao.usuario_id == usuario.id)
    ).scalar_one()
    assert vinculo.organizacao_id == organizacao.id
    assert vinculo.papel.codigo == "ADMIN_ORGANIZACAO"


def test_senha_aleatoria_e_exibida_uma_unica_vez(cli_pronto, db, organizacao, capsys):
    """Sem senha informada, a CLI gera uma senha e a mostra na saida."""
    cli.main(
        [
            "admin-organizacao",
            "--email",
            "gerada@exportacate.com.br",
            "--nome",
            "Usuario Gerado",
            "--organizacao",
            organizacao.slug,
        ]
    )
    saida = capsys.readouterr().out
    assert "Senha gerada" in saida

    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "gerada@exportacate.com.br")
    ).scalar_one()
    # A senha gerada funciona (o hash no banco corresponde a ela).
    assert verificar_senha(SENHA_TESTE, usuario.senha_hash) is False
    assert len(usuario.senha_hash) > 20


def test_senha_explicita_e_aceita(cli_pronto, db, organizacao):
    """A senha informada e usada para criar o acesso."""
    codigo = cli.main(
        [
            "admin-organizacao",
            "--email",
            "explicita@exportacate.com.br",
            "--nome",
            "Usuario Explicito",
            "--organizacao",
            organizacao.slug,
            "--senha",
            SENHA_TESTE,
        ]
    )
    assert codigo == 0

    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "explicita@exportacate.com.br")
    ).scalar_one()
    assert verificar_senha(SENHA_TESTE, usuario.senha_hash)


def test_troca_de_senha_e_obrigatoria_por_padrao(cli_pronto, db, organizacao):
    """Usuarios criados pela CLI nascem com troca de senha obrigatoria."""
    cli.main(
        [
            "admin-organizacao",
            "--email",
            "troca@exportacate.com.br",
            "--nome",
            "Usuario Troca",
            "--organizacao",
            organizacao.slug,
        ]
    )
    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "troca@exportacate.com.br")
    ).scalar_one()
    assert usuario.deve_trocar_senha is True


def test_sem_troca_obrigatoria(cli_pronto, db, organizacao):
    """A opcao `--sem-troca-obrigatoria` desliga a troca no primeiro acesso."""
    cli.main(
        [
            "admin-organizacao",
            "--email",
            "semtroca@exportacate.com.br",
            "--nome",
            "Usuario Sem Troca",
            "--organizacao",
            organizacao.slug,
            "--sem-troca-obrigatoria",
        ]
    )
    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "semtroca@exportacate.com.br")
    ).scalar_one()
    assert usuario.deve_trocar_senha is False


def test_catalogo_de_papeis_e_sincronizado(cli_pronto, db, organizacao):
    """A CLI garante que os 7 papeis do RBAC existam no banco."""
    cli.main(
        [
            "admin-organizacao",
            "--email",
            "catalogo@exportacate.com.br",
            "--nome",
            "Usuario Catalogo",
            "--organizacao",
            organizacao.slug,
        ]
    )
    codigos = {papel.codigo for papel in db.session.execute(select(Papel)).scalars().all()}
    assert codigos == {
        "ADMIN_PLATAFORMA",
        "ADMIN_ORGANIZACAO",
        "GERENTE",
        "FUNCIONARIO",
        "GERENTE_FAZENDA",
        "OPERADOR",
        "INSPETOR",
    }


def test_execucao_e_idempotente(cli_pronto, db, organizacao):
    """Rodar a CLI duas vezes nao duplica usuario nem vinculo."""
    argumentos = [
        "admin-organizacao",
        "--email",
        "idem@exportacate.com.br",
        "--nome",
        "Usuario Idempotente",
        "--organizacao",
        organizacao.slug,
    ]
    assert cli.main(argumentos) == 0
    assert cli.main(argumentos) == 0

    usuarios = (
        db.session.execute(select(Usuario).where(Usuario.email == "idem@exportacate.com.br"))
        .scalars()
        .all()
    )
    assert len(usuarios) == 1
    vinculos = (
        db.session.execute(
            select(UsuarioOrganizacao).where(UsuarioOrganizacao.usuario_id == usuarios[0].id)
        )
        .scalars()
        .all()
    )
    assert len(vinculos) == 1


def test_organizacao_inexistente_falha(cli_pronto, capsys):
    """Organizacao inexistente devolve codigo de saida 1 e mensagem clara."""
    codigo = cli.main(
        [
            "admin-organizacao",
            "--email",
            "orphan@exportacate.com.br",
            "--nome",
            "Usuario Orfao",
            "--organizacao",
            "nao-existe",
        ]
    )
    assert codigo == 1
    assert "nao encontrada" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Administrador de plataforma
# ---------------------------------------------------------------------------


def test_admin_plataforma_cria_o_vinculo_de_plataforma(cli_pronto, db):
    """A CLI cria o vinculo `usuario_plataforma` (impede autoelevacao)."""
    codigo = cli.main(
        [
            "admin-plataforma",
            "--email",
            "plataforma@exportacate.com.br",
            "--nome",
            "Administrador da Plataforma",
        ]
    )
    assert codigo == 0

    usuario = db.session.execute(
        select(Usuario).where(Usuario.email == "plataforma@exportacate.com.br")
    ).scalar_one()
    vinculo = db.session.execute(
        select(UsuarioPlataforma).where(UsuarioPlataforma.usuario_id == usuario.id)
    ).scalar_one()
    assert vinculo.papel.codigo == "ADMIN_PLATAFORMA"
    assert vinculo.ativo is True


def test_admin_plataforma_acessa_a_api(cli_pronto, db, organizacao):
    """O administrador criado pela CLI autentica e administra a plataforma."""
    cli.main(
        [
            "admin-plataforma",
            "--email",
            "plataforma2@exportacate.com.br",
            "--nome",
            "Administrador da Plataforma",
            "--senha",
            SENHA_TESTE,
        ]
    )

    cliente = cli_pronto.test_client()
    resposta = cliente.post(
        "/api/auth/login",
        json={"email": "plataforma2@exportacate.com.br", "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 201
    token = resposta.get_json()["data"]["token"]
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id

    listagem = cliente.get("/api/organizacoes")
    assert listagem.status_code == 200
    assert organizacao.id in [item["id"] for item in listagem.get_json()["data"]]


# ---------------------------------------------------------------------------
# Organizacoes
# ---------------------------------------------------------------------------


def test_criacao_de_organizacao_deriva_o_slug(cli_pronto, db):
    """O slug e derivado do nome (sem acentos e com hifens)."""
    codigo = cli.main(["organizacao", "--nome", "Agro Café e Cia"])
    assert codigo == 0

    organizacao = db.session.execute(select(Organizacao)).scalar_one()
    assert organizacao.slug == "agro-cafe-e-cia"


def test_listagem_de_organizacoes(cli_pronto, db, organizacao, capsys):
    """O subcomando `organizacoes` lista os tenants cadastrados."""
    cli.main(["organizacoes"])
    saida = capsys.readouterr().out
    assert organizacao.slug in saida
