"""Autenticacao na camada HTTP.

O token da sessao chega de duas formas:

- `Authorization: Bearer <token>` — forma usada pelo BFF do frontend (que
  guarda o token em cookie `HttpOnly` first-party e o encaminha ao backend);
- cookie `exportacate_sessao` — atalho para acesso direto a API (curl,
  Swagger, integracoes).

O token **nunca** volta a ser devolvido pela API depois do login: o frontend o
guarda em cookie `HttpOnly`, inacessivel a JavaScript.
"""

from __future__ import annotations

from flask import request
from sqlalchemy import select

from app import db
from app.auth.contexto import (
    ContextoAcesso,
    ContextoSuspenso,
    definir_contexto,
    suspender_contexto,
)
from app.auth.permissions import (
    PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS,
    PERMISSOES_PLATAFORMA,
    permissoes_do_papel,
)
from app.auth.sessoes import sessao_por_token
from app.exceptions import AuthorizationError
from app.models import (
    Organizacao,
    Usuario,
    UsuarioFazenda,
    UsuarioOrganizacao,
    UsuarioPlataforma,
)

#: Nome do cookie de sessao (usado apenas no acesso direto a API).
COOKIE_SESSAO = "exportacate_sessao"

#: Cabecalho que indica a organizacao ativa da requisicao.
HEADER_ORGANIZACAO = "X-Organizacao-Id"


def extrair_token() -> str | None:
    """Extrai o token da sessao da requisicao (`Bearer` ou cookie)."""
    cabecalho = request.headers.get("Authorization", "")
    if cabecalho.lower().startswith("bearer "):
        token = cabecalho[7:].strip()
        if token:
            return token
    return request.cookies.get(COOKIE_SESSAO)


def _vinculos_organizacao(usuario_id: str) -> list[UsuarioOrganizacao]:
    consulta = (
        select(UsuarioOrganizacao)
        .join(Organizacao, UsuarioOrganizacao.organizacao_id == Organizacao.id)
        .where(
            UsuarioOrganizacao.usuario_id == usuario_id,
            UsuarioOrganizacao.ativo.is_(True),
            Organizacao.ativo.is_(True),
        )
        .order_by(Organizacao.nome)
    )
    return list(db.session.execute(consulta).scalars().all())


def _vinculos_fazenda(usuario_id: str, organizacao_id: str) -> list[UsuarioFazenda]:
    consulta = select(UsuarioFazenda).where(
        UsuarioFazenda.usuario_id == usuario_id,
        UsuarioFazenda.organizacao_id == organizacao_id,
        UsuarioFazenda.ativo.is_(True),
    )
    return list(db.session.execute(consulta).scalars().all())


def _eh_admin_plataforma(usuario_id: str) -> bool:
    vinculo = db.session.execute(
        select(UsuarioPlataforma).where(
            UsuarioPlataforma.usuario_id == usuario_id,
            UsuarioPlataforma.ativo.is_(True),
        )
    ).scalar_one_or_none()
    return vinculo is not None and vinculo.papel.codigo == "ADMIN_PLATAFORMA"


def resolver_contexto(token: str | None, organizacao_id: str | None) -> ContextoAcesso | None:
    """Resolve o contexto de acesso a partir do token da sessao.

    Devolve `None` quando nao ha sessao valida (acesso anonimo).
    """
    if not token:
        return None

    sessao = sessao_por_token(token)
    if sessao is None:
        return None

    usuario: Usuario = sessao.usuario
    if not usuario.ativo:
        return None

    vinculos = _vinculos_organizacao(usuario.id)
    organizacoes = tuple(vinculo.organizacao for vinculo in vinculos)
    eh_admin_plataforma = _eh_admin_plataforma(usuario.id)

    # Organizacao ativa: cabecalho > organizacao da sessao > primeiro vinculo.
    ativo: Organizacao | None = None
    vinculo_ativo: UsuarioOrganizacao | None = None
    if organizacao_id:
        for vinculo in vinculos:
            if vinculo.organizacao_id == organizacao_id:
                ativo = vinculo.organizacao
                vinculo_ativo = vinculo
                break
        if ativo is None and eh_admin_plataforma:
            # O administrador da plataforma administra **todas** as
            # organizacoes: ele escolhe o tenant pelo cabecalho.
            organizacao = db.session.get(Organizacao, organizacao_id)
            if organizacao is not None and organizacao.ativo:
                ativo = organizacao
        if ativo is None and not eh_admin_plataforma:
            # Codigo especifico: o BFF usa-o para limpar o cookie de
            # organizacao (que pode ter ficado obsoleto) e repetir a
            # requisicao sem o cabecalho de tenant.
            raise AuthorizationError(
                "Usuario nao pertence a organizacao informada.",
                code="ORGANIZACAO_NAO_ACESSIVEL",
            )
    if ativo is None:
        for vinculo in vinculos:
            ativo = vinculo.organizacao
            vinculo_ativo = vinculo
            break
    if ativo is None and sessao.organizacao_ativa_id and eh_admin_plataforma:
        organizacao = db.session.get(Organizacao, sessao.organizacao_ativa_id)
        if organizacao is not None and organizacao.ativo:
            ativo = organizacao

    # A organizacao ativa **nao** e persistida aqui.
    #
    # Gravar a coluna `sessao.organizacao_ativa_id` a cada requisicao
    # transformava um `GET` em escrita (lock de linha na tabela `sessao`),
    # exigia um `commit()` no meio do `before_request` (que commitava estado
    # alheio quando a sessao do ORM e compartilhada com o chamador) e
    # ainda sofria *last-writer-wins* quando o mesmo token era usado em
    # paralelo com cabecalhos de organizacao diferentes.
    #
    # O tenant e re-resolvido em **todas** as requisicoes (a partir do
    # cabecalho e dos vinculos ativos do usuario), e a autorizacao e sempre
    # revalidada — a coluna permanece apenas como *dica* do tenant usado na
    # emissao da sessao (e nao como autoridade).

    permissoes: set[str]
    vinculos_fazenda: tuple[UsuarioFazenda, ...]
    fazendas_visiveis: frozenset[str] | None

    if eh_admin_plataforma:
        permissoes = set(PERMISSOES_PLATAFORMA)
        vinculos_fazenda = ()
        fazendas_visiveis = None
    elif vinculo_ativo is None:
        permissoes = set()
        vinculos_fazenda = ()
        fazendas_visiveis = frozenset()
    else:
        permissoes = set(permissoes_do_papel(vinculo_ativo.papel.codigo))
        vinculos_fazenda = tuple(_vinculos_fazenda(usuario.id, vinculo_ativo.organizacao_id))
        for vinculo_fazenda in vinculos_fazenda:
            permissoes |= permissoes_do_papel(vinculo_fazenda.papel.codigo)
        if vinculo_ativo.papel.codigo in PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS:
            fazendas_visiveis = None
        else:
            fazendas_visiveis = frozenset(v.fazenda_id for v in vinculos_fazenda)

    return ContextoAcesso(
        usuario=usuario,
        organizacao=ativo,
        organizacoes=organizacoes,
        vinculo_organizacao=vinculo_ativo,
        vinculos_fazenda=vinculos_fazenda,
        permissoes=frozenset(permissoes),
        fazendas_visiveis=fazendas_visiveis,
        eh_admin_plataforma=eh_admin_plataforma,
    )


def carregar_contexto() -> ContextoSuspenso:
    """`before_request`: monta o contexto de acesso da requisicao.

    O contexto herdado e **sempre** descartado antes: sem isso, uma
    requisicao anonima (ou com token invalido) herdaria o contexto da
    requisicao anterior — o que acontece quando varias requisicoes
    compartilham o mesmo contexto de aplicacao (CLI, jobs e testes).

    Devolve os *tokens* do `ContextVar`, para que o teardown restaure o
    contexto anterior (o de CLI/job/teste) em vez de apenas apaga-lo.
    """
    token_anterior = suspender_contexto()
    token = extrair_token()
    contexto = resolver_contexto(token, request.headers.get(HEADER_ORGANIZACAO))
    if contexto is None:
        return ContextoSuspenso(token_anterior)
    return ContextoSuspenso(token_anterior, definir_contexto(contexto))


def exigir_autenticacao() -> ContextoAcesso:
    """Devolve o contexto de acesso ou levanta `AuthenticationError`."""
    from app.auth.decorators import exigir_autenticacao as _exigir

    return _exigir()
