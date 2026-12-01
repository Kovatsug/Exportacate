"""Factories de teste: criam entidades validas do dominio com poucos campos.

Uso tipico:

```python
def test_exemplo(client, db):
    lote = criar_lote(db.session)
    resposta = client.get(f"/api/lotes/{lote.id}")
    assert resposta.status_code == 200
```

Todas as factories aceitam `**overrides` para ajustar campos especificos.
Nomes/identificadores sao unicos por execucao para nao violar restricoes unique.

**Multi-tenancy**: toda entidade de negocio pertence a uma organizacao. As
factories usam a organizacao padrao do teste (criada sob demanda) e aceitam
`organizacao=<Organizacao>` para criar dados de outro tenant.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.senhas import gerar_hash_senha
from app.models import (
    ClienteImportador,
    Embalagem,
    Embarque,
    Fazenda,
    Funcionario,
    InspecaoQualidade,
    LoteColheita,
    Organizacao,
    Pagamento,
    Papel,
    Pedido,
    Pomar,
    ResultadoInspecao,
    StatusEmbarque,
    StatusPagamento,
    TipoEmbalagem,
    Usuario,
    UsuarioFazenda,
    UsuarioOrganizacao,
    UsuarioPlataforma,
)
from app.models.enums import CargoFuncionario

#: Senha usada pelos usuarios de teste (cumpre a politica minima).
SENHA_TESTE = "SenhaTeste123"

#: Slugs das organizacoes criadas pelas factories.
_SLUGS_CRIADOS: set[str] = set()


def _suffix() -> str:
    return uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# Organizacao e identidade
# ---------------------------------------------------------------------------
def criar_organizacao(session: Session, **overrides: Any) -> Organizacao:
    """Cria uma Organizacao."""
    dados: dict[str, Any] = {
        "nome": f"Organizacao {_suffix()}",
        "slug": f"org-{_suffix()}",
        "documento": f"CNPJ {_suffix()}",
        "ativo": True,
    }
    dados.update(overrides)
    organizacao = Organizacao(**dados)
    session.add(organizacao)
    session.commit()
    _SLUGS_CRIADOS.add(organizacao.slug)
    return organizacao


def organizacao_padrao(session: Session) -> Organizacao:
    """Organizacao usada pelas factories (criada sob demanda).

    A organizacao padrao e sempre a primeira do banco de teste; assim, as
    factories chamadas sem `organizacao=` criam dados no mesmo tenant das
    entidades criadas antes.
    """
    organizacao = (
        session.execute(select(Organizacao).order_by(Organizacao.created_at, Organizacao.id))
        .scalars()
        .first()
    )
    if organizacao is None:
        organizacao = criar_organizacao(session)
    return organizacao


def criar_papel(session: Session, codigo: str, **overrides: Any) -> Papel:
    """Cria (ou reaproveita) um papel do catalogo."""
    from app.auth.permissions import definicao_papel

    definicao = definicao_papel(codigo)
    papel = session.execute(select(Papel).where(Papel.codigo == codigo)).scalars().first()
    if papel is not None:
        return papel
    dados: dict[str, Any] = {
        "codigo": codigo,
        "nome": definicao.nome if definicao else codigo,
        "nivel": definicao.nivel if definicao else 2,
        "escopo": definicao.escopo if definicao else "ORGANIZACAO",
        "descricao": definicao.descricao if definicao else None,
        "ativo": True,
    }
    dados.update(overrides)
    papel = Papel(**dados)
    session.add(papel)
    session.commit()
    return papel


def criar_usuario(
    session: Session,
    *,
    nome: str | None = None,
    email: str | None = None,
    senha: str = SENHA_TESTE,
    ativo: bool = True,
    deve_trocar_senha: bool = False,
    **overrides: Any,
) -> Usuario:
    """Cria um Usuario (conta de login)."""
    dados: dict[str, Any] = {
        "nome": nome or f"Usuario {_suffix()}",
        "email": email or f"usuario_{_suffix()}@exportacate.com.br",
        "senha_hash": gerar_hash_senha(senha),
        "ativo": ativo,
        "deve_trocar_senha": deve_trocar_senha,
    }
    dados.update(overrides)
    usuario = Usuario(**dados)
    session.add(usuario)
    session.commit()
    return usuario


def vincular_organizacao(
    session: Session,
    usuario: Usuario,
    organizacao: Organizacao | None = None,
    papel: str = "ADMIN_ORGANIZACAO",
) -> UsuarioOrganizacao:
    """Vincula um usuario a uma organizacao com um papel."""
    if organizacao is None:
        organizacao = organizacao_padrao(session)
    papel_registro = criar_papel(session, papel)
    vinculo = UsuarioOrganizacao(
        usuario_id=usuario.id,
        organizacao_id=organizacao.id,
        papel_id=papel_registro.id,
        ativo=True,
    )
    session.add(vinculo)
    session.commit()
    return vinculo


def vincular_fazenda(
    session: Session,
    usuario: Usuario,
    fazenda: Fazenda,
    papel: str = "OPERADOR",
) -> UsuarioFazenda:
    """Vincula um usuario a uma fazenda com um papel."""
    papel_registro = criar_papel(session, papel)
    vinculo = UsuarioFazenda(
        usuario_id=usuario.id,
        organizacao_id=fazenda.organizacao_id,
        fazenda_id=fazenda.id,
        papel_id=papel_registro.id,
        ativo=True,
    )
    session.add(vinculo)
    session.commit()
    return vinculo


def criar_admin_plataforma(
    session: Session,
    *,
    organizacao: Organizacao | None = None,
    **overrides: Any,
) -> tuple[Usuario, UsuarioPlataforma]:
    """Cria o administrador da plataforma (vinculo separado)."""
    if organizacao is None:
        organizacao = organizacao_padrao(session)
    usuario = criar_usuario(session, **overrides)
    papel = criar_papel(session, "ADMIN_PLATAFORMA")
    vinculo = UsuarioPlataforma(
        usuario_id=usuario.id,
        papel_id=papel.id,
        ativo=True,
    )
    session.add(vinculo)
    session.commit()
    return usuario, vinculo


# ---------------------------------------------------------------------------
# Entidades de negocio
# ---------------------------------------------------------------------------
def criar_fazenda(
    session: Session,
    organizacao: Organizacao | None = None,
    **overrides: Any,
) -> Fazenda:
    """Cria uma Fazenda."""
    if organizacao is None:
        organizacao = organizacao_padrao(session)
    dados: dict[str, Any] = {
        "organizacao_id": organizacao.id,
        "nome": f"Fazenda {_suffix()}",
        "localizacao": "Mogi Mirim, SP, Brasil",
        "produtor_responsavel": "Produtor Teste",
    }
    dados.update(overrides)
    fazenda = Fazenda(**dados)
    session.add(fazenda)
    session.commit()
    return fazenda


def criar_pomar(
    session: Session,
    fazenda: Fazenda | None = None,
    **overrides: Any,
) -> Pomar:
    """Cria um Pomar (cria a Fazenda se nao for informada)."""
    if fazenda is None:
        fazenda = criar_fazenda(session)
    dados: dict[str, Any] = {
        "organizacao_id": fazenda.organizacao_id,
        "fazenda_id": fazenda.id,
        "variedade": f"Variedade {_suffix()}",
        "area_hectares": Decimal("10.00"),
    }
    dados.update(overrides)
    pomar = Pomar(**dados)
    session.add(pomar)
    session.commit()
    return pomar


def criar_funcionario(
    session: Session,
    cargo: CargoFuncionario = CargoFuncionario.INSPECTOR,
    organizacao: Organizacao | None = None,
    **overrides: Any,
) -> Funcionario:
    """Cria um Funcionario."""
    if organizacao is None:
        organizacao = organizacao_padrao(session)
    dados: dict[str, Any] = {
        "organizacao_id": organizacao.id,
        "nome": f"Funcionario {_suffix()}",
        "cargo": cargo,
        "email": f"funcionario_{_suffix()}@exportacate.com.br",
        "telefone": "+55 19 99999-0000",
    }
    dados.update(overrides)
    funcionario = Funcionario(**dados)
    session.add(funcionario)
    session.commit()
    return funcionario


def criar_lote(session: Session, pomar: Pomar | None = None, **overrides: Any) -> LoteColheita:
    """Cria um Lote de colheita."""
    if pomar is None:
        pomar = criar_pomar(session)
    dados: dict[str, Any] = {
        "organizacao_id": pomar.organizacao_id,
        "pomar_id": pomar.id,
        "data_colheita": date(2026, 8, 18),
        "quantidade_kg": Decimal("1000.00"),
        "variedade": pomar.variedade,
    }
    dados.update(overrides)
    lote = LoteColheita(**dados)
    session.add(lote)
    session.commit()
    return lote


def criar_inspecao(
    session: Session,
    lote: LoteColheita | None = None,
    resultado: ResultadoInspecao = ResultadoInspecao.APROVADO,
    inspetor: Funcionario | None = None,
    **overrides: Any,
) -> InspecaoQualidade:
    """Cria uma Inspecao de qualidade."""
    if lote is None:
        lote = criar_lote(session)
    if inspetor is None:
        inspetor = criar_funcionario(session, CargoFuncionario.INSPECTOR)
    dados: dict[str, Any] = {
        "organizacao_id": lote.organizacao_id,
        "lote_id": lote.id,
        "inspetor_id": inspetor.id,
        "classificacao": "Grau 1 - Premium",
        "percentual_defeitos": Decimal("2.00"),
        "resultado": resultado,
        "data_inspecao": date(2026, 8, 19),
        "observacoes": "Inspecao de teste.",
    }
    dados.update(overrides)
    inspecao = InspecaoQualidade(**dados)
    session.add(inspecao)
    session.commit()
    return inspecao


def criar_cliente(
    session: Session,
    organizacao: Organizacao | None = None,
    **overrides: Any,
) -> ClienteImportador:
    """Cria um ClienteImportador."""
    if organizacao is None:
        organizacao = organizacao_padrao(session)
    dados: dict[str, Any] = {
        "organizacao_id": organizacao.id,
        "nome": f"Cliente {_suffix()}",
        "pais": "Estados Unidos",
        "contato_nome": "Contato Teste",
        "contato_email": f"contato_{_suffix()}@exemplo.com",
        "contato_telefone": "+1 555 0100",
        "endereco": "123 Export Street",
    }
    dados.update(overrides)
    cliente = ClienteImportador(**dados)
    session.add(cliente)
    session.commit()
    return cliente


def criar_pedido(
    session: Session,
    cliente: ClienteImportador | None = None,
    **overrides: Any,
) -> Pedido:
    """Cria um Pedido."""
    if cliente is None:
        cliente = criar_cliente(session)
    dados: dict[str, Any] = {
        "organizacao_id": cliente.organizacao_id,
        "cliente_id": cliente.id,
        "quantidade_solicitada_kg": Decimal("1000.00"),
        "preco_acordado_por_kg": Decimal("3.5000"),
        "prazo_entrega": date.today() + timedelta(days=30),
    }
    dados.update(overrides)
    pedido = Pedido(**dados)
    session.add(pedido)
    session.commit()
    return pedido


def criar_embarque(
    session: Session,
    responsavel: Funcionario | None = None,
    **overrides: Any,
) -> Embarque:
    """Cria um Embarque."""
    if responsavel is None:
        responsavel = criar_funcionario(session, CargoFuncionario.RESPONSAVEL_EMBARQUE)
    dados: dict[str, Any] = {
        "organizacao_id": responsavel.organizacao_id,
        "data_saida": date.today(),
        "data_prevista_chegada": date.today() + timedelta(days=15),
        "transportadora": "Transportadora Teste",
        "navio_rota": "Rota Teste",
        "status": StatusEmbarque.PREPARACAO,
        "responsavel_id": responsavel.id,
        "observacoes": "Embarque de teste.",
    }
    dados.update(overrides)
    embarque = Embarque(**dados)
    session.add(embarque)
    session.commit()
    return embarque


def criar_embalagem(
    session: Session,
    embarque: Embarque | None = None,
    **overrides: Any,
) -> Embalagem:
    """Cria uma Embalagem (sem lotes associados)."""
    if embarque is None:
        embarque = criar_embarque(session)
    dados: dict[str, Any] = {
        "organizacao_id": embarque.organizacao_id,
        "embarque_id": embarque.id,
        "tipo": TipoEmbalagem.CAIXA,
        "peso_total_kg": Decimal("0.00"),
        "quantidade_unidades": None,
    }
    dados.update(overrides)
    embalagem = Embalagem(**dados)
    session.add(embalagem)
    session.commit()
    return embalagem


def criar_pagamento(
    session: Session,
    pedido: Pedido | None = None,
    status: StatusPagamento = StatusPagamento.PENDENTE,
    **overrides: Any,
) -> Pagamento:
    """Cria um Pagamento."""
    if pedido is None:
        pedido = criar_pedido(session)
    valor = Decimal(str(pedido.quantidade_solicitada_kg)) * Decimal(
        str(pedido.preco_acordado_por_kg)
    )
    dados: dict[str, Any] = {
        "organizacao_id": pedido.organizacao_id,
        "pedido_id": pedido.id,
        "valor": valor.quantize(Decimal("0.01")),
        "data_vencimento": date.today() + timedelta(days=30),
        "status": status,
        "forma_pagamento": "Transferencia",
        "observacoes": None,
        "data_pagamento": None,
    }
    dados.update(overrides)
    pagamento = Pagamento(**dados)
    session.add(pagamento)
    session.commit()
    return pagamento
