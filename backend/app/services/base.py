"""Base compartilhada dos servicos de dominio.

Todos os servicos de negocio sao **escopados** pela organizacao ativa (e,
quando aplicavel, pelas fazendas autorizadas do usuario). O escopo e aplicado
automaticamente em `base_query()`, `escopo()` e `get_or_404()`, de modo que um
servico novo ja nasce com o isolamento aplicado.
"""

from __future__ import annotations

from typing import Any, TypeVar, cast

from sqlalchemy import Select, select

from app import db
from app.auth.contexto import ContextoAcesso, contexto_atual, id_organizacao
from app.auth.escopo import aplicar_escopo_fazenda, aplicar_escopo_organizacao
from app.exceptions import AuthorizationError, NotFoundError

#: Entidade devolvida pelos servicos.
Entidade = TypeVar("Entidade")


class BaseService:
    """Utilitarios comuns a todos os servicos."""

    #: Modelo gerenciado pelo servico (definido pelas subclasses).
    model: type[Any]

    #: `True` quando o modelo pertence a uma organizacao (quase todos).
    escopo_organizacao: bool = True

    #: `True` quando o modelo so e visivel nas fazendas autorizadas.
    escopo_fazenda: bool = False

    # ------------------------------------------------------------------
    # Contexto
    # ------------------------------------------------------------------
    @classmethod
    def contexto_acesso(cls) -> ContextoAcesso:
        """Contexto de acesso da requisicao corrente."""
        return contexto_atual()

    @classmethod
    def organizacao_id(cls) -> str:
        """Id da organizacao ativa (obrigatorio para escrever)."""
        contexto = cls.contexto_acesso()
        if contexto.organizacao is None:
            raise AuthorizationError("Organizacao ativa nao informada.")
        return id_organizacao(contexto)

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @classmethod
    def escopo(cls, consulta: Select[Any]) -> Select[Any]:
        """Aplica o escopo de organizacao (e de fazenda) na consulta."""
        if cls.escopo_organizacao:
            consulta = aplicar_escopo_organizacao(consulta, cls.model)
        if cls.escopo_fazenda:
            consulta = aplicar_escopo_fazenda(consulta, cls.model)
        return consulta

    @classmethod
    def get_or_404(cls, entity_id: str, *, message: str | None = None) -> Any:
        """Busca uma entidade pelo id (respeitando o escopo) ou levanta 404."""
        consulta = cls.escopo(select(cls.model).where(cls.model.id == entity_id))
        instance = db.session.execute(consulta).scalar_one_or_none()
        if instance is None:
            raise NotFoundError(message or f"{cls.model.__name__} nao encontrado(a).")
        return cast(Any, instance)

    @classmethod
    def base_query(cls) -> Select[Any]:
        """Consulta base do servico (ja escopada)."""
        return cls.escopo(select(cls.model))

    # ------------------------------------------------------------------
    # Transacao
    # ------------------------------------------------------------------
    @classmethod
    def commit(cls) -> None:
        """Confirma a transacao corrente."""
        db.session.commit()

    @classmethod
    def rollback(cls) -> None:
        """Desfaz a transacao corrente."""
        db.session.rollback()

    @classmethod
    def flush(cls) -> None:
        """Envia as alteracoes para o banco sem confirmar a transacao."""
        db.session.flush()
