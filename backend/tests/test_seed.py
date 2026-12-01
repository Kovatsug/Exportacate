"""Testes do seed de demonstracao do Exportacate.

Os testes rodam exclusivamente sobre SQLite em memoria: o banco do Supabase
nunca e acessado.
"""

from __future__ import annotations

import io
import sqlite3
import sys
import uuid
from datetime import date

import pytest
from sqlalchemy import event, func, or_, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.seed as seed_module
from app import create_app, db
from app.models import (
    ClienteImportador,
    DocumentoExportacao,
    Embalagem,
    Embarque,
    Fazenda,
    Funcionario,
    InspecaoQualidade,
    LoteColheita,
    Organizacao,
    Pagamento,
    Pedido,
    Pomar,
    ResultadoInspecao,
    StatusPagamento,
    TipoEmbalagem,
    Usuario,
    UsuarioFazenda,
    UsuarioOrganizacao,
    embarque_pedido,
    lote_embalagem,
)
from app.seed import (
    ENTIDADES,
    FAZENDAS,
    LOTES,
    ORGANIZACAO,
    POMARES,
    SeedAmbiguityError,
    SeedConflictError,
    SeedReport,
    SeedSessionError,
    seed_data,
)

MODELOS: dict[str, type] = {
    "Fazenda": Fazenda,
    "Pomar": Pomar,
    "Funcionario": Funcionario,
    "LoteColheita": LoteColheita,
    "InspecaoQualidade": InspecaoQualidade,
    "Embalagem": Embalagem,
    "Embarque": Embarque,
    "ClienteImportador": ClienteImportador,
    "Pedido": Pedido,
    "DocumentoExportacao": DocumentoExportacao,
    "Pagamento": Pagamento,
}


@event.listens_for(Engine, "connect")
def _ativar_chaves_estrangeiras(dbapi_connection, connection_record) -> None:
    """Faz o SQLite dos testes validar as chaves estrangeiras."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@pytest.fixture
def app():
    """Aplicacao de teste com um SQLite em memoria recem-criado por teste."""
    flask_app = create_app("testing")
    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


def _contagens(session: Session) -> dict[str, int]:
    """Conta os registros de todas as tabelas (entidades + associativas)."""
    contagens = {
        nome: session.execute(select(func.count()).select_from(modelo)).scalar_one()
        for nome, modelo in MODELOS.items()
    }
    contagens["lote_embalagem"] = session.execute(
        select(func.count()).select_from(lote_embalagem)
    ).scalar_one()
    contagens["embarque_pedido"] = session.execute(
        select(func.count()).select_from(embarque_pedido)
    ).scalar_one()
    return contagens


def _identificadores(session: Session) -> dict[str, list[str]]:
    """Lista os IDs de todas as tabelas, para detectar recriacoes de registros."""
    ids = {
        nome: sorted(session.execute(select(modelo.id)).scalars().all())
        for nome, modelo in MODELOS.items()
    }
    ids["lote_embalagem"] = sorted(
        tuple(linha)
        for linha in session.execute(
            select(lote_embalagem.c.lote_id, lote_embalagem.c.embalagem_id)
        ).all()
    )
    ids["embarque_pedido"] = sorted(
        tuple(linha)
        for linha in session.execute(
            select(embarque_pedido.c.embarque_id, embarque_pedido.c.pedido_id)
        ).all()
    )
    return ids


def _orfaos(session: Session, modelo: type, coluna_fk: str, pai: type) -> int:
    """Conta registros cujo relacionamento N:1 nao resolve para nenhum pai."""
    return session.execute(
        select(func.count())
        .select_from(modelo)
        .outerjoin(pai, getattr(modelo, coluna_fk) == pai.id)
        .where(pai.id.is_(None))
    ).scalar_one()


def _organizacao_demo(session: Session) -> Organizacao:
    """Cria a organizacao do cenario (usada pelos testes que pre-criam dados)."""
    organizacao = Organizacao(**ORGANIZACAO)
    session.add(organizacao)
    session.flush()
    return organizacao


def test_seed_cria_cenario_completo(db):
    """O seed popula todas as entidades com o volume esperado."""
    session = db.session()
    seed_data(session)

    contagens = _contagens(session)
    assert contagens == {
        "Fazenda": 2,
        "Pomar": 3,
        "Funcionario": 4,
        "LoteColheita": 5,
        "InspecaoQualidade": 6,
        "Embalagem": 4,
        "Embarque": 2,
        "ClienteImportador": 4,
        "Pedido": 3,
        "DocumentoExportacao": 6,
        "Pagamento": 3,
        "lote_embalagem": 5,
        "embarque_pedido": 4,
    }


def test_seed_cria_organizacao_papeis_usuarios_e_vinculos(db):
    """O seed cria a organizacao, o catalogo de papeis, os usuarios e os vinculos."""
    session = db.session()
    seed_data(session)

    organizacao = session.execute(select(Organizacao)).scalar_one()
    assert organizacao.slug == ORGANIZACAO["slug"]
    assert organizacao.ativo is True

    vinculos = (
        session.execute(
            select(UsuarioOrganizacao).where(UsuarioOrganizacao.organizacao_id == organizacao.id)
        )
        .scalars()
        .all()
    )
    assert len(vinculos) == 5
    assert {vinculo.papel.codigo for vinculo in vinculos} == {
        "ADMIN_ORGANIZACAO",
        "FUNCIONARIO",
    }

    vinculos_fazenda = (
        session.execute(
            select(UsuarioFazenda).where(UsuarioFazenda.organizacao_id == organizacao.id)
        )
        .scalars()
        .all()
    )
    assert len(vinculos_fazenda) == 7
    assert {vinculo.papel.codigo for vinculo in vinculos_fazenda} == {
        "INSPETOR",
        "GERENTE_FAZENDA",
        "OPERADOR",
    }

    # Todo dado de negocio pertence a organizacao do cenario.
    for modelo in (Fazenda, Pomar, Funcionario, ClienteImportador, Pedido):
        assert (
            session.execute(
                select(func.count())
                .select_from(modelo)
                .where(modelo.organizacao_id != organizacao.id)
            ).scalar_one()
            == 0
        )

    # Nenhum usuario nasce com senha padrao: todos exigem troca de senha.
    usuarios = session.execute(select(Usuario)).scalars().all()
    assert len(usuarios) == 5
    assert all(usuario.deve_trocar_senha for usuario in usuarios)


def test_seed_e_idempotente(db):
    """Executar o seed varias vezes nao duplica nem altera registros."""
    session = db.session()
    primeiro_relatorio = seed_data(session)

    contagens_antes = _contagens(session)
    ids_antes = _identificadores(session)
    session.rollback()

    relatorio = seed_data(session)

    assert primeiro_relatorio.total_created > 0
    assert primeiro_relatorio.total_existing == 0
    assert relatorio.total_created == 0
    assert relatorio.total_existing == primeiro_relatorio.total_created
    assert relatorio.total_existing == sum(relatorio.existing.get(nome, 0) for nome in ENTIDADES)
    assert relatorio.total_registros == primeiro_relatorio.total_created
    assert _contagens(session) == contagens_antes
    assert _identificadores(session) == ids_antes


def test_seed_gera_senha_aleatoria_para_usuarios_novos(db):
    """A senha gerada e aleatoria e nunca reaproveitada em outra execucao."""
    session = db.session()
    primeiro = seed_data(session)
    senhas = dict(primeiro.credenciais)
    assert len(senhas) == 5
    assert all(len(senha) >= 16 for senha in senhas.values())
    assert len(set(senhas.values())) == len(senhas)

    session.rollback()
    segundo = seed_data(session)
    assert segundo.credenciais == []


def test_seed_rejeita_registro_preexistente_divergente(db):
    """Registros preexistentes divergentes nao sao reutilizados nem alterados."""
    session = db.session()
    organizacao = _organizacao_demo(session)
    dados = FAZENDAS[0]
    fazenda = Fazenda(
        organizacao_id=organizacao.id,
        nome=dados["nome"],
        localizacao="Local divergente",
        produtor_responsavel=dados["produtor_responsavel"],
    )
    session.add(fazenda)
    session.commit()

    with pytest.raises(SeedConflictError, match="localizacao"):
        seed_data(session)

    session.refresh(fazenda)
    assert fazenda.localizacao == "Local divergente"
    contagens = _contagens(session)
    assert contagens["Fazenda"] == 1
    assert all(total == 0 for nome, total in contagens.items() if nome != "Fazenda")


def test_seed_integridade_referencial(db):
    """Todas as chaves estrangeiras e tabelas associativas resolvem."""
    session = db.session()
    seed_data(session)

    assert _orfaos(session, Pomar, "fazenda_id", Fazenda) == 0
    assert _orfaos(session, LoteColheita, "pomar_id", Pomar) == 0
    assert _orfaos(session, InspecaoQualidade, "lote_id", LoteColheita) == 0
    assert _orfaos(session, InspecaoQualidade, "inspetor_id", Funcionario) == 0
    assert _orfaos(session, Embarque, "responsavel_id", Funcionario) == 0
    assert _orfaos(session, Embalagem, "embarque_id", Embarque) == 0
    assert _orfaos(session, Pedido, "cliente_id", ClienteImportador) == 0
    assert _orfaos(session, DocumentoExportacao, "embarque_id", Embarque) == 0
    assert _orfaos(session, Pagamento, "pedido_id", Pedido) == 0

    orfaos_lote_embalagem = session.execute(
        select(func.count())
        .select_from(lote_embalagem)
        .outerjoin(LoteColheita, lote_embalagem.c.lote_id == LoteColheita.id)
        .outerjoin(Embalagem, lote_embalagem.c.embalagem_id == Embalagem.id)
        .where(or_(LoteColheita.id.is_(None), Embalagem.id.is_(None)))
    ).scalar_one()
    assert orfaos_lote_embalagem == 0

    orfaos_embarque_pedido = session.execute(
        select(func.count())
        .select_from(embarque_pedido)
        .outerjoin(Embarque, embarque_pedido.c.embarque_id == Embarque.id)
        .outerjoin(Pedido, embarque_pedido.c.pedido_id == Pedido.id)
        .where(or_(Embarque.id.is_(None), Pedido.id.is_(None)))
    ).scalar_one()
    assert orfaos_embarque_pedido == 0


def test_seed_gera_identificadores_uuid(db):
    """Todos os IDs sao UUIDs gerados pelo default dos models."""
    session = db.session()
    seed_data(session)

    for modelo in MODELOS.values():
        for identificador in session.execute(select(modelo.id)).scalars().all():
            assert len(identificador) == 36
            assert uuid.UUID(identificador)


def test_seed_caixa_nao_tem_quantidade_de_unidades(db):
    """Caixas seguem a regra do model e nao declaram unidades de palete."""
    session = db.session()
    seed_data(session)

    caixa = session.execute(
        select(Embalagem).where(Embalagem.tipo == TipoEmbalagem.CAIXA)
    ).scalar_one()
    assert caixa.quantidade_unidades is None


def test_seed_quantidades_e_pesos_coerentes(db):
    """Pesos das embalagens e quantidades atendidas batem com pedidos e lotes."""
    session = db.session()
    seed_data(session)

    for embalagem in session.execute(select(Embalagem)).scalars().all():
        soma = session.execute(
            select(func.coalesce(func.sum(lote_embalagem.c.quantidade_kg), 0)).where(
                lote_embalagem.c.embalagem_id == embalagem.id
            )
        ).scalar_one()
        assert round(float(soma), 2) == round(float(embalagem.peso_total_kg), 2)

    for embarque in session.execute(select(Embarque)).scalars().all():
        peso = session.execute(
            select(func.coalesce(func.sum(Embalagem.peso_total_kg), 0)).where(
                Embalagem.embarque_id == embarque.id
            )
        ).scalar_one()
        atendido = session.execute(
            select(func.coalesce(func.sum(embarque_pedido.c.quantidade_atendida_kg), 0)).where(
                embarque_pedido.c.embarque_id == embarque.id
            )
        ).scalar_one()
        assert round(float(peso), 2) == round(float(atendido), 2)

    for pedido in session.execute(select(Pedido)).scalars().all():
        atendido = session.execute(
            select(func.coalesce(func.sum(embarque_pedido.c.quantidade_atendida_kg), 0)).where(
                embarque_pedido.c.pedido_id == pedido.id
            )
        ).scalar_one()
        assert round(float(atendido), 2) == round(float(pedido.quantidade_solicitada_kg), 2)

    for lote in session.execute(select(LoteColheita)).scalars().all():
        embalado = session.execute(
            select(func.coalesce(func.sum(lote_embalagem.c.quantidade_kg), 0)).where(
                lote_embalagem.c.lote_id == lote.id
            )
        ).scalar_one()
        assert round(float(embalado), 2) <= round(float(lote.quantidade_kg), 2)


def test_seed_apenas_embala_lotes_aprovados(db):
    """Somente lotes com inspecao aprovada sao exportados."""
    session = db.session()
    seed_data(session)

    lotes_embalados = session.execute(select(lote_embalagem.c.lote_id).distinct()).scalars().all()

    for lote_id in lotes_embalados:
        inspecoes = (
            session.execute(
                select(InspecaoQualidade)
                .where(InspecaoQualidade.lote_id == lote_id)
                .order_by(InspecaoQualidade.data_inspecao.desc())
            )
            .scalars()
            .all()
        )
        assert inspecoes[0].resultado is ResultadoInspecao.APROVADO

    # O lote Breda foi reprovado e, portanto, nao foi embalado.
    lote_reprovado = (
        session.execute(select(LoteColheita).where(LoteColheita.variedade == "Breda"))
        .scalars()
        .one()
    )
    assert lote_reprovado.id not in lotes_embalados


def test_seed_valores_financeiros_coerentes(db):
    """O valor do pagamento corresponde ao pedido (quantidade x preco)."""
    session = db.session()
    seed_data(session)

    pagamentos = session.execute(select(Pagamento)).scalars().all()
    assert len(pagamentos) == 3
    assert {pagamento.status for pagamento in pagamentos} == {
        StatusPagamento.PAGO,
        StatusPagamento.PENDENTE,
    }

    for pagamento in pagamentos:
        pedido = (
            session.execute(select(Pedido).where(Pedido.id == pagamento.pedido_id)).scalars().one()
        )
        esperado = round(
            float(pedido.quantidade_solicitada_kg) * float(pedido.preco_acordado_por_kg), 2
        )
        assert round(float(pagamento.valor), 2) == esperado
        if pagamento.status is StatusPagamento.PAGO:
            assert pagamento.data_pagamento is not None
        else:
            assert pagamento.data_pagamento is None


def test_seed_faz_rollback_em_caso_de_erro(db, monkeypatch):
    """Um erro no meio do seed reverte toda a transacao."""

    def _falhar(*args, **kwargs):
        raise RuntimeError("falha simulada durante o seed")

    monkeypatch.setattr("app.seed._seed_pagamentos", _falhar)

    with pytest.raises(RuntimeError):
        seed_data(db.session())

    contagens = _contagens(db.session())
    assert all(total == 0 for total in contagens.values()), contagens


def test_seed_completa_banco_parcialmente_populado(db):
    """Um subconjunto exato do cenario e completado sem duplicar registros."""
    session = db.session()
    organizacao = _organizacao_demo(session)
    dados_fazenda = FAZENDAS[0]
    fazenda = Fazenda(organizacao_id=organizacao.id, **dados_fazenda)
    session.add(fazenda)
    session.flush()

    dados_pomar = POMARES[0]
    pomar = Pomar(
        organizacao_id=organizacao.id,
        fazenda_id=fazenda.id,
        variedade=dados_pomar["variedade"],
        area_hectares=dados_pomar["area_hectares"],
    )
    session.add(pomar)
    session.flush()
    fazenda_id = fazenda.id
    pomar_id = pomar.id
    session.commit()

    relatorio = seed_data(session)

    assert relatorio.existing["Fazenda"] == 1
    assert relatorio.existing["Pomar"] == 1
    assert relatorio.created["Fazenda"] == 1
    assert relatorio.created["Pomar"] == 2
    assert session.get(Fazenda, fazenda_id) is not None
    assert session.get(Pomar, pomar_id) is not None
    assert _contagens(session)["Fazenda"] == 2
    assert _contagens(session)["Pomar"] == 3


def test_seed_rejeita_chave_natural_ambigua(db):
    """Mais de um registro para a mesma chave interrompe o seed.

    A ambiguidade e criada em `lote_colheita`: o banco permite varios lotes com
    o mesmo (pomar, data), mas o seed nao pode escolher um deles por conta
    propria.
    """
    session = db.session()
    organizacao = _organizacao_demo(session)
    fazenda = Fazenda(organizacao_id=organizacao.id, **FAZENDAS[0])
    session.add(fazenda)
    session.flush()
    pomar = Pomar(
        organizacao_id=organizacao.id,
        fazenda_id=fazenda.id,
        variedade=POMARES[0]["variedade"],
        area_hectares=POMARES[0]["area_hectares"],
    )
    session.add(pomar)
    session.flush()
    dados_lote = LOTES["L1"]
    for _ in range(2):
        session.add(
            LoteColheita(
                organizacao_id=organizacao.id,
                pomar_id=pomar.id,
                data_colheita=dados_lote["data_colheita"],
                quantidade_kg=dados_lote["quantidade_kg"],
                variedade=dados_lote["variedade"],
            )
        )
    session.commit()

    with pytest.raises(SeedAmbiguityError, match="Ambiguidade"):
        seed_data(session)

    contagens = _contagens(session)
    assert contagens["Fazenda"] == 1
    assert contagens["Pomar"] == 1
    assert contagens["LoteColheita"] == 2
    assert all(
        total == 0
        for nome, total in contagens.items()
        if nome not in {"Fazenda", "Pomar", "LoteColheita"}
    )


def test_banco_recusa_pomar_duplicado_na_fazenda(db):
    """A unicidade (fazenda, variedade) e garantida pelo banco."""
    session = db.session()
    organizacao = _organizacao_demo(session)
    fazenda = Fazenda(organizacao_id=organizacao.id, **FAZENDAS[0])
    session.add(fazenda)
    session.flush()
    session.add(
        Pomar(
            organizacao_id=organizacao.id,
            fazenda_id=fazenda.id,
            variedade=POMARES[0]["variedade"],
            area_hectares=POMARES[0]["area_hectares"],
        )
    )
    session.commit()

    session.add(
        Pomar(
            organizacao_id=organizacao.id,
            fazenda_id=fazenda.id,
            variedade=POMARES[0]["variedade"],
            area_hectares=POMARES[1]["area_hectares"],
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_seed_rejeita_associacao_com_quantidade_incorreta(db):
    """Uma associacao preexistente com outra quantidade nao e reutilizada."""
    session = db.session()
    seed_data(session)

    lote_id, embalagem_id, _ = session.execute(
        select(
            lote_embalagem.c.lote_id,
            lote_embalagem.c.embalagem_id,
            lote_embalagem.c.quantidade_kg,
        ).limit(1)
    ).one()
    session.execute(
        update(lote_embalagem)
        .where(
            lote_embalagem.c.lote_id == lote_id,
            lote_embalagem.c.embalagem_id == embalagem_id,
        )
        .values(quantidade_kg=1)
    )
    session.commit()

    with pytest.raises(SeedConflictError, match="quantidade_kg"):
        seed_data(session)

    quantidade = session.execute(
        select(lote_embalagem.c.quantidade_kg).where(
            lote_embalagem.c.lote_id == lote_id,
            lote_embalagem.c.embalagem_id == embalagem_id,
        )
    ).scalar_one()
    assert float(quantidade) == 1.0


def test_seed_rejeita_associacao_embarque_pedido_com_quantidade_incorreta(db):
    """A quantidade atendida preexistente tambem precisa coincidir com o cenario."""
    session = db.session()
    seed_data(session)

    embarque_id, pedido_id, _ = session.execute(
        select(
            embarque_pedido.c.embarque_id,
            embarque_pedido.c.pedido_id,
            embarque_pedido.c.quantidade_atendida_kg,
        ).limit(1)
    ).one()
    session.execute(
        update(embarque_pedido)
        .where(
            embarque_pedido.c.embarque_id == embarque_id,
            embarque_pedido.c.pedido_id == pedido_id,
        )
        .values(quantidade_atendida_kg=1)
    )
    session.commit()

    with pytest.raises(SeedConflictError, match="quantidade_atendida_kg"):
        seed_data(session)

    quantidade = session.execute(
        select(embarque_pedido.c.quantidade_atendida_kg).where(
            embarque_pedido.c.embarque_id == embarque_id,
            embarque_pedido.c.pedido_id == pedido_id,
        )
    ).scalar_one()
    assert float(quantidade) == 1.0


def test_seed_rejeita_resultado_de_inspecao_divergente(db):
    """O resultado real da inspecao precisa coincidir com o cenario."""
    session = db.session()
    seed_data(session)
    inspecao = session.execute(
        select(InspecaoQualidade).where(InspecaoQualidade.data_inspecao == date(2026, 9, 2))
    ).scalar_one()
    inspecao.resultado = ResultadoInspecao.REPROVADO
    session.commit()

    with pytest.raises(SeedConflictError, match="resultado"):
        seed_data(session)

    resultado = session.execute(
        select(InspecaoQualidade.resultado).where(InspecaoQualidade.id == inspecao.id)
    ).scalar_one()
    assert resultado == ResultadoInspecao.REPROVADO


def test_seed_rejeita_valor_de_pagamento_divergente(db):
    """O valor persistido do pagamento precisa coincidir com o cenario."""
    session = db.session()
    seed_data(session)

    pagamento = session.execute(select(Pagamento).limit(1)).scalar_one()
    session.execute(update(Pagamento).where(Pagamento.id == pagamento.id).values(valor=1))
    session.commit()

    with pytest.raises(SeedConflictError, match="valor"):
        seed_data(session)

    valor = session.execute(
        select(Pagamento.valor).where(Pagamento.id == pagamento.id)
    ).scalar_one()
    assert float(valor) == 1.0


def test_seed_nao_confirma_alteracoes_pendentes_da_sessao(db):
    """Uma sessao suja e rejeitada sem confirmar o trabalho de outra origem."""
    session = db.session()
    organizacao = _organizacao_demo(session)
    cliente = ClienteImportador(
        organizacao_id=organizacao.id, nome="Cliente Pendente", pais="Brasil"
    )
    session.add(cliente)

    with pytest.raises(SeedSessionError, match="pendentes"):
        seed_data(session)

    assert cliente in session.new
    session.rollback()
    assert session.execute(select(ClienteImportador)).scalars().first() is None


def test_cli_banco_externo_nao_interativo_exige_autorizacao_explicita(monkeypatch, capsys):
    """``--yes`` sozinho nao autoriza banco externo em execucao nao interativa."""
    flask_app = create_app("testing")
    flask_app.config["SQLALCHEMY_DATABASE_URI"] = (
        "postgresql://usuario:senha@localhost:5432/banco_externo"
    )
    monkeypatch.setattr(seed_module, "create_app", lambda *args, **kwargs: flask_app)
    monkeypatch.setattr(sys, "stdin", io.StringIO())

    chamadas: list[object] = []

    def _seed_falso(session):
        chamadas.append(session)
        return SeedReport()

    monkeypatch.setattr(seed_module, "seed_data", _seed_falso)

    codigo = seed_module.main(["--yes"])
    saida = capsys.readouterr().out

    assert codigo == 2
    assert chamadas == []
    assert "--allow-external" in saida

    codigo = seed_module.main(["--allow-external", "--yes"])

    assert codigo == 0
    assert len(chamadas) == 1
