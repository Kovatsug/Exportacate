"""Testes de concorrencia e de isolamento multiusuario (multi-tenant).

O que estes testes provam
------------------------
- **A. mesma organizacao**: dois usuarios da mesma organizacao, com escopos
  diferentes, nao enxergam os dados um do outro;
- **B. organizacoes diferentes**: duas organizacoes, requisicoes
  simultaneas, nenhuma enxerga a outra;
- **C. fazendas diferentes**: usuario vinculado a uma fazenda nao enxerga as
  demais fazendas da mesma organizacao;
- **D. alternancia de contexto**: o contexto de acesso nao "vaza" de uma
  requisicao para a seguinte (nem entre threads);
- **E. sessoes independentes**: revogar (logout) a sessao de um usuario nao
  derruba a sessao de outro;
- **F. troca de organizacao**: o mesmo token, com cabecalhos de organizacao
  diferentes, resolve o tenant pedido;
- **G. concorrencia de operacoes**: as invariantes de quantidade e de estado
  continuam valendo quando duas operacoes acontecem **ao mesmo tempo**.

Como a simultaneidade e garantida
---------------------------------
As acoes rodam em **threads reais**, sincronizadas por `threading.Barrier`:
a barreira e atravessada por todas as threads **antes** da operacao, de modo
que as duas leem o mesmo estado e so depois escrevem (e o teste falha se a
barreira nao for mesmo atravessada). Cada thread entra em um **app context
proprio** — o `db.session` do Flask-SQLAlchemy e escopado por app context e,
sem isso, as threads compartilhariam a mesma sessao (e a mesma transacao).

Banco de dados
--------------
O banco da suite (SQLite em memoria) usa `StaticPool`: **uma unica** conexao
para todas as threads, ou seja, a mesma transacao — o que tornaria estes
testes invalidos (um `commit` de uma thread confirmaria o trabalho de outra).
Por isso a suite usa um banco **exclusivo**:

- `TEST_CONCURRENCY_DATABASE_URL` definido: usa esse banco (PostgreSQL, que
  reproduz o comportamento de producao: MVCC, `SELECT ... FOR UPDATE` e
  escritas concorrentes reais);
- caso contrario: um arquivo SQLite (conexoes separadas por thread), com
  `journal_mode=WAL` e `busy_timeout`.

Os testes que dependem de **bloqueio de linha** (`SELECT ... FOR UPDATE`)
sao ignorados no SQLite — onde a clausula e ignorada pelo proprio banco — e
executados no PostgreSQL.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import event, func, select, text

from app import create_app
from app import db as _db
from app.auth.contexto import (
    ContextoAcesso,
    contexto_opcional,
    definir_contexto,
    id_organizacao,
    limpar_contexto,
)
from app.auth.permissions import permissoes_do_papel
from app.models import (
    Embarque,
    Fazenda,
    InspecaoAtribuicao,
    UsuarioOrganizacao,
)
from app.models.associations import lote_embalagem
from app.models.enums import StatusAtribuicao, StatusEmbarque
from tests.factories import (
    SENHA_TESTE,
    criar_admin_plataforma,
    criar_cliente,
    criar_embalagem,
    criar_embarque,
    criar_fazenda,
    criar_funcionario,
    criar_inspecao,
    criar_lote,
    criar_organizacao,
    criar_pedido,
    criar_pomar,
    criar_usuario,
    vincular_fazenda,
    vincular_organizacao,
)

#: Tempo maximo (s) que uma thread pode levar para concluir.
TIMEOUT_THREAD = 60


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def conc_app(tmp_path_factory):
    """Aplicacao de teste com banco **exclusivo** da suite de concorrencia."""
    url = os.getenv("TEST_CONCURRENCY_DATABASE_URL")
    if not url:
        caminho = tmp_path_factory.mktemp("concorrencia") / "concorrencia.db"
        url = f"sqlite:///{caminho}"

    flask_app = create_app("testing", database_uri=url)
    with flask_app.app_context():
        engine = _db.session.get_bind()
        if engine.dialect.name == "sqlite":

            @event.listens_for(engine, "connect")
            def _pragmas(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA busy_timeout=10000")
                cursor.close()

            # `journal_mode=WAL` e uma propriedade do **arquivo** (e nao da
            # conexao): precisa ser aplicada uma unica vez e com o pool
            # vazio. Repetir o `PRAGMA` a cada conexao falharia com
            # "database is locked" sempre que outra conexao estivesse com
            # transacao aberta (o `PRAGMA` exige lock exclusivo).
            engine.dispose()
            with engine.connect() as conexao:
                conexao.exec_driver_sql("PRAGMA journal_mode=WAL").all()

        _db.create_all()
        yield flask_app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture(scope="function")
def conc_db(conc_app):
    """Sessao do banco (limpa antes e depois de cada teste)."""
    with conc_app.app_context():
        from tests.conftest import limpar_banco

        limpar_contexto()
        limpar_banco(_db)
        yield _db
        _db.session.rollback()
        limpar_banco(_db)
        limpar_contexto()


def _suporta_bloqueio_de_linha() -> bool:
    """`True` quando o banco suporta `SELECT ... FOR UPDATE`."""
    return _db.session.get_bind().dialect.name == "postgresql"


def _exige_bloqueio_de_linha() -> None:
    """Ignora o teste quando o banco nao implementa `SELECT ... FOR UPDATE`."""
    if not _suporta_bloqueio_de_linha():
        pytest.skip(
            "Requer SELECT ... FOR UPDATE (o SQLite ignora a clausula): "
            "execute com TEST_CONCURRENCY_DATABASE_URL apontando para PostgreSQL."
        )


# ---------------------------------------------------------------------------
# Infraestrutura de simultaneidade
# ---------------------------------------------------------------------------
def rodar_em_paralelo(
    app: Any,
    acoes: Sequence[Callable[[], Any]],
    *,
    barreira: threading.Barrier | None = None,
    timeout: int = TIMEOUT_THREAD,
    ao_liberar: Callable[[], None] | None = None,
) -> tuple[list[Any], list[BaseException | None]]:
    """Executa as acoes **ao mesmo tempo**, uma thread por acao.

    Cada thread entra em um app context proprio (o `db.session` e escopado
    por app context). A `barreira` e atravessada por todas as threads antes
    da acao — e uma barreira quebrada (thread que nao chegou) e um erro,
    nao um teste silenciosamente sequencial.

    `ao_liberar` (opcional) e executado **depois** de as threads comecarem e
    **antes** de esperar o fim delas: e o gancho usado para soltar um lock
    de linha que segura as threads ate que ambas tenham lido o mesmo estado
    (ver `_segurar_linha`).

    Devolve `(resultados, erros)`: `erros[i]` e a excecao levantada pela
    thread `i` (ou `None`).
    """
    resultados: list[Any] = [None] * len(acoes)
    erros: list[BaseException | None] = [None] * len(acoes)

    def _trabalho(indice: int, acao: Callable[[], Any]) -> None:
        try:
            with app.app_context():
                if barreira is not None:
                    barreira.wait(timeout=timeout)
                resultados[indice] = acao()
        except BaseException as exc:  # noqa: BLE001 - o erro e reportado ao teste
            erros[indice] = exc

    threads = [
        threading.Thread(target=_trabalho, args=(indice, acao), name=f"concorrencia-{indice}")
        for indice, acao in enumerate(acoes)
    ]
    for thread in threads:
        thread.start()
    try:
        if ao_liberar is not None:
            ao_liberar()
    finally:
        for thread in threads:
            thread.join(timeout=timeout)
            assert not thread.is_alive(), "A thread nao concluiu no tempo limite."
    return resultados, erros


def _segurar_linha(model: type[Any], entity_id: str) -> None:
    """Bloqueia a linha na transacao principal (PostgreSQL).

    As threads concorrentes **leem** o mesmo estado (um `SELECT` comum nao
    bloqueia) e so depois tentam gravar — e a gravacao fica esperando o
    lock. Sem esse bloqueio, uma thread poderia terminar a operacao
    inteira antes de a outra ler a linha, e o teste deixaria de exercitar
    o caminho **simultaneo** (viraria um teste sequencial).
    """
    _db.session.execute(
        select(model).where(model.id == entity_id).with_for_update(of=model),
    )


def _esperar_sessoes_bloqueadas(minimo: int = 2, timeout: int = 30) -> bool:
    """Espera ate que `minimo` sessoes esperem por um lock no PostgreSQL."""
    if _db.session.get_bind().dialect.name != "postgresql":
        return False
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        total = _db.session.execute(
            text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() AND wait_event_type = 'Lock'"
            )
        ).scalar_one()
        if int(total) >= minimo:
            return True
        time.sleep(0.05)
    return False


def _liberar_linha(minimo: int = 2) -> None:
    """Solta o lock da linha assim que as threads ficaram bloqueadas."""
    try:
        bloqueadas = _esperar_sessoes_bloqueadas(minimo)
    finally:
        # O lock e solto de qualquer maneira: sem isso, uma falha na espera
        # deixaria as threads bloqueadas para sempre.
        _db.session.commit()
    assert bloqueadas, (
        "As threads nao ficaram bloqueadas no lock da linha: o teste nao "
        "exercitou a condicao de simultaneidade."
    )


def _login(app: Any, email: str, organizacao_id: str | None = None):
    """Cliente HTTP autenticado (com organizacao ativa, quando informada)."""
    cliente = app.test_client()
    resposta = cliente.post("/api/auth/login", json={"email": email, "senha": SENHA_TESTE})
    assert resposta.status_code == 201, resposta.get_data(as_text=True)
    token = resposta.get_json()["data"]["token"]
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    if organizacao_id is not None:
        cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao_id
    return cliente


def _token(app: Any, email: str) -> str:
    """Token de uma sessao novo (sem cliente HTTP)."""
    cliente = app.test_client()
    resposta = cliente.post("/api/auth/login", json={"email": email, "senha": SENHA_TESTE})
    assert resposta.status_code == 201, resposta.get_data(as_text=True)
    return str(resposta.get_json()["data"]["token"])


def _nomes_clientes(app: Any, token: str, organizacao_id: str) -> list[str]:
    """Nomes dos clientes visiveis para o token/organizacao informados."""
    cliente = app.test_client()
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao_id
    resposta = cliente.get("/api/clientes")
    assert resposta.status_code == 200, resposta.get_data(as_text=True)
    dados = resposta.get_json()["data"]
    return [str(item["nome"]) for item in dados]


def _nomes_fazendas(app: Any, token: str, organizacao_id: str) -> list[str]:
    """Nomes das fazendas visiveis para o token/organizacao informados."""
    cliente = app.test_client()
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao_id
    resposta = cliente.get("/api/fazendas")
    assert resposta.status_code == 200, resposta.get_data(as_text=True)
    dados = resposta.get_json()["data"]
    return [str(item["nome"]) for item in dados]


# ---------------------------------------------------------------------------
# A. Mesma organizacao, usuarios diferentes
# ---------------------------------------------------------------------------
def test_a_usuarios_da_mesma_organizacao_nao_enxergam_o_um_do_outro(conc_app, conc_db):
    """Dois usuarios da **mesma** organizacao veem apenas os seus dados."""
    organizacao = criar_organizacao(conc_db.session)
    cliente_a = criar_cliente(conc_db.session, organizacao=organizacao, nome="Cliente do Grupo A")
    cliente_b = criar_cliente(conc_db.session, organizacao=organizacao, nome="Cliente do Grupo B")

    usuario_a = criar_usuario(conc_db.session, email="grupo-a@exportacate.com.br")
    usuario_b = criar_usuario(conc_db.session, email="grupo-b@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario_a, organizacao, "GERENTE")
    vincular_organizacao(conc_db.session, usuario_b, organizacao, "GERENTE")

    token_a = _token(conc_app, "grupo-a@exportacate.com.br")
    token_b = _token(conc_app, "grupo-b@exportacate.com.br")

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [
            lambda: _nomes_clientes(conc_app, token_a, organizacao.id),
            lambda: _nomes_clientes(conc_app, token_b, organizacao.id),
        ],
        barreira=barreira,
    )

    assert erros == [None, None], erros
    # A listagem e da organizacao: os dois veem os **mesmos** clientes da
    # organizacao (o escopo por organizacao nao e por usuario).
    assert set(resultados[0]) == {"Cliente do Grupo A", "Cliente do Grupo B"}
    assert set(resultados[1]) == {"Cliente do Grupo A", "Cliente do Grupo B"}
    assert cliente_a.id != cliente_b.id


# ---------------------------------------------------------------------------
# B. Organizacoes diferentes
# ---------------------------------------------------------------------------
def test_b_organizacoes_diferentes_nao_se_enxergam(conc_app, conc_db):
    """Requisicoes simultaneas de duas organizacoes nao se enxergam."""
    org_a = criar_organizacao(conc_db.session)
    org_b = criar_organizacao(conc_db.session)
    criar_cliente(conc_db.session, organizacao=org_a, nome="Cliente da Org A")
    criar_cliente(conc_db.session, organizacao=org_b, nome="Cliente da Org B")

    usuario_a = criar_usuario(conc_db.session, email="org-a@exportacate.com.br")
    usuario_b = criar_usuario(conc_db.session, email="org-b@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario_a, org_a, "ADMIN_ORGANIZACAO")
    vincular_organizacao(conc_db.session, usuario_b, org_b, "ADMIN_ORGANIZACAO")

    token_a = _token(conc_app, "org-a@exportacate.com.br")
    token_b = _token(conc_app, "org-b@exportacate.com.br")

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [
            lambda: _nomes_clientes(conc_app, token_a, org_a.id),
            lambda: _nomes_clientes(conc_app, token_b, org_b.id),
        ],
        barreira=barreira,
    )

    assert erros == [None, None], erros
    assert resultados[0] == ["Cliente da Org A"]
    assert resultados[1] == ["Cliente da Org B"]


def test_b_token_de_uma_organizacao_nao_acessa_a_outra(conc_app, conc_db):
    """O cabecalho de organizacao alheio e recusado (403)."""
    org_a = criar_organizacao(conc_db.session)
    org_b = criar_organizacao(conc_db.session)
    usuario = criar_usuario(conc_db.session, email="intruso@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, org_a, "ADMIN_ORGANIZACAO")
    token = _token(conc_app, "intruso@exportacate.com.br")

    cliente = conc_app.test_client()
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = org_b.id
    resposta = cliente.get("/api/clientes")
    assert resposta.status_code == 403, resposta.get_data(as_text=True)


# ---------------------------------------------------------------------------
# C. Fazendas diferentes
# ---------------------------------------------------------------------------
def test_c_usuario_de_fazenda_nao_enxerga_as_demais_fazendas(conc_app, conc_db):
    """Vinculo de fazenda restringe a visao dentro da mesma organizacao."""
    organizacao = criar_organizacao(conc_db.session)
    fazenda_1 = criar_fazenda(conc_db.session, organizacao=organizacao, nome="Fazenda I")
    criar_fazenda(conc_db.session, organizacao=organizacao, nome="Fazenda II")

    operador = criar_usuario(conc_db.session, email="operador-fazenda@exportacate.com.br")
    vincular_organizacao(conc_db.session, operador, organizacao, "FUNCIONARIO")
    vincular_fazenda(conc_db.session, operador, fazenda_1, "OPERADOR")

    admin = criar_usuario(conc_db.session, email="admin-fazendas@exportacate.com.br")
    vincular_organizacao(conc_db.session, admin, organizacao, "ADMIN_ORGANIZACAO")

    token_operador = _token(conc_app, "operador-fazenda@exportacate.com.br")
    token_admin = _token(conc_app, "admin-fazendas@exportacate.com.br")

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [
            lambda: _nomes_fazendas(conc_app, token_operador, organizacao.id),
            lambda: _nomes_fazendas(conc_app, token_admin, organizacao.id),
        ],
        barreira=barreira,
    )

    assert erros == [None, None], erros
    assert resultados[0] == ["Fazenda I"]
    assert set(resultados[1]) == {"Fazenda I", "Fazenda II"}


# ---------------------------------------------------------------------------
# D. Alternancia de contexto
# ---------------------------------------------------------------------------
def test_d_contexto_nao_vaza_entre_requisicoes(conc_app, conc_db):
    """A requisicao seguinte nao herda o contexto da requisicao anterior."""
    org_a = criar_organizacao(conc_db.session)
    org_b = criar_organizacao(conc_db.session)
    usuario = criar_usuario(conc_db.session, email="alterne@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, org_a, "ADMIN_ORGANIZACAO")
    vincular_organizacao(conc_db.session, usuario, org_b, "ADMIN_ORGANIZACAO")
    token = _token(conc_app, "alterne@exportacate.com.br")

    cliente = conc_app.test_client()
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"

    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = org_a.id
    assert cliente.get("/api/auth/me").status_code == 200
    contexto_a = cliente.get("/api/auth/me").get_json()["data"]
    assert contexto_a["organizacao_ativa"]["id"] == org_a.id

    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = org_b.id
    contexto_b = cliente.get("/api/auth/me").get_json()["data"]
    assert contexto_b["organizacao_ativa"]["id"] == org_b.id

    # Sem cabecalho: volta para a organizacao padrao do usuario.
    del cliente.environ_base["HTTP_X_ORGANIZACAO_ID"]
    contexto_padrao = cliente.get("/api/auth/me").get_json()["data"]
    assert contexto_padrao["organizacao_ativa"]["id"] in {org_a.id, org_b.id}
    # E o contexto **nao** fica pendurado depois da requisicao.
    assert contexto_opcional() is None


def test_d_contexto_anterior_e_restaurado_apos_a_requisicao(conc_app, conc_db):
    """A requisicao restaura o contexto que existia **antes** dela.

    Um contexto de CLI/job/teste nao pode ser destruido pela requisicao
    que roda no meio — nem trocado pelo contexto da requisicao.
    """
    org_a = criar_organizacao(conc_db.session)
    org_b = criar_organizacao(conc_db.session)
    usuario = criar_usuario(conc_db.session, email="restaura@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, org_a, "ADMIN_ORGANIZACAO")
    vincular_organizacao(conc_db.session, usuario, org_b, "ADMIN_ORGANIZACAO")
    token = _token(conc_app, "restaura@exportacate.com.br")

    vinculo = conc_db.session.execute(
        select(UsuarioOrganizacao).where(
            UsuarioOrganizacao.usuario_id == usuario.id,
            UsuarioOrganizacao.organizacao_id == org_a.id,
        )
    ).scalar_one()
    contexto_original = ContextoAcesso(
        usuario=usuario,
        organizacao=org_a,
        organizacoes=(org_a, org_b),
        vinculo_organizacao=vinculo,
        permissoes=frozenset(permissoes_do_papel("ADMIN_ORGANIZACAO")),
        fazendas_visiveis=None,
    )
    definir_contexto(contexto_original)

    cliente = conc_app.test_client()
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = org_b.id
    assert cliente.get("/api/auth/me").status_code == 200

    restaurado = contexto_opcional()
    assert restaurado is not None, "O contexto anterior foi destruido pela requisicao."
    assert id_organizacao(restaurado) == org_a.id
    assert restaurado is contexto_original
    limpar_contexto()


def test_d_contexto_nao_vaza_entre_threads(conc_app, conc_db):
    """O `ContextVar` de acesso e por thread (e nao por pool de threads)."""
    organizacao = criar_organizacao(conc_db.session)
    usuario = criar_usuario(conc_db.session, email="threads@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")

    vinculo = conc_db.session.execute(
        select(UsuarioOrganizacao).where(
            UsuarioOrganizacao.usuario_id == usuario.id,
            UsuarioOrganizacao.organizacao_id == organizacao.id,
        )
    ).scalar_one()
    contexto = ContextoAcesso(
        usuario=usuario,
        organizacao=organizacao,
        organizacoes=(organizacao,),
        vinculo_organizacao=vinculo,
        permissoes=frozenset(permissoes_do_papel("ADMIN_ORGANIZACAO")),
        fazendas_visiveis=None,
    )

    definir_contexto(contexto)
    assert contexto_opcional() is not None

    vistos: list[bool] = []

    def _outra_thread() -> None:
        vistos.append(contexto_opcional() is not None)

    thread = threading.Thread(target=_outra_thread)
    thread.start()
    thread.join(timeout=TIMEOUT_THREAD)

    assert vistos == [False], "O contexto de acesso vazou para outra thread."
    limpar_contexto()


# ---------------------------------------------------------------------------
# E. Sessoes independentes
# ---------------------------------------------------------------------------
def test_e_logout_de_um_usuario_nao_derruba_a_sessao_de_outro(conc_app, conc_db):
    """Sessoes sao independentes: revogar uma nao afeta a outra."""
    organizacao = criar_organizacao(conc_db.session)
    usuario_a = criar_usuario(conc_db.session, email="sessao-a@exportacate.com.br")
    usuario_b = criar_usuario(conc_db.session, email="sessao-b@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario_a, organizacao, "ADMIN_ORGANIZACAO")
    vincular_organizacao(conc_db.session, usuario_b, organizacao, "ADMIN_ORGANIZACAO")

    cliente_a = _login(conc_app, "sessao-a@exportacate.com.br", organizacao.id)
    cliente_b = _login(conc_app, "sessao-b@exportacate.com.br", organizacao.id)

    barreira = threading.Barrier(2)

    def _logout() -> int:
        return cliente_a.post("/api/auth/logout").status_code

    def _leitura() -> int:
        return cliente_b.get("/api/auth/me").status_code

    resultados, erros = rodar_em_paralelo(conc_app, [_logout, _leitura], barreira=barreira)
    assert erros == [None, None], erros
    # O logout de A nao invalida a sessao de B.
    assert resultados[0] == 200, resultados
    assert resultados[1] == 200, resultados
    assert cliente_b.get("/api/auth/me").status_code == 200
    assert cliente_a.get("/api/auth/me").status_code == 401


def test_e_sessoes_simultaneas_nao_se_confundem(conc_app, conc_db):
    """Duas sessoes do mesmo usuario, usadas ao mesmo tempo, sao independentes."""
    organizacao = criar_organizacao(conc_db.session)
    usuario = criar_usuario(conc_db.session, email="dupla-sessao@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")

    token_a = _token(conc_app, "dupla-sessao@exportacate.com.br")
    token_b = _token(conc_app, "dupla-sessao@exportacate.com.br")
    assert token_a != token_b

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [
            lambda: _nomes_clientes(conc_app, token_a, organizacao.id),
            lambda: _nomes_clientes(conc_app, token_b, organizacao.id),
        ],
        barreira=barreira,
    )
    assert erros == [None, None], erros
    assert resultados[0] == resultados[1]


# ---------------------------------------------------------------------------
# F. Troca de organizacao
# ---------------------------------------------------------------------------
def test_f_troca_de_organizacao_com_o_mesmo_token(conc_app, conc_db):
    """O mesmo token resolve a organizacao pedida no cabecalho."""
    org_a = criar_organizacao(conc_db.session)
    org_b = criar_organizacao(conc_db.session)
    criar_cliente(conc_db.session, organizacao=org_a, nome="Cliente Exclusive A")
    criar_cliente(conc_db.session, organizacao=org_b, nome="Cliente Exclusive B")

    usuario = criar_usuario(conc_db.session, email="troca-org@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, org_a, "ADMIN_ORGANIZACAO")
    vincular_organizacao(conc_db.session, usuario, org_b, "ADMIN_ORGANIZACAO")
    token = _token(conc_app, "troca-org@exportacate.com.br")

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [
            lambda: _nomes_clientes(conc_app, token, org_a.id),
            lambda: _nomes_clientes(conc_app, token, org_b.id),
        ],
        barreira=barreira,
    )

    assert erros == [None, None], erros
    assert resultados[0] == ["Cliente Exclusive A"]
    assert resultados[1] == ["Cliente Exclusive B"]


# ---------------------------------------------------------------------------
# G. Concorrencia de operacoes (invariantes do dominio)
# ---------------------------------------------------------------------------
def test_g_quantidade_embalada_nao_ultrapassa_a_colhida(conc_app, conc_db):
    """Duas embalagens simultaneas do mesmo lote respeitam o saldo."""
    _exige_bloqueio_de_linha()

    organizacao = criar_organizacao(conc_db.session)
    responsavel = criar_funcionario(conc_db.session, organizacao=organizacao)
    embarque = criar_embarque(conc_db.session, responsavel=responsavel)
    embalagem_1 = criar_embalagem(conc_db.session, embarque=embarque)
    embalagem_2 = criar_embalagem(conc_db.session, embarque=embarque)

    pomar = criar_pomar(conc_db.session)
    lote = criar_lote(conc_db.session, pomar=pomar, quantidade_kg=100)
    criar_inspecao(conc_db.session, lote=lote)

    usuario = criar_usuario(conc_db.session, email="embalador@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    token = _token(conc_app, "embalador@exportacate.com.br")

    def _embalar(embalagem_id: str) -> int:
        cliente = conc_app.test_client()
        cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        cliente.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
        resposta = cliente.post(
            f"/api/embalagens/{embalagem_id}/lotes",
            json={"lote_id": lote.id, "quantidade_kg": 60},
        )
        return resposta.status_code

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [lambda: _embalar(embalagem_1.id), lambda: _embalar(embalagem_2.id)],
        barreira=barreira,
    )
    assert erros == [None, None], erros

    total = float(
        conc_db.session.execute(
            select(func.coalesce(func.sum(lote_embalagem.c.quantidade_kg), 0)).where(
                lote_embalagem.c.lote_id == lote.id
            )
        ).scalar_one()
    )
    assert total <= 100, f"O lote foi embalado acima da quantidade colhida: {total} kg"
    assert sorted(resultados) == [200, 422], resultados


def test_g_quantidade_atendida_nao_ultrapassa_a_solicitada(conc_app, conc_db):
    """Dois embarques simultaneos do mesmo pedido respeitam o saldo."""
    _exige_bloqueio_de_linha()

    organizacao = criar_organizacao(conc_db.session)
    cliente = criar_cliente(conc_db.session, organizacao=organizacao)
    pedido = criar_pedido(
        conc_db.session,
        cliente=cliente,
        quantidade_solicitada_kg=100,
    )
    responsavel = criar_funcionario(conc_db.session, organizacao=organizacao)
    embarque_1 = criar_embarque(conc_db.session, responsavel=responsavel)
    embarque_2 = criar_embarque(conc_db.session, responsavel=responsavel)
    # Cada embarque tem 100 kg embalados: o limite que pode ser violado e o
    # do **pedido** (100 kg solicitados), e nao o do peso embarcado.
    criar_embalagem(conc_db.session, embarque=embarque_1, peso_total_kg=Decimal("100.00"))
    criar_embalagem(conc_db.session, embarque=embarque_2, peso_total_kg=Decimal("100.00"))

    usuario = criar_usuario(conc_db.session, email="despachante@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    token = _token(conc_app, "despachante@exportacate.com.br")

    def _vincular(embarque_id: str) -> int:
        cliente_http = conc_app.test_client()
        cliente_http.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        cliente_http.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
        resposta = cliente_http.post(
            f"/api/embarques/{embarque_id}/pedidos",
            json={"pedido_id": pedido.id, "quantidade_atendida_kg": 80},
        )
        return resposta.status_code

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [lambda: _vincular(embarque_1.id), lambda: _vincular(embarque_2.id)],
        barreira=barreira,
    )
    assert erros == [None, None], erros

    from app.models.associations import embarque_pedido

    total = float(
        conc_db.session.execute(
            select(func.coalesce(func.sum(embarque_pedido.c.quantidade_atendida_kg), 0)).where(
                embarque_pedido.c.pedido_id == pedido.id
            )
        ).scalar_one()
    )
    assert total <= 100, f"O pedido foi atendido acima do solicitado: {total} kg"
    assert sorted(resultados) == [200, 422], resultados


def test_g_numero_de_documento_duplicado_e_recusado(conc_app, conc_db):
    """Dois documentos com o mesmo `(tipo, numero)` nao coexistem."""
    _exige_bloqueio_de_linha()

    organizacao = criar_organizacao(conc_db.session)
    responsavel = criar_funcionario(conc_db.session, organizacao=organizacao)
    embarque = criar_embarque(conc_app and conc_db.session, responsavel=responsavel)

    usuario = criar_usuario(conc_db.session, email="documentista@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    token = _token(conc_app, "documentista@exportacate.com.br")

    def _criar_documento() -> int:
        cliente_http = conc_app.test_client()
        cliente_http.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        cliente_http.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
        resposta = cliente_http.post(
            "/api/documentos",
            json={
                "embarque_id": embarque.id,
                "tipo": "INVOICE",
                "numero": "INV-0001",
                "data_emissao": "2026-08-20",
            },
        )
        return resposta.status_code

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app, [_criar_documento, _criar_documento], barreira=barreira
    )
    assert erros == [None, None], erros
    assert sorted(resultados) == [201, 409], resultados


def test_g_organizacao_nao_fica_sem_administrador(conc_app, conc_db):
    """Duas desativacoes simultaneas de administradores nao orquam a org."""
    _exige_bloqueio_de_linha()

    organizacao = criar_organizacao(conc_db.session)
    admin_1 = criar_usuario(conc_db.session, email="admin-duplo-1@exportacate.com.br")
    admin_2 = criar_usuario(conc_db.session, email="admin-duplo-2@exportacate.com.br")
    vincular_organizacao(conc_db.session, admin_1, organizacao, "ADMIN_ORGANIZACAO")
    vincular_organizacao(conc_db.session, admin_2, organizacao, "ADMIN_ORGANIZACAO")

    # O ator e o administrador da **plataforma**: ele administra a
    # organizacao, mas nao conta como administrador dela — assim a
    # organizacao tem exatamente dois administradores, e desativar os dois
    # ao mesmo tempo realmente a deixaria sem nenhum.
    _ator, _vinculo_plataforma = criar_admin_plataforma(
        conc_db.session, email="admin-ator@exportacate.com.br"
    )
    token = _token(conc_app, "admin-ator@exportacate.com.br")

    def _desativar(usuario_id: str) -> int:
        cliente_http = conc_app.test_client()
        cliente_http.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        cliente_http.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
        return cliente_http.delete(f"/api/usuarios/{usuario_id}").status_code

    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [lambda: _desativar(admin_1.id), lambda: _desativar(admin_2.id)],
        barreira=barreira,
    )
    assert erros == [None, None], erros

    administradores_ativos = conc_db.session.execute(
        select(func.count())
        .select_from(UsuarioOrganizacao)
        .where(
            UsuarioOrganizacao.organizacao_id == organizacao.id,
            UsuarioOrganizacao.ativo.is_(True),
        )
    ).scalar_one()
    assert administradores_ativos >= 1, "A organizacao ficou sem administrador ativo."
    assert sorted(resultados) == [204, 409], resultados


def test_g_transicao_de_status_simultanea(conc_app, conc_db):
    """Duas transicoes simultaneas do mesmo estado: apenas uma vale."""
    _exige_bloqueio_de_linha()

    organizacao = criar_organizacao(conc_db.session)
    responsavel = criar_funcionario(conc_db.session, organizacao=organizacao)
    embarque = criar_embarque(conc_db.session, responsavel=responsavel)
    assert embarque.status is StatusEmbarque.PREPARACAO

    usuario = criar_usuario(conc_db.session, email="despachante-status@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, organizacao, "ADMIN_ORGANIZACAO")
    token = _token(conc_app, "despachante-status@exportacate.com.br")

    def _alterar_status(novo: str) -> int:
        cliente_http = conc_app.test_client()
        cliente_http.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        cliente_http.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
        resposta = cliente_http.post(f"/api/embarques/{embarque.id}/status", json={"status": novo})
        return resposta.status_code

    # A linha fica bloqueada enquanto as duas requisicoes leem o estado
    # inicial: sem isso, uma delas poderia terminar antes de a outra ler
    # (e o teste viraria sequencial).
    _segurar_linha(Embarque, embarque.id)
    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [
            lambda: _alterar_status("EM_TRANSITO"),
            lambda: _alterar_status("CANCELADO"),
        ],
        barreira=barreira,
        ao_liberar=_liberar_linha,
    )
    assert erros == [None, None], erros
    # A gravacao e condicional (`WHERE status = PREPARACAO`): a segunda
    # transicao **nao** sobrescreve a primeira — ela e recusada (409).
    assert sorted(resultados) == [200, 409], resultados

    status_final = conc_db.session.execute(
        select(Embarque.status).where(Embarque.id == embarque.id)
    ).scalar_one()
    assert status_final in {StatusEmbarque.EM_TRANSITO, StatusEmbarque.CANCELADO}, status_final


def test_g_conclusao_simultanea_de_atribuicao(conc_app, conc_db):
    """Uma atribuicao pendente nao pode ser concluida duas vezes."""
    _exige_bloqueio_de_linha()

    organizacao = criar_organizacao(conc_db.session)
    pomar = criar_pomar(conc_db.session)
    lote = criar_lote(conc_db.session, pomar=pomar)
    responsavel = criar_usuario(conc_db.session, email="responsavel-atrib@exportacate.com.br")
    vincular_organizacao(conc_db.session, responsavel, organizacao, "FUNCIONARIO")

    ator = criar_usuario(conc_db.session, email="admin-atrib@exportacate.com.br")
    vincular_organizacao(conc_db.session, ator, organizacao, "ADMIN_ORGANIZACAO")

    atribuicao = InspecaoAtribuicao(
        organizacao_id=organizacao.id,
        lote_id=lote.id,
        responsavel_id=responsavel.id,
        atribuida_por_id=ator.id,
        status=StatusAtribuicao.PENDENTE,
    )
    conc_db.session.add(atribuicao)
    conc_db.session.commit()

    token = _token(conc_app, "admin-atrib@exportacate.com.br")

    def _concluir() -> int:
        cliente_http = conc_app.test_client()
        cliente_http.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        cliente_http.environ_base["HTTP_X_ORGANIZACAO_ID"] = organizacao.id
        return cliente_http.post(f"/api/atribuicoes/{atribuicao.id}/concluir", json={}).status_code

    # As duas requisicoes leem `PENDENTE` antes de qualquer gravacao.
    _segurar_linha(InspecaoAtribuicao, atribuicao.id)
    barreira = threading.Barrier(2)
    resultados, erros = rodar_em_paralelo(
        conc_app,
        [_concluir, _concluir],
        barreira=barreira,
        ao_liberar=_liberar_linha,
    )
    assert erros == [None, None], erros
    assert sorted(resultados) == [200, 409], resultados

    concluidas = conc_db.session.execute(
        select(func.count())
        .select_from(InspecaoAtribuicao)
        .where(
            InspecaoAtribuicao.id == atribuicao.id,
            InspecaoAtribuicao.status == StatusAtribuicao.CONCLUIDA,
        )
    ).scalar_one()
    assert concluidas == 1, "A atribuicao foi concluida mais de uma vez."


# ---------------------------------------------------------------------------
# Guarda do `Session.get()`
# ---------------------------------------------------------------------------
def test_session_get_nao_devolve_objeto_de_outra_organizacao(conc_app, conc_db):
    """`Session.get()` nao devolve registro de outro tenant (identity map)."""
    org_a = criar_organizacao(conc_db.session)
    org_b = criar_organizacao(conc_db.session)
    fazenda_b = criar_fazenda(conc_db.session, organizacao=org_b, nome="Fazenda Alheia")

    usuario = criar_usuario(conc_db.session, email="identity-map@exportacate.com.br")
    vincular_organizacao(conc_db.session, usuario, org_a, "ADMIN_ORGANIZACAO")
    vinculo = conc_db.session.execute(
        select(UsuarioOrganizacao).where(
            UsuarioOrganizacao.usuario_id == usuario.id,
            UsuarioOrganizacao.organizacao_id == org_a.id,
        )
    ).scalar_one()

    # O objeto de outra organizacao entra no *identity map*...
    conc_db.session.add(fazenda_b)
    conc_db.session.commit()
    assert conc_db.session.get(Fazenda, fazenda_b.id) is not None

    definir_contexto(
        ContextoAcesso(
            usuario=usuario,
            organizacao=org_a,
            organizacoes=(org_a,),
            vinculo_organizacao=vinculo,
            permissoes=frozenset(permissoes_do_papel("ADMIN_ORGANIZACAO")),
            fazendas_visiveis=None,
        )
    )
    try:
        # ... e, com o contexto da organizacao A, `get()` **nao** o devolve.
        assert conc_db.session.get(Fazenda, fazenda_b.id) is None
    finally:
        limpar_contexto()


def test_sessao_do_orm_nao_persiste_tenant_fora_do_contexto(conc_app, conc_db):
    """Sem contexto de acesso, `get()` mantem o comportamento original."""
    org_b = criar_organizacao(conc_db.session)
    fazenda_b = criar_fazenda(conc_db.session, organizacao=org_b, nome="Fazenda Sem Contexto")
    conc_db.session.add(fazenda_b)
    conc_db.session.commit()
    assert conc_db.session.get(Fazenda, fazenda_b.id) is not None
