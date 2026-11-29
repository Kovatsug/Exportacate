"""Pytest configuration and fixtures for Exportacate backend tests."""

import sys
from pathlib import Path

import pytest
from flask import Flask
from flask_sqlalchemy import SQLAlchemy

# Add backend to path for imports
backend_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_root))

from app import create_app  # noqa: E402
from app import db as _db  # noqa: E402
from app.config import TestingConfig  # noqa: E402,F401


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
def client(app: Flask):
    """Create a test client."""
    return app.test_client()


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
    limpar_banco(db)
    yield
    db.session.rollback()
    limpar_banco(db)
