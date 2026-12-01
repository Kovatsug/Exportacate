"""Decorators de rota: autenticacao e autorizacao.

- `autenticado`: exige uma sessao valida (401 caso contrario).
- `requer_permissao`: exige sessao **e** todas as permissoes informedas
  (403 caso contrario), alem de uma organizacao ativa.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

from app.auth.contexto import ContextoAcesso, contexto_atual, contexto_opcional
from app.exceptions import AuthenticationError, AuthorizationError

P = ParamSpec("P")
R = TypeVar("R")


def exigir_autenticacao() -> ContextoAcesso:
    """Devolve o contexto de acesso ou levanta `AuthenticationError`."""
    contexto = contexto_opcional()
    if contexto is None:
        raise AuthenticationError("Credenciais ausentes ou invalidas.")
    return contexto


def autenticado(fn: Callable[P, R]) -> Callable[P, R]:
    """Exige uma sessao valida (401 caso contrario)."""

    @wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        exigir_autenticacao()
        return fn(*args, **kwargs)

    return wrapper


def requer_permissao(*permissoes: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Exige uma sessao valida **e** todas as permissoes informedas.

    A organizacao ativa e obrigatoria: um administrador da plataforma precisa
    escolher a organizacao (cabecalho `X-Organizacao-Id`) antes de operar.

    Alem disso, enquanto o usuario estiver com `deve_trocar_senha` (primeiro
    acesso ou senha redefinida pelo administrador), as rotas de **negocio**
    ficam bloqueadas: o unico caminho liberado e a troca de senha
    (`POST /api/auth/senha`, que usa `@autenticado`).
    """

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        @wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            contexto = exigir_autenticacao()
            if contexto.organizacao is None:
                raise AuthorizationError("Organizacao ativa nao informada.")
            if contexto.usuario.deve_trocar_senha:
                raise AuthorizationError(
                    "Troque a senha antes de usar o sistema.",
                    details={"deve_trocar_senha": True},
                )
            if any(permissao not in contexto.permissoes for permissao in permissoes):
                raise AuthorizationError(
                    "Operacao nao permitida para o papel atual na organizacao ativa."
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def contexto_serializavel(contexto: ContextoAcesso) -> dict[str, object]:
    """Dados publicos do contexto (usados pela API `/auth/me`)."""
    from app.auth.contexto import id_organizacao

    organizacao_ativa = contexto.organizacao
    return {
        "usuario": {
            "id": contexto.usuario.id,
            "nome": contexto.usuario.nome,
            "email": contexto.usuario.email,
            "deve_trocar_senha": contexto.usuario.deve_trocar_senha,
            "ultimo_login_em": (
                contexto.usuario.ultimo_login_em.isoformat()
                if contexto.usuario.ultimo_login_em
                else None
            ),
        },
        "organizacao_ativa": (
            {
                "id": id_organizacao(contexto),
                "nome": organizacao_ativa.nome,
                "slug": organizacao_ativa.slug,
            }
            if organizacao_ativa is not None
            else None
        ),
        "organizacoes": [
            {"id": organizacao.id, "nome": organizacao.nome, "slug": organizacao.slug}
            for organizacao in contexto.organizacoes
        ],
        "eh_admin_plataforma": contexto.eh_admin_plataforma,
        "permissoes": sorted(contexto.permissoes),
        # `None` significa "todas as fazendas"; uma lista vazia significa
        # "nenhuma fazenda autorizada".
        "fazendas": (
            sorted(contexto.fazendas_visiveis) if contexto.fazendas_visiveis is not None else None
        ),
    }


__all__ = [
    "autenticado",
    "contexto_atual",
    "contexto_serializavel",
    "exigir_autenticacao",
    "requer_permissao",
]
