"""Sessao do ORM com guarda de escopo de organizacao.

O filtro automatico de tenant (`do_orm_execute`, em `app/auth/escopo.py`) so
alcança o **SQL emitido** pelo ORM. Quando a entidade **ja esta carregada no
*identity map***, `Session.get()` nao emite SQL e devolveria o objeto sem
nenhuma verificacao de tenant — uma fuga de dados entre organizacoes
(demonstrado empiricamente: `Session.get(Fazenda, id_de_outra_org)` devolvia
o objeto de outro tenant).

Esta classe fecha a brecha: quando o objeto devolvido pertence a outra
organizacao que nao a ativa, `get()` devolve `None` — a mesma resposta de
"nao encontrado", sem revelar a existencia do registro alheio.

A guarda e **aditiva**: nao substitui `buscar_escopado()`/`get_or_404()`, que
continuam sendo a forma recomendada de buscar entidades de negocio (eles
aplicam, alem do tenant, o escopo de fazendas).
"""

from __future__ import annotations

from typing import Any

from flask_sqlalchemy.session import Session as _SessionFlask


def _organizacao_ativa() -> str | None:
    """Organizacao ativa do contexto corrente (ou `None`, sem contexto)."""
    from app.auth.contexto import contexto_opcional, id_organizacao

    contexto = contexto_opcional()
    if contexto is None or contexto.organizacao is None:
        return None
    return id_organizacao(contexto)


class SessaoComEscopo(_SessionFlask):
    """`Session` do SQLAlchemy com verificacao de tenant no `get()`.

    Herda de `flask_sqlalchemy.session.Session` (e nao de
    `sqlalchemy.orm.Session`) para preservar a resolucao do *bind* por
    `bind_key` feita pelo Flask-SQLAlchemy.
    """

    def get(self, entity: Any, ident: Any, *args: Any, **kwargs: Any) -> Any:
        """Como `Session.get()`, mas nunca devolve objeto de outro tenant."""
        instancia = super().get(entity, ident, *args, **kwargs)
        if instancia is None:
            return None
        organizacao_id = getattr(instancia, "organizacao_id", None)
        if organizacao_id is None:
            # Entidade global (organizacao, usuario, papel, sessao...).
            return instancia
        ativa = _organizacao_ativa()
        if ativa is None:
            # Sem organizacao ativa nao ha tenant a comparar (o filtro
            # automatico tambem nao se aplica neste caso).
            return instancia
        if str(organizacao_id) != ativa:
            return None
        return instancia
