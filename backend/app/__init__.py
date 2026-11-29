"""Factory da aplicacao Flask do Exportacate."""

from __future__ import annotations

import os

from flask import Flask, jsonify
from flask_cors import CORS
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from .config import config, resolve_runtime_values
from .exceptions import ExportacateError
from .models.base import Base

db = SQLAlchemy(model_class=Base)
migrate = Migrate()


def create_app(config_name: str | None = None) -> Flask:
    """Cria e configura a aplicacao Flask."""
    if config_name is None:
        config_name = os.environ.get("FLASK_ENV", "default")

    config_class = config.get(config_name)
    if config_class is None:
        raise ValueError(
            f"Configuracao invalida: '{config_name}'. " f"Use uma de: {', '.join(sorted(config))}."
        )

    app = Flask(__name__)
    app.config.from_object(config_class)
    # Valores do ambiente resolvidos agora (e nao no import do modulo).
    app.config.update(resolve_runtime_values(config_class))

    # Validate production settings (com os valores efetivamente usados)
    config_class.validate_production(app.config)

    db.init_app(app)
    migrate.init_app(app, db)

    # Configure CORS with restricted origins
    cors_origins = app.config.get("CORS_ORIGINS", ["http://localhost:3000"])
    CORS(app, origins=cors_origins, supports_credentials=True)

    # Import models to register them with SQLAlchemy
    from . import models  # noqa: F401

    # Register blueprints (routes)
    from .routes import api_bp

    app.register_blueprint(api_bp, url_prefix="/api")

    _registrar_handlers(app)

    @app.route("/health")
    def health_check():
        return {"status": "ok", "service": "exportacate-api"}

    return app


def _registrar_handlers(app: Flask) -> None:
    """Registra handlers de erro que padronizam as respostas JSON da API."""

    # Mensagens padronizadas para os erros HTTP mais comuns (o Flask usa
    # descrições em ingles por padrao).
    mensagens_http: dict[int, tuple[str, str]] = {
        400: ("BAD_REQUEST", "Requisicao invalida."),
        401: ("UNAUTHORIZED", "Autenticacao necessaria."),
        403: ("FORBIDDEN", "Operacao nao permitida."),
        404: ("NOT_FOUND", "Recurso nao encontrado."),
        405: ("METHOD_NOT_ALLOWED", "Metodo nao permitido para este recurso."),
        406: ("NOT_ACCEPTABLE", "Formato de resposta nao aceito."),
        409: ("CONFLICT", "Conflito de estado ou de unicidade."),
        413: ("PAYLOAD_TOO_LARGE", "Corpo da requisicao excede o limite permitido."),
        415: ("UNSUPPORTED_MEDIA_TYPE", "Content-Type nao suportado."),
        422: ("BUSINESS_RULE_ERROR", "Regra de negocio violada."),
        429: ("TOO_MANY_REQUESTS", "Muitas requisicoes. Tente novamente em instantes."),
    }

    @app.errorhandler(ExportacateError)
    def _handle_domain_error(error: ExportacateError):
        db.session.rollback()
        return jsonify({"error": error.to_dict()}), error.status_code

    @app.errorhandler(HTTPException)
    def _handle_http_error(error: HTTPException):
        db.session.rollback()
        status = error.code or 500
        codigo, mensagem = mensagens_http.get(status, ("HTTP_ERROR", error.description))
        return jsonify({"error": {"code": codigo, "message": mensagem}}), status

    @app.errorhandler(IntegrityError)
    def _handle_integrity_error(error: IntegrityError):
        db.session.rollback()
        app.logger.warning("Violacao de integridade recusada: %s", error)
        return (
            jsonify(
                {
                    "error": {
                        "code": "CONFLICT",
                        "message": "Operacao viola uma restricao de integridade do banco de dados.",
                    }
                }
            ),
            409,
        )

    @app.errorhandler(Exception)
    def _handle_unexpected_error(error: Exception):
        db.session.rollback()
        app.logger.exception("Erro interno inesperado: %s", error)
        return (
            jsonify(
                {
                    "error": {
                        "code": "INTERNAL_SERVER_ERROR",
                        "message": "Erro interno inesperado.",
                    }
                }
            ),
            500,
        )
