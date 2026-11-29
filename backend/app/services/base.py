"""Base compartilhada dos servicos de dominio."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, select

from app import db
from app.exceptions import NotFoundError


class BaseService:
    """Utilitarios comuns a todos os servicos."""

    #: Modelo gerenciado pelo servico (definido pelas subclasses).
    model: type[Any]

    @classmethod
    def get_or_404(cls, entity_id: str, *, message: str | None = None) -> Any:
        """Busca uma entidade pelo id ou levanta `NotFoundError`."""
        instance = db.session.get(cls.model, entity_id)
        if instance is None:
            raise NotFoundError(message or f"{cls.model.__name__} nao encontrado(a).")
        return instance

    @classmethod
    def base_query(cls) -> Select[Any]:
        """Consulta base do servico."""
        return select(cls.model)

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
