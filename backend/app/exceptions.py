"""Excecoes de dominio do Exportacate.

As rotas convertem estas excecoes em respostas JSON padronizadas (ver
`app/__init__.py`). Os servicos NAO conhecem HTTP: eles apenas lancam
excecoes de dominio.
"""

from __future__ import annotations

from typing import Any


class ExportacateError(Exception):
    """Erro de dominio base."""

    status_code: int = 400
    code: str = "ERRO_DOMINIO"

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, Any] = details or {}
        if code:
            self.code = code

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            payload["details"] = self.details
        return payload


class ValidationError(ExportacateError):
    """Payload invalido (camada de schemas)."""

    status_code = 400
    code = "VALIDATION_ERROR"


class BadRequestError(ExportacateError):
    """Requisicao malformada (JSON invalido nao pode ser interpretado)."""

    status_code = 400
    code = "BAD_REQUEST"


class UnsupportedMediaTypeError(ExportacateError):
    """Content-Type da requisicao nao e suportado (esperado application/json)."""

    status_code = 415
    code = "UNSUPPORTED_MEDIA_TYPE"


class NotFoundError(ExportacateError):
    """Entidade nao encontrada."""

    status_code = 404
    code = "NOT_FOUND"


class ConflictError(ExportacateError):
    """Conflito de unicidade ou estado atual incompativel com a operacao."""

    status_code = 409
    code = "CONFLICT"


class BusinessRuleError(ExportacateError):
    """Operacao que viola uma regra de negocio do dominio."""

    status_code = 422
    code = "BUSINESS_RULE_ERROR"


class AuthenticationError(ExportacateError):
    """Credenciais ausentes ou invalidas."""

    status_code = 401
    code = "UNAUTHORIZED"


class AuthorizationError(ExportacateError):
    """Operacao nao permitida para o solicitante autenticado."""

    status_code = 403
    code = "FORBIDDEN"
