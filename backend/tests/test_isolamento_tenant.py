"""Testes de isolamento entre organizacoes (multi-tenancy).

Verificam as **duas** camadas de protecao do tenant:

1. **Aplicacao**: toda consulta de negocio e filtrada pela organizacao ativa
   (e pelas fazendas autorizadas);
2. **Banco**: as chaves estrangeiras compostas `(id, organizacao_id)` recusam
   vinculos entre entidades de organizacoes diferentes.

Tambem cobrem o vazamento de contexto entre requisicoes e o reaproveitamento
indevido do SQL compilado para outro tenant.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import (
    ClienteImportador,
    Fazenda,
    LoteColheita,
    Organizacao,
    Pedido,
    Usuario,
    UsuarioOrganizacao,
)
from tests.factories import (
    SENHA_TESTE,
    criar_cliente,
    criar_fazenda,
    criar_lote,
    criar_pomar,
    criar_usuario,
    vincular_organizacao,
)


def _login(app, usuario: Usuario, organizacao: Organizacao):
    """Cliente HTTP autenticado no tenant informado."""
    cliente = app.test_client()
    resposta = cliente.post(
        "/api/auth/login",
        json={"email": usuario.email, "senha": SENHA_TESTE},
    )
    assert resposta.status_code == 201, resposta.get_data(as_text=True)
    token = resposta.get_json()["data"]["token"]
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
    return cliente


@pytest.fixture()
def outra_organizacao(db) -> Organizacao:
    """Segundo tenant, com dados proprios."""
    organizacao = Organizacao(
        nome="Organizacao Concorrente",
        slug=f"concorrente-{id(db)}",
        ativo=True,
    )
    db.session.add(organizacao)
    db.session.commit()
    return organizacao


# ---------------------------------------------------------------------------
# Camada de aplicacao
# ---------------------------------------------------------------------------


def test_listagem_devolve_somente_a_organizacao_ativa(app, db, organizacao, outra_organizacao):
    """A listacao de fazendas nunca mistura tenants."""
    fazenda_a = criar_fazenda(db.session, organizacao)
    criar_fazenda(db.session, outra_organizacao)

    usuario = criar_usuario(db.session, email="a@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, usuario, organizacao)

    ids = [item["id"] for item in cliente.get("/api/fazendas").get_json()["data"]]
    assert ids == [fazenda_a.id]


def test_idor_fazenda_de_outra_organizacao(app, db, organizacao, outra_organizacao):
    """Acesso direto a um recurso de outro tenant devolve 404 (nao 403)."""
    fazenda_b = criar_fazenda(db.session, outra_organizacao)

    usuario = criar_usuario(db.session, email="b@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, usuario, organizacao)

    resposta = cliente.get(f"/api/fazendas/{fazenda_b.id}")
    assert resposta.status_code == 404
    # A resposta nao revela que o recurso existe em outro tenant.
    assert resposta.get_json()["error"]["code"] == "NOT_FOUND"


def test_idor_pedido_de_outra_organizacao(app, db, organizacao, outra_organizacao):
    """Pedidos de outro tenant nao sao acessaveis nem alteraveis."""
    cliente_b = criar_cliente(db.session, outra_organizacao)
    from tests.factories import criar_pedido

    pedido_b = criar_pedido(db.session, cliente_b)

    usuario = criar_usuario(db.session, email="c@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, usuario, organizacao)

    assert cliente.get(f"/api/pedidos/{pedido_b.id}").status_code == 404
    assert (
        cliente.put(f"/api/pedidos/{pedido_b.id}", json={"quantidade_solicitada_kg": 1}).status_code
        == 404
    )
    assert cliente.delete(f"/api/pedidos/{pedido_b.id}").status_code == 404


def test_usuarios_de_outra_organizacao_nao_sao_listados(app, db, organizacao, outra_organizacao):
    """A gestao de usuarios e restrita a organizacao ativa."""
    usuario_a = criar_usuario(db.session, email="d@exportacate.com.br")
    vincular_organizacao(db.session, usuario_a, organizacao, "ADMIN_ORGANIZACAO")
    usuario_b = criar_usuario(db.session, email="e@exportacate.com.br")
    vincular_organizacao(db.session, usuario_b, outra_organizacao, "ADMIN_ORGANIZACAO")

    cliente = _login(app, usuario_a, organizacao)
    ids = [item["id"] for item in cliente.get("/api/usuarios").get_json()["data"]]
    assert ids == [usuario_a.id]
    assert cliente.get(f"/api/usuarios/{usuario_b.id}").status_code == 404


def test_dashboard_agrega_apenas_a_organizacao_ativa(app, db, organizacao, outra_organizacao):
    """Os totais do dashboard sao do tenant ativo."""
    pomar_a = criar_pomar(db.session, criar_fazenda(db.session, organizacao))
    criar_lote(db.session, pomar_a, quantidade_kg=1000)
    pomar_b = criar_pomar(db.session, criar_fazenda(db.session, outra_organizacao))
    criar_lote(db.session, pomar_b, quantidade_kg=5000)

    usuario = criar_usuario(db.session, email="f@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    cliente = _login(app, usuario, organizacao)

    resumo = cliente.get("/api/dashboard/resumo").get_json()["data"]
    assert resumo["producao"]["total_lotes"] == 1
    assert resumo["producao"]["quantidade_colhida_kg"] == 1000.0


def test_servico_nao_encontra_recurso_de_outro_tenant(
    db, organizacao, outra_organizacao, contexto_admin
):
    """`get_or_404` tambem respeita o escopo do tenant."""
    from app.services.fazenda_service import FazendaService

    fazenda_b = criar_fazenda(db.session, outra_organizacao)
    with pytest.raises(Exception) as erro:
        FazendaService.obter(fazenda_b.id)
    assert getattr(erro.value, "status_code", None) == 404


def test_contexto_nao_vaza_entre_requisicoes(app, db, organizacao):
    """Uma requisicao anonima nao herda o contexto da requisicao anterior."""
    usuario = criar_usuario(db.session, email="g@exportacate.com.br")
    vincular_organizacao(db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")

    autenticado = _login(app, usuario, organizacao)
    assert autenticado.get("/api/auth/me").status_code == 200

    anonimo = app.test_client()
    assert anonimo.get("/api/auth/me").status_code == 401
    assert anonimo.get("/api/fazendas").status_code == 401


def test_contexto_com_organizacao_expirada_nao_recarga_a_organizacao(
    db, organizacao, contexto_admin
):
    """A organizacao expirada do contexto nao pode gerar um SELECT extra.

    Ler `contexto.organizacao.id` quando o objeto esta expirado (apos um
    commit/rollback) recarrega a linha: essa recarga dispara um SELECT
    dentro do hook `do_orm_execute` — ou seja, **uma consulta extra em cada
    operacao** (e um risco de reentrada no proprio hook). O id e obtido do
    mapa de identidade, sem tocar o banco.
    """
    from sqlalchemy import event

    from app.models import Fazenda

    db.session.expire(organizacao)

    engine = db.session.get_bind()
    statements: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _registrar(conn, cursor, statement, parameters, context, executemany):  # type: ignore[no-untyped-def]
        statements.append(statement)

    try:
        fazendas = db.session.execute(select(Fazenda)).scalars().all()
    finally:
        event.remove(engine, "before_cursor_execute", _registrar)

    assert fazendas == []
    recargas = [sql for sql in statements if "FROM organizacao" in sql]
    assert recargas == [], f"a organizacao expirada foi recarregada: {recargas}"

    # O escopo explicito tambem funciona com a organizacao expirada.
    from app.auth.escopo import organizacao_id_ativa

    assert organizacao_id_ativa() == organizacao.id


def test_sql_compilado_nao_e_reaproveitado_para_outro_tenant(
    app, db, organizacao, outra_organizacao
):
    """O SQL de um tenant nao pode ser reexecutado para outro (cache do ORM)."""
    fazenda_a = criar_fazenda(db.session, organizacao)
    fazenda_b = criar_fazenda(db.session, outra_organizacao)

    usuario_a = criar_usuario(db.session, email="h@exportacate.com.br")
    vincular_organizacao(db.session, usuario_a, organizacao, "ADMIN_ORGANIZACAO")
    usuario_b = criar_usuario(db.session, email="i@exportacate.com.br")
    vincular_organizacao(db.session, usuario_b, outra_organizacao, "ADMIN_ORGANIZACAO")

    cliente_a = _login(app, usuario_a, organizacao)
    cliente_b = _login(app, usuario_b, outra_organizacao)

    ids_a = [item["id"] for item in cliente_a.get("/api/fazendas").get_json()["data"]]
    ids_b = [item["id"] for item in cliente_b.get("/api/fazendas").get_json()["data"]]

    assert ids_a == [fazenda_a.id]
    assert ids_b == [fazenda_b.id]

    # E o inverso (o tenant B antes do A) tambem precisa funcionar.
    ids_b2 = [item["id"] for item in cliente_b.get("/api/fazendas").get_json()["data"]]
    ids_a2 = [item["id"] for item in cliente_a.get("/api/fazendas").get_json()["data"]]
    assert ids_b2 == [fazenda_b.id]
    assert ids_a2 == [fazenda_a.id]


# ---------------------------------------------------------------------------
# Camada de banco (FKs compostas)
# ---------------------------------------------------------------------------


def test_fk_composta_recusa_lote_de_outra_organizacao(db, organizacao, outra_organizacao):
    """Um lote nao pode apontar para um pomar de outra organizacao."""
    pomar_b = criar_pomar(db.session, criar_fazenda(db.session, outra_organizacao))

    lote = LoteColheita(
        organizacao_id=organizacao.id,
        pomar_id=pomar_b.id,
        data_colheita=date(2026, 8, 18),
        quantidade_kg=100,
        variedade="Hass",
    )
    db.session.add(lote)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_fk_composta_recusa_cliente_de_outra_organizacao(db, organizacao, outra_organizacao):
    """Um pedido nao pode apontar para um cliente de outra organizacao."""
    cliente_b = criar_cliente(db.session, outra_organizacao)
    pedido = Pedido(
        organizacao_id=organizacao.id,
        cliente_id=cliente_b.id,
        quantidade_solicitada_kg=Decimal("100"),
        preco_acordado_por_kg=Decimal("3.00"),
        prazo_entrega=date(2026, 12, 31),
    )
    db.session.add(pedido)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_dados_fisicos_pertencem_ao_tenant(db, organizacao, outra_organizacao):
    """Cada registro guarda a sua organizacao (coluna desnormalizada)."""
    fazenda = criar_fazenda(db.session, outra_organizacao)
    cliente = criar_cliente(db.session, outra_organizacao)
    assert fazenda.organizacao_id == outra_organizacao.id
    assert cliente.organizacao_id == outra_organizacao.id

    encontrados = (
        db.session.execute(select(Fazenda).where(Fazenda.organizacao_id == outra_organizacao.id))
        .scalars()
        .all()
    )
    assert [item.id for item in encontrados] == [fazenda.id]


def test_vinculo_de_organizacao_aponta_para_organizacao_certa(db, outra_organizacao):
    """O vinculo de usuario referencia a organizacao correta."""
    usuario = criar_usuario(db.session, email="j@exportacate.com.br")
    vinculo = vincular_organizacao(db.session, usuario, outra_organizacao, "ADMIN_ORGANIZACAO")
    assert vinculo.organizacao_id == outra_organizacao.id
    vinculos = (
        db.session.execute(
            select(UsuarioOrganizacao).where(UsuarioOrganizacao.usuario_id == usuario.id)
        )
        .scalars()
        .all()
    )
    assert len(vinculos) == 1


def test_cliente_importador_tem_organizacao(db, organizacao):
    """O modelo de negocio sempre tem `organizacao_id` preenchido."""
    cliente = criar_cliente(db.session, organizacao)
    assert cliente.organizacao_id == organizacao.id
    assert isinstance(cliente, ClienteImportador)
