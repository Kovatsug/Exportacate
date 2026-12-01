"""Configuracoes da aplicacao.

Os valores que dependem do ambiente (segredo, banco, CORS e `SQLALCHEMY_ECHO`)
sao resolvidos no momento de `create_app()`, e nao no import do modulo. Assim:

- mudancas no `.env`/nas variaveis de ambiente depois do import ainda valem;
- a validacao de producao sempre checa os valores efetivamente usados;
- `create_app("nome_invalido")` falha com uma mensagem explicita.
"""

import os
import warnings
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# Load .env file if present (for local development). As variaveis ja presentes
# no ambiente do shell tem precedencia (o `load_dotenv` nao sobrescreve).
load_dotenv()

SECRET_KEY_PADRAO = "dev-secret-key-change-in-production"


def _resolve_database_uri() -> str:
    """
    Resolve database URI from environment.
    - Production: expects DATABASE_URL (PostgreSQL)
    - Development: defaults to SQLite in instance/ folder
    """
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        # Support postgres:// URLs (Heroku/Render style) by converting to postgresql://
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)
        return database_url

    # Development fallback: SQLite in instance folder
    instance_path = Path(__file__).resolve().parent.parent.parent / "instance"
    instance_path.mkdir(exist_ok=True)
    return f"sqlite:///{instance_path / 'exportacate.db'}"


def _resolve_cors_origins() -> list[str]:
    """
    Resolve allowed CORS origins from FRONTEND_URL.
    - Production: expects FRONTEND_URL (single origin or comma-separated list)
    - Development: defaults to localhost:3000
    """
    frontend_url = os.environ.get("FRONTEND_URL")
    if frontend_url:
        return [origin.strip() for origin in frontend_url.split(",") if origin.strip()]

    # Development default
    return ["http://localhost:3000", "http://127.0.0.1:3000"]


def _resolve_sql_echo() -> bool:
    """`SQLALCHEMY_ECHO` liga o log de queries (desligado por padrao)."""
    return os.environ.get("SQLALCHEMY_ECHO", "false").lower() == "true"


class Config:
    """Base configuration.

    Os valores abaixo sao apenas padroes: o ambiente e resolvido em
    `resolve_runtime_values()` no momento de criar a aplicacao.
    """

    # Indica que a configuracao e de producao (validacoes mais estritas).
    PRODUCTION = False
    SECRET_KEY = SECRET_KEY_PADRAO
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = False
    CORS_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]

    @classmethod
    def validate_production(cls, config: Mapping[str, Any]) -> None:
        """Valida as exigencias de producao (apenas para a config de producao)."""
        if not cls.PRODUCTION:
            return
        # Check the resolved SECRET_KEY (from .env or environment)
        secret_key = config.get("SECRET_KEY") or ""
        if not secret_key or secret_key == SECRET_KEY_PADRAO:
            raise RuntimeError(
                "SECRET_KEY must be set in production environment. "
                "Generate a secure key with: python -c 'import secrets; print(secrets.token_hex(32))'"
            )
        database_uri = str(config.get("SQLALCHEMY_DATABASE_URI") or "")
        if database_uri.startswith("sqlite"):
            warnings.warn(
                "Using SQLite in production is not recommended. Set DATABASE_URL to PostgreSQL.",
                UserWarning,
                stacklevel=2,
            )
        # Sem `FRONTEND_URL`, as origens do CORS caem no padrao
        # (`localhost:3000`) **com** credenciais: qualquer processo local
        # nessa porta passaria a fazer requisicoes autenticadas na API.
        frontend_url = str(config.get("FRONTEND_URL") or "").strip()
        if not frontend_url:
            raise RuntimeError(
                "FRONTEND_URL must be set in production environment "
                "(comma-separated list of allowed origins)."
            )
        origens = config.get("CORS_ORIGINS") or []
        for origem in origens:
            if "localhost" in str(origem) or "127.0.0.1" in str(origem):
                raise RuntimeError(
                    "CORS_ORIGINS must not contain localhost/127.0.0.1 in production: "
                    "set FRONTEND_URL to the real frontend origin(s)."
                )


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    PRODUCTION = True


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test-secret-key"
    # Em desenvolvimento e testes o token de recuperacao e devolvido na
    # resposta (em producao ele seria enviado por e-mail e nunca exposto).
    EXPOR_TOKEN_RECUPERACAO = True


config = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig,
}


def resolve_runtime_values(config_class: type[Config]) -> dict[str, Any]:
    """Valores dependentes do ambiente, resolvidos na criacao da aplicacao.

    A configuracao de teste nunca le o ambiente: o banco em memoria e o
    placeholder `test-secret-key` sao usados para que a suite nunca toque em
    um banco real.
    """
    if config_class is TestingConfig:
        return {}
    return {
        "SECRET_KEY": os.environ.get("SECRET_KEY") or config_class.SECRET_KEY,
        "SQLALCHEMY_DATABASE_URI": _resolve_database_uri(),
        "SQLALCHEMY_ECHO": _resolve_sql_echo(),
        "CORS_ORIGINS": _resolve_cors_origins(),
        "FRONTEND_URL": os.environ.get("FRONTEND_URL") or "",
    }
