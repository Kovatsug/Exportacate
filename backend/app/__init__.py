"""Factory da aplicacao Flask do Exportacate."""

from __future__ import annotations

import os

from flask import Flask, jsonify
from flask_cors import CORS
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from .config import config, resolve_runtime_values
from .exceptions import ExportacateError
from .models.base import Base
from .sessao_orm import SessaoComEscopo

#: `SessaoComEscopo` fecha a brecha do `Session.get()`: um objeto ja
#: carregado no *identity map* nao passa pelo SQL emitido (e, portanto,
#: pelo filtro automatico de tenant) — ver `app/sessao_orm.py`.
db = SQLAlchemy(model_class=Base, session_options={"class_": SessaoComEscopo})
migrate = Migrate()

#: O listener de PRAGMA e global (nivel de classe `Engine`): registra-lo uma
#: unica vez evita duplicar o listener a cada `create_app()` (o que faria o
#: PRAGMA rodar N vezes por conexao).
_PRAGMA_SQLITE_REGISTRADO = False


def create_app(config_name: str | None = None, *, database_uri: str | None = None) -> Flask:
    """Cria e configura a aplicacao Flask.

    `database_uri` sobrescreve a URI do banco (usado pela suite de testes
    de concorrencia, que precisa de um banco **exclusivo** com conexoes
    separadas por thread).
    """
    if config_name is None:
        config_name = os.environ.get("FLASK_ENV", "default")

    config_class = config.get(config_name)
    if config_class is None:
        raise ValueError(
            f"Configuracao invalida: '{config_name}'. Use uma de: {', '.join(sorted(config))}."
        )

    app = Flask(__name__)
    app.config.from_object(config_class)
    # Valores do ambiente resolvidos agora (e nao no import do modulo).
    app.config.update(resolve_runtime_values(config_class))
    if database_uri:
        app.config["SQLALCHEMY_DATABASE_URI"] = database_uri

    # Validate production settings (com os valores efetivamente usados)
    config_class.validate_production(app.config)

    db.init_app(app)
    migrate.init_app(app, db)

    # O SQLite nao aplica chaves estrangeiras por padrao: sem esta opcao, as
    # FKs compostas `(id, organizacao_id)` — que recusam vinculos entre
    # organizacoes diferentes — seriam apenas convencoes.
    _habilitar_fks_sqlite(app)

    # Configure CORS with restricted origins
    cors_origins = app.config.get("CORS_ORIGINS", ["http://localhost:3000"])
    CORS(app, origins=cors_origins, supports_credentials=True)

    # Import models to register them with SQLAlchemy
    from . import models  # noqa: F401

    # Register blueprints (routes)
    from .routes import api_bp

    app.register_blueprint(api_bp, url_prefix="/api")

    _registrar_ciclo_de_acesso(app)
    _registrar_handlers(app)

    @app.route("/health")
    def health_check():
        return {"status": "ok", "service": "exportacate-api"}

    return app


def _habilitar_fks_sqlite(app: Flask) -> None:
    """Liga `PRAGMA foreign_keys=ON` em todas as conexoes SQLite.

    Sem isso, o SQLite aceita escrever orfaos e vinculos entre
    organizacoes diferentes — justamente o que as FKs compostas existem
    para impedir. Em PostgreSQL a constraint ja e aplicada nativamente.

    O listener e registrado **uma unica vez** por processo: `create_app()`
    pode ser chamado varias vezes (testes, CLI) e o registro repetido
    executaria o PRAGMA N vezes por conexao.
    """
    global _PRAGMA_SQLITE_REGISTRADO
    if _PRAGMA_SQLITE_REGISTRADO:
        return
    _PRAGMA_SQLITE_REGISTRADO = True

    @event.listens_for(Engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        if type(dbapi_connection).__module__.startswith("sqlite3"):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()


def _registrar_ciclo_de_acesso(app: Flask) -> None:
    """Monta o contexto de acesso antes da requisicao e o limpa ao final.

    O contexto (usuario, organizacao ativa, permissoes e fazendas visiveis)
    e o que permite aos servicos aplicarem o escopo de tenant **sem**
    depender do objeto `flask.request`.
    """
    from flask import g

    from .auth.contexto import limpar_contexto
    from .auth.http import carregar_contexto

    @app.before_request
    def _carregar_contexto():  # type: ignore[misc]
        # Os tokens permitem restaurar (no teardown) o contexto que existia
        # antes da requisicao — um contexto de CLI/job nao e destruido.
        g.exportacate_contexto = carregar_contexto()

    @app.teardown_request
    def _limpar_contexto_requisicao(_exc):  # type: ignore[misc]
        # O contexto de acesso pertence a **requisicao**, e nao ao app
        # context: `teardown_appcontext` so roda quando o app context e
        # descartado — e ele pode sobreviver a requisicao (testes, CLI,
        # workers que mantem o contexto aberto). Nesse caso o contexto
        # vazaria para a requisicao seguinte. `teardown_request` roda uma
        # vez por requisicao, sempre.
        contexto = g.pop("exportacate_contexto", None)
        if contexto is not None:
            contexto.restaurar()

    @app.teardown_appcontext
    def _limpar_contexto_app(_exc):  # type: ignore[misc]
        # App context encerrado **sem** requisicao (CLI/job): nao ha
        # contexto anterior a restaurar — o contexto e apenas apagado.
        contexto = g.pop("exportacate_contexto", None)
        if contexto is not None:
            contexto.restaurar()
        else:
            limpar_contexto()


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
