"""Funcoes auxiliares da camada de rotas (HTTP).

As rotas ficam America's thin: leem o payload, delegam ao servico e formatam
a resposta. Nenhuma regra de negocio vive aqui.
"""

from __future__ import annotations

from typing import Any

from flask import jsonify, request
from werkzeug.exceptions import BadRequest, UnsupportedMediaType

from app.exceptions import BadRequestError, UnsupportedMediaTypeError
from app.schemas.validation import require_mapping


def json_body() -> dict[str, Any]:
    """Le o corpo JSON da requisicao, garantindo que seja um objeto.

    Distingue tres-situacoes: JSON invalido (`400 BAD_REQUEST`), Content-Type
    diferente de `application/json` (`415 UNSUPPORTED_MEDIA_TYPE`) e JSON
    valido que nao e um objeto (`400 VALIDATION_ERROR`).
    """
    try:
        payload = request.get_json(silent=False)
    except BadRequest as exc:
        raise BadRequestError("Corpo JSON invalido.") from exc
    except UnsupportedMediaType as exc:
        raise UnsupportedMediaTypeError("Content-Type deve ser application/json.") from exc
    return require_mapping(payload)


def ok(data: Any = None, *, meta: dict[str, Any] | None = None, status: int = 200):
    """Resposta de sucesso no envelope padrao da API."""
    corpo: dict[str, Any] = {"data": data}
    if meta is not None:
        corpo["meta"] = meta
    return jsonify(corpo), status


def criado(data: Any = None, *, meta: dict[str, Any] | None = None):
    """Resposta 201 de recurso criado."""
    return ok(data, meta=meta, status=201)


def sem_conteudo():
    """Resposta 204 sem corpo."""
    return "", 204
