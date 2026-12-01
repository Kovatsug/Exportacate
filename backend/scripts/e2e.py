"""Ambiente deterministico para os testes E2E (Playwright).

Este script **nao** faz parte da aplicacao: ele apenas prepara um banco
isolado (SQLite) com os dados que os testes E2E precisam e, opcionalmente,
sobe a API.

Executar a partir de ``backend/``::

    # apenas preparar o banco
    DATABASE_URL=sqlite:///instance/e2e.db poetry run python scripts/e2e.py

    # preparar e servir a API em http://127.0.0.1:5000
    DATABASE_URL=sqlite:///instance/e2e.db poetry run python scripts/e2e.py --serve

Os dados sao deterministicos (emails e senhas fixos) para que os testes
possam fazer login sem magic numbers espalhados pelo codigo.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

# O `backend/` precisa estar no `sys.path` para importar `app` e `tests`.
RAIZ_BACKEND = Path(__file__).resolve().parent.parent
if str(RAIZ_BACKEND) not in sys.path:
    sys.path.insert(0, str(RAIZ_BACKEND))

#: Senha usada pelos usuarios do E2E (cumpre a politica minima).
SENHA_E2E = "SenhaTeste123"

#: Usuarios criados para os testes.
USUARIOS_E2E = {
    "alpha": "e2e-alpha@exportacate.com.br",
    "beta": "e2e-beta@exportacate.com.br",
    "dual": "e2e-dual@exportacate.com.br",
    "plataforma": "e2e-plataforma@exportacate.com.br",
}

#: Nome do cliente exclusivo de cada organizacao.
CLIENTE_ALPHA = "Cliente Exclusivo Alpha"
CLIENTE_BETA = "Cliente Exclusivo Beta"


def _caminho_banco(app: Any) -> Path | None:
    """Caminho do arquivo SQLite usado pela aplicacao (ou `None`).

    O Flask-SQLAlchemy resolve os caminhos **relativos** do SQLite a
    partir de `app.instance_path` — por isso o caminho e calculado aqui da
    mesma forma, para que o arquivo apagado seja exatamente o usado pela
    API.
    """
    uri = str(app.config.get("SQLALCHEMY_DATABASE_URI", ""))
    prefixo = "sqlite:///"
    if not uri.startswith(prefixo):
        return None
    bruto = uri[len(prefixo) :]
    if bruto in ("", ":memory:"):
        return None
    caminho = Path(bruto)
    if not caminho.is_absolute():
        caminho = Path(app.instance_path) / caminho
    return caminho


def _apagar_banco(app: Any) -> None:
    """Remove o arquivo do banco (o E2E sempre comeca do zero)."""
    caminho = _caminho_banco(app)
    if caminho is None:
        return
    caminho.parent.mkdir(parents=True, exist_ok=True)
    for sufixo in ("", "-wal", "-shm"):
        arquivo = Path(str(caminho) + sufixo)
        if arquivo.exists():
            arquivo.unlink()


def _organizacao(session: Any, nome: str, slug: str, documento: str) -> Any:
    """Cria a organizacao do E2E (ou reaproveita a existente)."""
    from sqlalchemy import select

    from app.models import Organizacao

    existente = (
        session.execute(select(Organizacao).where(Organizacao.slug == slug)).scalars().first()
    )
    if existente is not None:
        return existente
    organizacao = Organizacao(nome=nome, slug=slug, documento=documento, ativo=True)
    session.add(organizacao)
    session.commit()
    return organizacao


def _cliente(session: Any, organizacao: Any, nome: str) -> Any:
    """Cria o cliente exclusivo da organizacao (ou reaproveita)."""
    from sqlalchemy import select

    from app.models import ClienteImportador

    existente = (
        session.execute(
            select(ClienteImportador).where(
                ClienteImportador.organizacao_id == organizacao.id,
                ClienteImportador.nome == nome,
            )
        )
        .scalars()
        .first()
    )
    if existente is not None:
        return existente
    cliente = ClienteImportador(
        organizacao_id=organizacao.id,
        nome=nome,
        pais="Estados Unidos",
        contato_nome="Contato E2E",
        contato_email="contato@e2e.exemplo.com",
        contato_telefone="+1 555 0100",
        endereco="123 E2E Street",
    )
    session.add(cliente)
    session.commit()
    return cliente


def semear(session: Any) -> None:
    """Cria os dados deterministicos do E2E."""
    from app.services.usuario_service import UsuarioService
    from tests.factories import criar_usuario, vincular_organizacao

    # Catalogo de papeis do RBAC.
    UsuarioService.sincronizar_catalogo_papeis()

    alpha = _organizacao(session, "E2E Organizacao Alpha", "e2e-alpha", "CNPJ 000000000001")
    beta = _organizacao(session, "E2E Organizacao Beta", "e2e-beta", "CNPJ 000000000002")

    _cliente(session, alpha, CLIENTE_ALPHA)
    _cliente(session, beta, CLIENTE_BETA)

    def _usuario(email: str, nome: str) -> Any:
        from sqlalchemy import select

        from app.models import Usuario

        existente = session.execute(select(Usuario).where(Usuario.email == email)).scalars().first()
        if existente is not None:
            return existente
        return criar_usuario(
            session,
            nome=nome,
            email=email,
            senha=SENHA_E2E,
            deve_trocar_senha=False,
        )

    _usuario(USUARIOS_E2E["alpha"], "Usuario Alpha")
    _usuario(USUARIOS_E2E["beta"], "Usuario Beta")
    _usuario(USUARIOS_E2E["dual"], "Usuario Dual")

    vincular_organizacao(session, _usuario(USUARIOS_E2E["alpha"], "Usuario Alpha"), alpha)
    vincular_organizacao(session, _usuario(USUARIOS_E2E["beta"], "Usuario Beta"), beta)

    # O usuario "dual" participa das **duas** organizacoes (troca de tenant).
    dual = _usuario(USUARIOS_E2E["dual"], "Usuario Dual")
    vincular_organizacao(session, dual, alpha)
    vincular_organizacao(session, dual, beta)

    # Administrador da plataforma (administra qualquer tenant).
    from sqlalchemy import select

    from app.models import Usuario, UsuarioPlataforma

    plataforma = (
        session.execute(select(Usuario).where(Usuario.email == USUARIOS_E2E["plataforma"]))
        .scalars()
        .first()
    )
    if plataforma is None:
        plataforma = _usuario(USUARIOS_E2E["plataforma"], "Admin Plataforma")
    vinculo = (
        session.execute(
            select(UsuarioPlataforma).where(UsuarioPlataforma.usuario_id == plataforma.id)
        )
        .scalars()
        .first()
    )
    if vinculo is None:
        from app.models import Papel

        papel = (
            session.execute(select(Papel).where(Papel.codigo == "ADMIN_PLATAFORMA"))
            .scalars()
            .first()
        )
        if papel is None:
            raise RuntimeError("Papel ADMIN_PLATAFORMA ausente no catalogo.")
        session.add(
            UsuarioPlataforma(
                usuario_id=plataforma.id,
                papel_id=papel.id,
                ativo=True,
            )
        )
        session.commit()


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada."""
    parser = argparse.ArgumentParser(description="Ambiente dos testes E2E.")
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Sobe a API apos preparar o banco.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "5000")),
        help="Porta da API (quando `--serve`).",
    )
    args = parser.parse_args(argv)

    from app import create_app, db

    app = create_app("development")
    _apagar_banco(app)

    with app.app_context():
        db.create_all()
        semear(db.session)

    if not args.serve:
        print("Banco do E2E preparado.")  # noqa: T201
        return 0

    print(f"API do E2E em http://127.0.0.1:{args.port}")  # noqa: T201
    app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
