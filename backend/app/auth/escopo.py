"""Escopo de organizacao e de fazenda aplicado nas consultas.

O isolamento entre organizacoes e garantido em **duas** camadas:

1. **Nesta camada (aplicacao)**: toda consulta de negocio e filtrada pela
   organizacao ativa e, quando o usuario nao tem alcance total, pelas fazendas
   vinculadas. E a barreira principal — nenhuma consulta de negocio deve
   escapar dela.
2. **No banco**: FKs compostas `(id, organizacao_id)` recusam, por si so, o
   vinculo entre entidades de organizacoes diferentes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar, cast

from sqlalchemy import Select, event, select
from sqlalchemy.orm import InstrumentedAttribute, Session, with_loader_criteria
from sqlalchemy.sql.elements import ColumnElement

from app.models import (
    Embalagem,
    Fazenda,
    InspecaoAtribuicao,
    InspecaoQualidade,
    LoteColheita,
    Pomar,
)

#: Modelos cujo acesso depende de vinculo com fazenda.
MODELOS_ESCOPO_FAZENDA = (Fazenda, Pomar, LoteColheita, InspecaoQualidade, InspecaoAtribuicao)


def _modelos_negocio() -> tuple[type[Any], ...]:
    """Modelos de negocio (tabelas que pertencem a uma organizacao)."""
    from app.models import (
        ClienteImportador,
        DocumentoExportacao,
        Embarque,
        Funcionario,
        Pagamento,
        Pedido,
    )

    return (
        Fazenda,
        Pomar,
        LoteColheita,
        InspecaoQualidade,
        InspecaoAtribuicao,
        Embalagem,
        Embarque,
        ClienteImportador,
        Pedido,
        DocumentoExportacao,
        Pagamento,
        Funcionario,
    )


def _ids_lotes_das_fazendas(fazenda_ids: frozenset[str]) -> ColumnElement[bool]:
    """Subquery com os ids dos lotes que pertencem as fazendas indicadas."""
    return (
        select(LoteColheita.id)
        .join(Pomar, LoteColheita.pomar_id == Pomar.id)
        .where(Pomar.fazenda_id.in_(fazenda_ids))
        .scalar_subquery()
    )


def filtro_fazenda(model: type[Any], fazenda_ids: frozenset[str]) -> ColumnElement[bool]:
    """Expressao que restringe o modelo as fazendas indicadas.

    O `model` deve ser a **classe** do modelo (nao o proxy que o ORM entrega
    ao criterio de `with_loader_criteria`): as comparacoes abaixo sao de
    identidade.
    """
    if model is Fazenda:
        return Fazenda.id.in_(fazenda_ids)
    if model is Pomar:
        return Pomar.fazenda_id.in_(fazenda_ids)
    if model is LoteColheita:
        return LoteColheita.pomar_id.in_(select(Pomar.id).where(Pomar.fazenda_id.in_(fazenda_ids)))
    if model is InspecaoQualidade:
        return InspecaoQualidade.lote_id.in_(_ids_lotes_das_fazendas(fazenda_ids))
    if model is InspecaoAtribuicao:
        return InspecaoAtribuicao.lote_id.in_(_ids_lotes_das_fazendas(fazenda_ids))
    if model is Embalagem:
        # Embalagens sao de escopo organizacao; nao ha filtro por fazenda.
        return Embalagem.id.is_not(None)
    raise ValueError(f"Modelo sem escopo de fazenda definido: {getattr(model, '__name__', model)}")


def criterio_organizacao(model: type[Any], organizacao_id: str) -> Callable[[Any], Any]:
    """Criterio de escopo de organizacao para `with_loader_criteria`.

    O modelo e o tenant sao capturados por **fechamento** (e nao pelo
    argumento `cls` do criterio): e o que faz o SQLAlchemy inclui-los no
    *cache key* do SQL compilado — sem isso, a consulta de um tenant seria
    reaproveitada para outro (vazamento de dados entre tenants).
    """

    def criterio(_cls: Any) -> Any:
        return model.organizacao_id == organizacao_id

    return criterio


def criterio_fazenda(model: type[Any], fazenda_ids: frozenset[str]) -> Callable[[Any], Any]:
    """Criterio de escopo de fazenda para `with_loader_criteria`.

    Pelo mesmo motivo de `criterio_organizacao`, o modelo e as fazendas
    autorizadas sao capturados por fechamento: o argumento `cls` do ORM e um
    proxy do modelo, e nao a classe (comparacoes de identidade falhariam).
    """

    def criterio(_cls: Any) -> Any:
        return filtro_fazenda(model, fazenda_ids)

    return criterio


def aplicar_escopo_organizacao(consulta: Select[Any], model: type[Any]) -> Select[Any]:
    """Aplica o filtro de organizacao (tenant) na consulta.

    A organizacao ativa e obrigatoria: um administrador da plataforma precisa
    escolher a organizacao (cabecalho `X-Organizacao-Id`) antes de operar
    sobre dados de negocio.
    """
    from app.auth.contexto import contexto_atual, id_organizacao
    from app.exceptions import AuthorizationError

    contexto = contexto_atual()
    if contexto.organizacao is None:
        raise AuthorizationError("Organizacao ativa nao informada.")
    return consulta.where(model.organizacao_id == id_organizacao(contexto))


def aplicar_escopo_fazenda(consulta: Select[Any], model: type[Any]) -> Select[Any]:
    """Aplica o filtro de fazenda, quando o usuario tem escopo restrito."""
    from app.auth.contexto import contexto_atual

    contexto = contexto_atual()
    if contexto.fazendas_visiveis is None:
        return consulta
    if model not in MODELOS_ESCOPO_FAZENDA:
        return consulta
    if not contexto.fazendas_visiveis:
        # Sem fazendas autorizadas: a consulta nao devolve nada.
        return consulta.where(model.id.is_(None))
    return consulta.where(filtro_fazenda(model, contexto.fazendas_visiveis))


def aplicar_escopo(consulta: Select[Any], model: type[Any]) -> Select[Any]:
    """Aplica o escopo completo (organizacao + fazenda)."""
    return aplicar_escopo_fazenda(aplicar_escopo_organizacao(consulta, model), model)


def organizacao_id_ativa() -> str | None:
    """Id da organizacao ativa, ou `None` quando nao ha contexto de acesso.

    Usado pelas agregacoes em nivel *Core* (que nao passam pelo filtro
    automatico do ORM) para restringir os totais a organizacao do usuario.
    """
    from app.auth.contexto import contexto_opcional, id_organizacao

    contexto = contexto_opcional()
    if contexto is None or contexto.organizacao is None:
        return None
    return id_organizacao(contexto)


#: Coluna de organizacao aceita tanto colunas *Core* quanto atributos do ORM.
ColunaOrganizacao = ColumnElement[Any] | InstrumentedAttribute[Any]


def filtro_organizacao(coluna: ColunaOrganizacao) -> ColumnElement[bool]:
    """Restringe uma coluna a organizacao ativa (para consultas *Core*).

    As agregacoes que selecionam apenas colunas nao passam pelo filtro
    automatico do ORM; sem esta restricao, um total agregaria registros de
    outras organizacoes.

    **Falha fechada**: sem contexto de acesso (ou sem organizacao ativa) a
    funcao levanta `AuthorizationError` em vez de devolver uma clausula
    tautologica — uma agregacao sem filtro vazaria dados de outros tenants.
    """
    organizacao_id = organizacao_id_ativa()
    if organizacao_id is None:
        from app.exceptions import AuthorizationError

        raise AuthorizationError("Organizacao ativa nao informada.")
    return coluna == organizacao_id


#: Modelo de negocio (ORM) usado nas buscas escopadas.
Modelo = TypeVar("Modelo")


def buscar_escopado(model: type[Modelo], entity_id: str) -> Modelo | None:
    """Busca uma entidade respeitando o escopo de organizacao e de fazenda.

    Devolve `None` quando a entidade nao existe **ou** pertence a outra
    organizacao (ou a uma fazenda nao autorizada): a resposta e a mesma nos
    dois casos, para nao revelar a existencia de recursos alheios.
    """
    from app import db

    consulta = select(model).where(cast(Any, model).id == entity_id)
    consulta = aplicar_escopo_fazenda(aplicar_escopo_organizacao(consulta, model), model)
    return db.session.execute(consulta).scalar_one_or_none()


def buscar_escopado_para_atualizar(model: type[Modelo], entity_id: str) -> Modelo | None:
    """Como `buscar_escopado`, mas **bloqueia** a linha (`SELECT ... FOR UPDATE`).

    Usado pelas regras de negocio que dependem de uma **agregacao** (soma de
    quantidades) para decidir se a operacao e permitida: sem o lock, duas
    transacoes concurrentes leem a mesma soma e ambas passam na validacao
    (write-skew), violando o teto de quantidade.

    O lock e aplicado no banco que o suporta (PostgreSQL). No SQLite a
    clausula e ignorada — o proprio banco serializa as escritas.

    .. important::
       O lock e **dirigido** (`FOR UPDATE OF <tabela>`): alguns modelos tem
       relacionamento com carregamento eager (`lazy="joined"`), e o ORM
       acrescenta um `LEFT OUTER JOIN` a consulta. O PostgreSQL recusa
       `FOR UPDATE` sem direcao nesse caso ("FOR UPDATE cannot be applied
       to the nullable side of an outer join"), e a operacao falharia com
       HTTP 500. Com `of=`, apenas a tabela do modelo e bloqueada.
    """
    from app import db

    consulta = (
        select(model).where(cast(Any, model).id == entity_id).with_for_update(of=cast(Any, model))
    )
    consulta = aplicar_escopo_fazenda(aplicar_escopo_organizacao(consulta, model), model)
    return db.session.execute(consulta).scalar_one_or_none()


# --------------------------------------------------------------------------
# Filtro automatico (defesa em profundidade)
# --------------------------------------------------------------------------
def aplicar_criterios_tenant(state: Any) -> None:
    """`do_orm_execute`: aplica o escopo de tenant a toda consulta ORM.

    Complementa (nao substitui) o escopo explicito dos servicos: mesmo que um
    servico esqueca de filtrar, o ORM nao devolve registros de outra
    organizacao nem de fazendas nao autorizadas.

    O criterio tambem alcança as consultas em nivel *Core* que selecionam
    apenas colunas de um modelo de negocio (`SELECT pagamento.valor ...`): o
    SQLAlchemy acrescenta o `WHERE organizacao_id = ?` ao SQL compilado. Por
    isso as agregacoes do dashboard aplicam **tambem** `filtro_organizacao()`
    — a restricao explicita deixa o codigo legivel e nao depende do
    comportamento do ORM.

    .. important::
       O valor do tenant e capturado por **fechamento** (closure) e nao como
       argumento padrao da lambda. Com argumento padrao, o SQLAlchemy nao
       inclui o valor no *cache key* e reutiliza o SQL compilado de outro
       tenant — o que faria a consulta rodar com o `organizacao_id` de outra
       organizacao (vazamento de dados entre tenants).
    """
    from app.auth.contexto import contexto_opcional, id_organizacao

    contexto = contexto_opcional()
    if contexto is None or contexto.organizacao is None:
        return
    if state.is_column_load:
        return

    organizacao_id = id_organizacao(contexto)
    for model in _modelos_negocio():
        state.statement = state.statement.options(
            with_loader_criteria(
                model,
                criterio_organizacao(model, organizacao_id),
                include_aliases=True,
            )
        )

    if contexto.fazendas_visiveis is not None:
        fazendas = contexto.fazendas_visiveis
        for model in MODELOS_ESCOPO_FAZENDA:
            state.statement = state.statement.options(
                with_loader_criteria(
                    model,
                    criterio_fazenda(model, fazendas),
                    include_aliases=True,
                )
            )


event.listen(Session, "do_orm_execute", aplicar_criterios_tenant)
