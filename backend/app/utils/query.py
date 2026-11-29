"""Utilitarios de consulta: paginacao, ordenacao e filtros segura.

Objetivo: manter as rotas livres de SQL e garantir que paginacao, ordenacao e
filtros sejam consistentes em todos os endpoints.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import InstrumentedAttribute

from app.exceptions import ValidationError

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

T = TypeVar("T")


def parse_pagination(args: Mapping[str, str]) -> tuple[int, int]:
    """Interpreta `page` e `per_page` da query string."""
    page = _parse_int(args.get("page"), default=1, field="page")
    per_page = _parse_int(args.get("per_page"), default=DEFAULT_PAGE_SIZE, field="per_page")
    if page < 1:
        raise ValidationError(
            "Parametro 'page' deve ser maior ou igual a 1.", details={"page": "Valor invalido."}
        )
    if per_page < 1:
        raise ValidationError(
            "Parametro 'per_page' deve ser maior ou igual a 1.",
            details={"per_page": "Valor invalido."},
        )
    if per_page > MAX_PAGE_SIZE:
        raise ValidationError(
            f"Parametro 'per_page' deve ser no maximo {MAX_PAGE_SIZE}.",
            details={"per_page": f"Maximo permitido: {MAX_PAGE_SIZE}."},
        )
    return page, per_page


def _parse_int(raw: str | None, *, default: int, field: str) -> int:
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise ValidationError(
            f"Parametro '{field}' deve ser um numero inteiro.",
            details={field: "Valor invalido."},
        ) from None


def paginate(stmt: Select[Any], page: int, per_page: int) -> tuple[list[Any], dict[str, int]]:
    """Executa a consulta paginada e devolve `(itens, meta)`."""
    from app import db

    total = db.session.execute(
        select(func.count()).select_from(stmt.order_by(None).subquery())
    ).scalar_one()
    itens: list[Any] = list(
        db.session.execute(stmt.limit(per_page).offset((page - 1) * per_page)).scalars().all()
    )
    total_pages = math.ceil(total / per_page) if per_page else 0
    meta = {
        "page": page,
        "per_page": per_page,
        "total": int(total),
        "total_pages": int(total_pages),
    }
    return list(itens), meta


def apply_sort(
    stmt: Select[Any],
    model: type[Any],
    allowed: Mapping[str, InstrumentedAttribute[Any]],
    *,
    sort: str | None = None,
    order: str | None = None,
    default: str | None = None,
) -> Select[Any]:
    """Aplica ordenacao validada (whitelist de colunas)."""
    coluna = allowed.get(sort or default or "")
    if coluna is None:
        if sort:
            raise ValidationError(
                f"Campo de ordenacao invalido: '{sort}'.",
                details={"sort": f"Use um de: {', '.join(sorted(allowed))}."},
            )
        return stmt
    direcao = (order or "asc").lower()
    if direcao not in {"asc", "desc"}:
        raise ValidationError(
            "Parametro 'order' deve ser 'asc' ou 'desc'.", details={"order": "Valor invalido."}
        )
    return stmt.order_by(coluna.desc() if direcao == "desc" else coluna.asc())


def parse_id_list(raw: str | None) -> list[str]:
    """Interpreta uma lista de ids separada por virgula."""
    if not raw:
        return []
    return [parte.strip() for parte in raw.split(",") if parte.strip()]
