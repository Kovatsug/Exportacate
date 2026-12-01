"""Pytest configuration and fixtures for Exportacate backend tests.

O sistema e multi-tenant com autenticacao: por isso o cliente de teste
padrao (`client`) ja esta **autenticado** como administrador da organizacao
de teste, e as requisicoes ja carregam o cabecalho `X-Organizacao-Id`.

Fixtures disponiveis:

- `client`: cliente HTTP autenticado como admin da organizacao padrao;
- `client_anonimo`: cliente HTTP sem credenciais (para testar 401);
- `organizacao`: organizacao de teste;
- `admin`: usuario administrador da organizacao de teste;
- `token_admin`: token da sessao do admin;
- `contexto_admin`: contexto de acesso para chamadas diretas aos servicos;
- `db`: sessao do banco.
"""

import sys
from pathlib import Path

import pytest
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import select

# Add backend to path for imports
backend_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_root))

from app import create_app  # noqa: E402
from app import db as _db  # noqa: E402
from app.config import TestingConfig  # noqa: E402,F401
from app.models import Organizacao, Usuario  # noqa: E402
from tests.factories import (  # noqa: E402
    SENHA_TESTE,
    criar_usuario,
    organizacao_padrao,
    vincular_organizacao,
)


@pytest.fixture(scope="session")
def app() -> Flask:
    """Create a Flask app for testing (SQLite em memoria)."""
    flask_app = create_app("testing")
    with flask_app.app_context():
        _db.create_all()
        yield flask_app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture(scope="function")
def db(app: Flask) -> SQLAlchemy:
    """Provide the database for tests."""
    with app.app_context():
        yield _db


def limpar_banco(database: SQLAlchemy) -> None:
    """Remove todos os registros de todas as tabelas (sem dropar schema)."""
    database.session.rollback()
    for tabela in reversed(database.metadata.sorted_tables):
        database.session.execute(tabela.delete())
    database.session.commit()


@pytest.fixture(scope="function", autouse=True)
def _banco_limpo(db: SQLAlchemy):
    """Garante que cada teste comece (e termine) com o banco vazio."""
    from app.auth.contexto import limpar_contexto

    limpar_contexto()
    limpar_banco(db)
    yield
    db.session.rollback()
    limpar_banco(db)
    limpar_contexto()


@pytest.fixture(scope="function")
def organizacao(db: SQLAlchemy) -> Organizacao:
    """Organizacao de teste (tenant principal)."""
    org = organizacao_padrao(db.session)
    return org


@pytest.fixture(scope="function")
def admin(db: SQLAlchemy, organizacao: Organizacao) -> Usuario:
    """Usuario administrador da organizacao de teste."""
    usuario = criar_usuario(
        db.session,
        nome="Administrador Teste",
        email="admin@exportacate.com.br",
    )
    vincular_organizacao(db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    return usuario


@pytest.fixture(scope="function")
def token_admin(app: Flask, db: SQLAlchemy, admin: Usuario) -> str:
    """Token da sessao do administrador (para uso direto no cabecalho)."""
    with app.app_context():
        from app.services.auth_service import AuthService

        _usuario, token = AuthService.login("admin@exportacate.com.br", SENHA_TESTE)
        return token


@pytest.fixture(scope="function")
def contexto_admin(db: SQLAlchemy, admin: Usuario, organizacao: Organizacao):
    """Define o contexto de acesso para chamadas **diretas** aos servicos.

    As rotas HTTP montam o contexto automaticamente; testes que chamam um
    servico sem passar pela HTTP precisam deste fixture.
    """
    from app.auth.contexto import ContextoAcesso, definir_contexto, limpar_contexto
    from app.auth.permissions import permissoes_do_papel
    from app.models import UsuarioOrganizacao

    vinculo = db.session.execute(
        select(UsuarioOrganizacao).where(
            UsuarioOrganizacao.usuario_id == admin.id,
            UsuarioOrganizacao.organizacao_id == organizacao.id,
        )
    ).scalar_one()
    definir_contexto(
        ContextoAcesso(
            usuario=admin,
            organizacao=organizacao,
            organizacoes=(organizacao,),
            vinculo_organizacao=vinculo,
            permissoes=frozenset(permissoes_do_papel("ADMIN_ORGANIZACAO")),
            fazendas_visiveis=None,
        )
    )
    yield
    limpar_contexto()


@pytest.fixture(scope="function")
def client(app: Flask, db: SQLAlchemy, admin: Usuario, organizacao: Organizacao):
    """Cliente HTTP autenticado como administrador da organizacao."""
    cliente = app.test_client()
    resposta = cliente.post(
        "/api/auth/login",
        json={"email": "admin@exportacate.com.br", "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 201, resposta.get_data(as_text=True)
    token = resposta.get_json()["data"]["token"]
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
    return cliente


@pytest.fixture(scope="function")
def client_anonimo(app: Flask):
    """Cliente HTTP sem credenciais."""
    return app.test_client()
