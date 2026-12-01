"""Contexto de acesso da requisicao.

O contexto e montado uma vez por requisicao (no `before_request`) e guardado
em um `ContextVar`: assim os servicos consultam "quem esta asking e sobre qual
organizacao" sem depender do objeto `flask.request` — e continuam testaveis
fora do ciclo HTTP.
"""

from __future__ import annotations

from contextlib import suppress
from contextvars import ContextVar, Token
from dataclasses import dataclass, field

from app.models import Organizacao, Usuario, UsuarioFazenda, UsuarioOrganizacao


@dataclass(frozen=True)
class ContextoAcesso:
    """Quem esta acessando o sistema e com quais permissoes.

    Atributos:
        usuario: Usuario autenticado.
        organizacao: Organizacao ativa (pode ser `None` para o administrador da
            plataforma que ainda nao escolheu uma organizacao).
        organizacoes: Organizacoes as quais o usuario pertence.
        vinculo_organizacao: Vinculo (papel) do usuario na organizacao ativa.
        vinculos_fazenda: Vinculos (papeis) do usuario por fazenda na
            organizacao ativa.
        permissoes: Permissoes efetivas (uniao do papel de organizacao com os
            papeis de fazenda vinculados).
        fazendas_visiveis: `None` significa "todas as fazendas da organizacao";
            caso contrario, o conjunto de ids de fazenda que o usuario enxerga.
        eh_admin_plataforma: `True` para o administrador global da plataforma.
    """

    usuario: Usuario
    organizacao: Organizacao | None = None
    organizacoes: tuple[Organizacao, ...] = ()
    vinculo_organizacao: UsuarioOrganizacao | None = None
    vinculos_fazenda: tuple[UsuarioFazenda, ...] = ()
    permissoes: frozenset[str] = field(default_factory=frozenset)
    fazendas_visiveis: frozenset[str] | None = None
    eh_admin_plataforma: bool = False

    def pode(self, permissao: str) -> bool:
        """Informa se o usuario possui a permissao na organizacao ativa."""
        return permissao in self.permissoes

    def possui_alguma(self, permissoes: tuple[str, ...]) -> bool:
        """Informa se o usuario possui ao menos uma das permissoes."""
        return any(permissao in self.permissoes for permissao in permissoes)


_contexto: ContextVar[ContextoAcesso | None] = ContextVar("exportacate_contexto", default=None)


def definir_contexto(contexto: ContextoAcesso) -> Token:
    """Define o contexto de acesso da requisicao corrente.

    Devolve o *token* do `ContextVar`, que permite **restaurar** o contexto
    anterior (em vez de apaga-lo) quando a requisicao termina — assim um
    contexto established fora do ciclo HTTP (CLI, job, teste) nao e
    destruido pela requisicao que roda no meio.
    """
    return _contexto.set(contexto)


def suspender_contexto() -> Token:
    """Suspende o contexto de acesso corrente (devolve o token de restauracao).

    Usado no inicio da requisicao: o contexto herdado e **apagado** (uma
    requisicao anonima nunca pode herdar o contexto da anterior), mas o
    token permite **restaura-lo** ao fim da requisicao.
    """
    return _contexto.set(None)


@dataclass(frozen=True)
class ContextoSuspenso:
    """Tokens para restaurar o contexto de acesso anterior a uma requisicao.

    A requisicao suspende o contexto que existia, define o seu proprio e,
    no fim, restaura o anterior — assim um contexto de CLI/job/teste nao e
    destruido pela requisicao que roda no meio, e uma requisicao anonima
    nunca herda o contexto da requisicao anterior.
    """

    anterior: Token
    da_requisicao: Token | None = None

    def restaurar(self) -> None:
        """Restaura o contexto que existia antes da requisicao."""
        if self.da_requisicao is not None:
            with suppress(ValueError):
                # Token criado em outro `Context` (greenlet/async).
                _contexto.reset(self.da_requisicao)
        try:
            _contexto.reset(self.anterior)
        except ValueError:
            # Token criado em outro `Context` (greenlet/async): o `reset` e
            # impossivel, mas o `set(None)` ainda limpa o contexto corrente.
            _contexto.set(None)


def limpar_contexto(token: Token | None = None) -> None:
    """Remove o contexto de acesso (ao final da requisicao).

    Com `token`, o contexto anterior e restaurado. Sem `token`, o contexto
    corrente e apagado (comportamento seguro por padrao: uma requisicao
    anonima nunca herda o contexto da anterior).
    """
    if token is not None:
        try:
            _contexto.reset(token)
        except ValueError:
            # O token foi criado em outro `Context` (greenlet/async): o
            # `reset` e impossivel, mas o `set(None)` ainda limpa o
            # contexto corrente.
            _contexto.set(None)
        return
    _contexto.set(None)


def contexto_atual() -> ContextoAcesso:
    """Contexto de acesso corrente.

    Levanta `AuthorizationError` quando nao ha contexto (acesso anonimo ou
    chamada fora de um fluxo autenticado).
    """
    from app.exceptions import AuthorizationError

    contexto = _contexto.get()
    if contexto is None:
        raise AuthorizationError("Requisicao sem contexto de acesso autenticado.")
    return contexto


def contexto_opcional() -> ContextoAcesso | None:
    """Contexto de acesso corrente ou `None`."""
    return _contexto.get()


def id_organizacao(contexto: ContextoAcesso) -> str:
    """Id da organizacao ativa, **sem** disparar uma carga no banco.

    Acessar `contexto.organizacao.id` pode recarregar o objeto quando ele esta
    expirado (apos um `commit`/`rollback`): essa recarga emite um SELECT que
    reentra no hook `do_orm_execute` — que por sua vez leria o mesmo atributo
    — e trava em recursao infinita.

    O `identity` do SQLAlchemy traz a chave primaria a partir do mapa de
    identidade, **sem** tocar o banco.
    """
    organizacao = contexto.organizacao
    if organizacao is None:
        raise ValueError("Contexto sem organizacao ativa.")

    from sqlalchemy import inspect

    identidade = inspect(organizacao).identity
    if identidade:
        return str(identidade[0])
    return str(organizacao.id)
