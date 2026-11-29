"""Validadores de entrada da camada de schemas.

Objetivo: normalizar e validar payloads HTTP antes que eles cheguem aos
servicos de dominio. Todas as funcoes levantam `ValidationError`, que a
aplicacao converte em HTTP 400 com o campo invalido em `error.details`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Literal, TypeVar, cast, overload

from app.exceptions import ValidationError

E = TypeVar("E", bound=Enum)

_MISSING = object()


def _fail(field: str, message: str) -> None:
    raise ValidationError(message, details={field: message})


def require_mapping(payload: Any) -> dict[str, Any]:
    """Garante que o corpo da requisicao e um objeto JSON."""
    if payload is None:
        _fail("body", "Corpo da requisicao deve ser um objeto JSON.")
    if not isinstance(payload, Mapping):
        _fail("body", "Corpo da requisicao deve ser um objeto JSON.")
    return dict(payload)


def reject_unknown(data: Mapping[str, Any], allowed: Iterable[str]) -> None:
    """Rejeita campos desconhecidos no payload (evita erros silenciosos)."""
    permitidos = set(allowed)
    desconhecidos = sorted(set(data) - permitidos)
    if desconhecidos:
        _fail(
            desconhecidos[0],
            f"Campo desconhecido '{desconhecidos[0]}'. "
            f"Campos aceitos: {', '.join(sorted(permitidos))}.",
        )


def _raw(data: Mapping[str, Any], field: str) -> Any:
    return data.get(field, _MISSING)


@overload
def get_str(
    data: Mapping[str, Any],
    field: str,
    *,
    required: Literal[True] = True,
    default: None = None,
    min_length: int = 1,
    max_length: int | None = None,
    choices: Iterable[str] | None = None,
    strip: bool = True,
    nullable: bool = False,
) -> str: ...


@overload
def get_str(
    data: Mapping[str, Any],
    field: str,
    *,
    required: Literal[False],
    default: str | None = None,
    min_length: int = 1,
    max_length: int | None = None,
    choices: Iterable[str] | None = None,
    strip: bool = True,
    nullable: bool = False,
) -> str | None: ...


def get_str(
    data: Mapping[str, Any],
    field: str,
    *,
    required: bool = True,
    default: str | None = None,
    min_length: int = 1,
    max_length: int | None = None,
    choices: Iterable[str] | None = None,
    strip: bool = True,
    nullable: bool = False,
) -> str | None:
    """Le e valida um campo textual."""
    valor = _raw(data, field)
    if valor is _MISSING:
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if valor is None:
        if nullable:
            return None
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if not isinstance(valor, str):
        _fail(field, f"Campo '{field}' deve ser texto.")
    texto = cast(str, valor)
    texto = texto.strip() if strip else texto
    if len(texto) < min_length:
        _fail(field, f"Campo '{field}' deve ter ao menos {min_length} caractere(s).")
    if max_length is not None and len(texto) > max_length:
        _fail(field, f"Campo '{field}' deve ter no maximo {max_length} caractere(s).")
    if choices is not None:
        opcoes = list(choices)
        if texto not in opcoes:
            _fail(field, f"Campo '{field}' deve ser um de: {', '.join(opcoes)}.")
    return texto


@overload
def get_int(
    data: Mapping[str, Any],
    field: str,
    *,
    required: Literal[True] = True,
    default: None = None,
    min_value: int | None = None,
    max_value: int | None = None,
    nullable: bool = False,
) -> int: ...


@overload
def get_int(
    data: Mapping[str, Any],
    field: str,
    *,
    required: Literal[False],
    default: int | None = None,
    min_value: int | None = None,
    max_value: int | None = None,
    nullable: bool = False,
) -> int | None: ...


def get_int(
    data: Mapping[str, Any],
    field: str,
    *,
    required: bool = True,
    default: int | None = None,
    min_value: int | None = None,
    max_value: int | None = None,
    nullable: bool = False,
) -> int | None:
    """Le e valida um campo inteiro."""
    valor = _raw(data, field)
    if valor is _MISSING:
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if valor is None:
        if nullable:
            return None
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if isinstance(valor, bool) or not isinstance(valor, (int, str)):
        _fail(field, f"Campo '{field}' deve ser um numero inteiro.")
    try:
        numero = int(str(valor).strip())
    except (TypeError, ValueError):
        _fail(field, f"Campo '{field}' deve ser um numero inteiro.")
    if min_value is not None and numero < min_value:
        _fail(field, f"Campo '{field}' deve ser maior ou igual a {min_value}.")
    if max_value is not None and numero > max_value:
        _fail(field, f"Campo '{field}' deve ser menor ou igual a {max_value}.")
    return numero


@overload
def get_decimal(
    data: Mapping[str, Any],
    field: str,
    *,
    required: Literal[True] = True,
    default: None = None,
    min_value: str | int | float | Decimal | None = None,
    max_value: str | int | float | Decimal | None = None,
    decimal_places: int | None = 2,
    nullable: bool = False,
) -> Decimal: ...


@overload
def get_decimal(
    data: Mapping[str, Any],
    field: str,
    *,
    required: Literal[False],
    default: Decimal | None = None,
    min_value: str | int | float | Decimal | None = None,
    max_value: str | int | float | Decimal | None = None,
    decimal_places: int | None = 2,
    nullable: bool = False,
) -> Decimal | None: ...


def get_decimal(
    data: Mapping[str, Any],
    field: str,
    *,
    required: bool = True,
    default: Decimal | None = None,
    min_value: str | int | float | Decimal | None = None,
    max_value: str | int | float | Decimal | None = None,
    decimal_places: int | None = 2,
    nullable: bool = False,
) -> Decimal | None:
    """Le e valida um campo numerico decimal (pesos, quantidades, valores)."""
    valor = _raw(data, field)
    if valor is _MISSING:
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if valor is None:
        if nullable:
            return None
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if isinstance(valor, bool):
        _fail(field, f"Campo '{field}' deve ser um numero.")
    if isinstance(valor, float):
        # Evita perder precisao ao converter float binario para Decimal.
        valor = repr(valor)
    try:
        numero = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError, AttributeError):
        _fail(field, f"Campo '{field}' deve ser um numero.")
        return None  # pragma: no cover - _fail sempre levanta
    if not numero.is_finite():
        _fail(field, f"Campo '{field}' deve ser um numero finito.")
    if decimal_places is not None:
        try:
            numero = numero.quantize(Decimal(1).scaleb(-decimal_places))
        except (InvalidOperation, ValueError):
            # Valores com precisao acima do limite do Decimal (ex.: "1e100")
            # sao payload invalido, nao erro interno.
            _fail(field, f"Campo '{field}' deve ser um numero valido.")
    if min_value is not None and numero < Decimal(str(min_value)):
        _fail(field, f"Campo '{field}' deve ser maior ou igual a {min_value}.")
    if max_value is not None and numero > Decimal(str(max_value)):
        _fail(field, f"Campo '{field}' deve ser menor ou igual a {max_value}.")
    return numero


def get_url(
    data: Mapping[str, Any],
    field: str,
    *,
    required: bool = True,
    default: str | None = None,
    max_length: int | None = None,
    nullable: bool = False,
) -> str | None:
    """Le e valida uma URL externa (apenas `http`/`https`).

    Restringir o esquema evita que a URL seja usada como vetor de XSS
    (ex.: `javascript:alert(1)`) quando o frontend a renderiza como link.
    """
    valor = _raw(data, field)
    if valor is _MISSING:
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if valor is None:
        if nullable:
            return None
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if not isinstance(valor, str):
        _fail(field, f"Campo '{field}' deve ser uma URL.")
        return None  # pragma: no cover - _fail sempre levanta
    texto = valor.strip()
    if not texto:
        _fail(field, f"Campo '{field}' e obrigatorio.")
    if not texto.lower().startswith(("http://", "https://")):
        _fail(field, f"Campo '{field}' deve ser uma URL iniciada por http:// ou https://.")
    if max_length is not None and len(texto) > max_length:
        _fail(field, f"Campo '{field}' deve ter no maximo {max_length} caracteres.")
    return texto


@overload
def get_date(
    data: Mapping[str, Any],
    field: str,
    *,
    required: Literal[True] = True,
    default: None = None,
    nullable: bool = False,
) -> date: ...


@overload
def get_date(
    data: Mapping[str, Any],
    field: str,
    *,
    required: Literal[False],
    default: date | None = None,
    nullable: bool = False,
) -> date | None: ...


def get_date(
    data: Mapping[str, Any],
    field: str,
    *,
    required: bool = True,
    default: date | None = None,
    nullable: bool = False,
) -> date | None:
    """Le e valida um campo de data (YYYY-MM-DD)."""
    valor = _raw(data, field)
    if valor is _MISSING:
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if valor is None:
        if nullable:
            return None
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        texto = valor.strip()
        for formato in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(texto, formato).date()
            except ValueError:
                continue
    _fail(field, f"Campo '{field}' deve ser uma data no formato YYYY-MM-DD.")
    return None  # pragma: no cover - _fail sempre levanta


@overload
def get_enum(
    data: Mapping[str, Any],
    field: str,
    enum_cls: type[E],
    *,
    required: Literal[True] = True,
    default: None = None,
) -> E: ...


@overload
def get_enum(
    data: Mapping[str, Any],
    field: str,
    enum_cls: type[E],
    *,
    required: Literal[False],
    default: E | None = None,
) -> E | None: ...


def get_enum(
    data: Mapping[str, Any],
    field: str,
    enum_cls: type[E],
    *,
    required: bool = True,
    default: E | None = None,
) -> E | None:
    """Le e valida um campo de enumeracao (case-insensitive)."""
    valor = _raw(data, field)
    if valor is _MISSING:
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if valor is None:
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if isinstance(valor, enum_cls):
        return valor
    if not isinstance(valor, str):
        _fail(field, f"Campo '{field}' deve ser um valor de enumeracao.")
    try:
        return enum_cls(valor.strip().upper())
    except ValueError:
        opcoes = ", ".join(item.value for item in enum_cls)
        _fail(field, f"Campo '{field}' deve ser um de: {opcoes}.")
        return None  # pragma: no cover - _fail sempre levanta


def get_bool(
    data: Mapping[str, Any],
    field: str,
    *,
    required: bool = False,
    default: bool = False,
) -> bool:
    """Le e valida um campo booleano."""
    valor = _raw(data, field)
    if valor is _MISSING or valor is None:
        if required:
            _fail(field, f"Campo '{field}' e obrigatorio.")
        return default
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, str):
        texto = valor.strip().lower()
        if texto in {"true", "1", "sim", "yes"}:
            return True
        if texto in {"false", "0", "nao", "no"}:
            return False
    if isinstance(valor, int):
        return bool(valor)
    _fail(field, f"Campo '{field}' deve ser booleano.")
    return default  # pragma: no cover - _fail sempre levanta


def optional_id(data: Mapping[str, Any], field: str) -> str | None:
    """Le um UUID/identificador textual opcional."""
    return get_str(data, field, required=False, default=None, max_length=36)
