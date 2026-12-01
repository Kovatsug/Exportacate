"""Seed de demonstração do Exportacate.

Popula o banco com um cenário fictício e coerente de exportação de abacates,
cobrindo o ciclo completo: colheita -> inspeção -> embalagem -> embarque ->
documentação -> pedido -> pagamento.

Executar a partir da pasta ``backend/``::

    poetry run python -m app.seed

Características do script:

* usa apenas os models e relacionamentos existentes (SQLAlchemy ORM);
* cria dados relacionados respeitando todas as chaves estrangeiras;
* é multi-tenant: cria a organização (tenant), o catálogo de papéis, os
  usuários de acesso e seus vínculos (organização e fazendas);
* **não usa senhas padrão**: a senha de cada usuário novo é gerada
  aleatoriamente e exibida uma única vez, ao final da execução;
* é idempotente: cada registro é procurado por uma chave natural (scopada
  pela organização) antes de ser criado, portanto executá-lo várias vezes não
  duplica registros;
* detecta conflitos e ambiguidades: registros preexistentes divergentes ou
  duplicados para a mesma chave interrompem a execução;
* serializa execuções concorrentes por meio de um advisory lock transacional no
  PostgreSQL;
* organiza todas as inserções em uma única transação, com ``rollback``
  automático em caso de erro;
* exige ``--allow-external`` para bancos externos e também ``--yes`` quando a
  execução não for interativa;
* não apaga, trunca ou recria tabelas e não altera migrations;
* não é executado automaticamente durante a inicialização do servidor.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, cast

from sqlalchemy import or_, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from . import create_app, db
from .auth.permissions import PAPEIS, definicao_papel
from .auth.senhas import gerar_hash_senha
from .models import (
    CargoFuncionario,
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
    Papel,
    Pedido,
    Pomar,
    ResultadoInspecao,
    StatusEmbarque,
    StatusPagamento,
    TipoDocumentoExportacao,
    TipoEmbalagem,
    Usuario,
    UsuarioFazenda,
    UsuarioOrganizacao,
    embarque_pedido,
    lote_embalagem,
)


class SeedError(RuntimeError):
    """Erro base das validacoes de seguranca do seed."""


class SeedConflictError(SeedError):
    """Dados preexistentes divergem do cenario e nao podem ser reutilizados."""


class SeedAmbiguityError(SeedConflictError):
    """Mais de um registro foi encontrado para uma mesma chave natural."""


class SeedSessionError(SeedError):
    """A sessao recebida nao esta limpa para o seed assumir a transacao."""


# ---------------------------------------------------------------------------
# Cenário de demonstração (dados fictícios)
# ---------------------------------------------------------------------------

#: Organizacao (tenant) do cenario de demonstracao.
ORGANIZACAO: dict[str, Any] = {
    "nome": "Exportacate Comercio de Abacates",
    "slug": "exportacate-demo",
    "documento": "CNPJ 12.345.678/0001-90",
}

#: Usuarios de acesso da organizacao do cenario.
#:
#: A senha de cada usuario e **gerada aleatoriamente** na primeira execucao e
#: exibida ao final do seed: nao existe senha padrao no repositorio. Todos os
#: usuarios nascem com `deve_trocar_senha=True`.
USUARIOS: tuple[dict[str, Any], ...] = (
    {
        "nome": "Administrador da Demo",
        "email": "admin.demo@exportacate.com.br",
        "papel_organizacao": "ADMIN_ORGANIZACAO",
        "fazendas": (),
    },
    {
        "nome": "Ana Ribeiro",
        "email": "ana.ribeiro@exportacate.com.br",
        "papel_organizacao": "FUNCIONARIO",
        "fazendas": (
            ("Fazenda Vale Verde", "INSPETOR"),
            ("Fazenda Santa Clara", "INSPETOR"),
        ),
    },
    {
        "nome": "Bruno Martins",
        "email": "bruno.martins@exportacate.com.br",
        "papel_organizacao": "FUNCIONARIO",
        "fazendas": (
            ("Fazenda Vale Verde", "INSPETOR"),
            ("Fazenda Santa Clara", "INSPETOR"),
        ),
    },
    {
        "nome": "Carla Nunes",
        "email": "carla.nunes@exportacate.com.br",
        "papel_organizacao": "FUNCIONARIO",
        "fazendas": (
            ("Fazenda Vale Verde", "GERENTE_FAZENDA"),
            ("Fazenda Santa Clara", "GERENTE_FAZENDA"),
        ),
    },
    {
        "nome": "Diego Alves",
        "email": "diego.alves@exportacate.com.br",
        "papel_organizacao": "FUNCIONARIO",
        "fazendas": (("Fazenda Vale Verde", "OPERADOR"),),
    },
)

#: Datas fixas mantêm o cenário determinístico e independente da data atual.
FAZENDAS: tuple[dict[str, Any], ...] = (
    {
        "nome": "Fazenda Vale Verde",
        "localizacao": "Mogi Mirim, São Paulo, Brasil",
        "produtor_responsavel": "Carlos Mendes",
    },
    {
        "nome": "Fazenda Santa Clara",
        "localizacao": "Patrocinio, Minas Gerais, Brasil",
        "produtor_responsavel": "Ana Souza",
    },
)

POMARES: tuple[dict[str, Any], ...] = (
    {"fazenda": "Fazenda Vale Verde", "variedade": "Hass", "area_hectares": 18.5},
    {"fazenda": "Fazenda Vale Verde", "variedade": "Fortuna", "area_hectares": 12.0},
    {"fazenda": "Fazenda Santa Clara", "variedade": "Breda", "area_hectares": 22.75},
)

FUNCIONARIOS: tuple[dict[str, Any], ...] = (
    {
        "nome": "Ana Ribeiro",
        "cargo": CargoFuncionario.INSPECTOR,
        "email": "ana.ribeiro@exportacate.com.br",
        "telefone": "+55 19 99811-1201",
    },
    {
        "nome": "Bruno Martins",
        "cargo": CargoFuncionario.INSPECTOR,
        "email": "bruno.martins@exportacate.com.br",
        "telefone": "+55 19 99822-3304",
    },
    {
        "nome": "Carla Nunes",
        "cargo": CargoFuncionario.RESPONSAVEL_EMBARQUE,
        "email": "carla.nunes@exportacate.com.br",
        "telefone": "+55 11 99844-7710",
    },
    {
        "nome": "Diego Alves",
        "cargo": CargoFuncionario.OUTRO,
        "email": "diego.alves@exportacate.com.br",
        "telefone": "+55 11 99855-9022",
    },
)

#: Lotes de colheita indexados por uma chave simbólica usada nas referências.
LOTES: dict[str, dict[str, Any]] = {
    "L1": {
        "pomar": ("Fazenda Vale Verde", "Hass"),
        "data_colheita": date(2026, 8, 18),
        "quantidade_kg": 1200.0,
        "variedade": "Hass",
    },
    "L2": {
        "pomar": ("Fazenda Vale Verde", "Hass"),
        "data_colheita": date(2026, 8, 30),
        "quantidade_kg": 950.0,
        "variedade": "Hass",
    },
    "L3": {
        "pomar": ("Fazenda Vale Verde", "Fortuna"),
        "data_colheita": date(2026, 9, 5),
        "quantidade_kg": 1500.0,
        "variedade": "Fortuna",
    },
    "L4": {
        "pomar": ("Fazenda Santa Clara", "Breda"),
        "data_colheita": date(2026, 9, 12),
        "quantidade_kg": 800.0,
        "variedade": "Breda",
    },
    "L5": {
        "pomar": ("Fazenda Vale Verde", "Fortuna"),
        "data_colheita": date(2026, 9, 20),
        "quantidade_kg": 1100.0,
        "variedade": "Fortuna",
    },
}

#: Histórico de inspeções. O lote ``L2`` tem uma reprovação e uma reinspeção
#: aprovada; o lote ``L4`` foi reprovado e por isso não foi exportado.
INSPECOES: tuple[dict[str, Any], ...] = (
    {
        "lote": "L1",
        "classificacao": "Grau 1 - Premium 16-18",
        "percentual_defeitos": 2.50,
        "resultado": ResultadoInspecao.APROVADO,
        "observacoes": "Uniformidade excelente, sem frutos danificados.",
        "data_inspecao": date(2026, 8, 19),
        "inspetor": "ana.ribeiro@exportacate.com.br",
    },
    {
        "lote": "L2",
        "classificacao": "Grau 2 - Comercial",
        "percentual_defeitos": 9.40,
        "resultado": ResultadoInspecao.REPROVADO,
        "observacoes": "Maior incidencia de manchas na casca; lote enviado para repolimento.",
        "data_inspecao": date(2026, 8, 31),
        "inspetor": "ana.ribeiro@exportacate.com.br",
    },
    {
        "lote": "L2",
        "classificacao": "Grau 1 - Reposicao",
        "percentual_defeitos": 3.10,
        "resultado": ResultadoInspecao.APROVADO,
        "observacoes": "Reposicao aprovada e liberada para exportacao.",
        "data_inspecao": date(2026, 9, 2),
        "inspetor": "bruno.martins@exportacate.com.br",
    },
    {
        "lote": "L3",
        "classificacao": "Grau 1 - Premium 18-20",
        "percentual_defeitos": 1.80,
        "resultado": ResultadoInspecao.APROVADO,
        "observacoes": "Melhor calibre da safra, liberado integralmente.",
        "data_inspecao": date(2026, 9, 6),
        "inspetor": "bruno.martins@exportacate.com.br",
    },
    {
        "lote": "L4",
        "classificacao": "Grau 3 - Processamento",
        "percentual_defeitos": 12.70,
        "resultado": ResultadoInspecao.REPROVADO,
        "observacoes": "Nao aprovado para exportacao; redirecionado ao mercado interno.",
        "data_inspecao": date(2026, 9, 13),
        "inspetor": "ana.ribeiro@exportacate.com.br",
    },
    {
        "lote": "L5",
        "classificacao": "Grau 1 - Premium 16-20",
        "percentual_defeitos": 2.20,
        "resultado": ResultadoInspecao.APROVADO,
        "observacoes": "Aprovado sem ressalvas.",
        "data_inspecao": date(2026, 9, 21),
        "inspetor": "bruno.martins@exportacate.com.br",
    },
)

CLIENTES: tuple[dict[str, Any], ...] = (
    {
        "nome": "FreshHarvest Imports LLC",
        "pais": "Estados Unidos",
        "contato_nome": "Emily Carter",
        "contato_email": "emily.carter@freshharvest.com",
        "contato_telefone": "+1 305 555 0142",
        "endereco": "1200 Harbor Blvd, Miami, FL 33132, EUA",
    },
    {
        "nome": "Avocado Partners BV",
        "pais": "Paises Baixos",
        "contato_nome": "Sanne de Vries",
        "contato_email": "sanne.devries@avocadopartners.nl",
        "contato_telefone": "+31 20 555 0188",
        "endereco": "Havenweg 22, 1031 AM Amsterdam, Paises Baixos",
    },
    {
        "nome": "Mercado del Aguacate S.L.",
        "pais": "Espanha",
        "contato_nome": "Javier Moreno",
        "contato_email": "javier.moreno@mercadodelaguacate.es",
        "contato_telefone": "+34 91 555 0175",
        "endereco": "Calle Mayor 14, 28013 Madrid, Espanha",
    },
    {
        "nome": "Pacific Avocado Trading Co.",
        "pais": "China",
        "contato_nome": "Li Wei",
        "contato_email": "li.wei@pacificavocado.cn",
        "contato_telefone": "+86 21 5555 0193",
        "endereco": "88 Century Avenue, Pudong, Shanghai, China",
    },
)

#: Pedidos dos clientes importadores, indexados por chave simbólica.
PEDIDOS: dict[str, dict[str, Any]] = {
    "P1": {
        "cliente": "FreshHarvest Imports LLC",
        "quantidade_solicitada_kg": 1500.0,
        "preco_acordado_por_kg": 2.80,
        "prazo_entrega": date(2026, 12, 15),
    },
    "P2": {
        "cliente": "Avocado Partners BV",
        "quantidade_solicitada_kg": 1800.0,
        "preco_acordado_por_kg": 2.65,
        "prazo_entrega": date(2026, 11, 20),
    },
    "P3": {
        "cliente": "Mercado del Aguacate S.L.",
        "quantidade_solicitada_kg": 1300.0,
        "preco_acordado_por_kg": 2.90,
        "prazo_entrega": date(2026, 12, 15),
    },
}

#: Embarques (containers) indexados por chave simbólica.
EMBARQUES: dict[str, dict[str, Any]] = {
    "E1": {
        "transportadora": "Maersk Line",
        "navio_rota": "MV Atlantic Star - Santos/Rotterdam",
        "data_saida": date(2026, 10, 2),
        "data_prevista_chegada": date(2026, 10, 24),
        "status": StatusEmbarque.ENTREGUE,
        "responsavel": "carla.nunes@exportacate.com.br",
        "observacoes": "Container reefer 40HQ; descarregado em Rotterdam.",
    },
    "E2": {
        "transportadora": "Hapag-Lloyd",
        "navio_rota": "MV Pacific Crest - Santos/Nova York",
        "data_saida": date(2026, 11, 10),
        "data_prevista_chegada": date(2026, 12, 2),
        "status": StatusEmbarque.EM_TRANSITO,
        "responsavel": "carla.nunes@exportacate.com.br",
        "observacoes": "Container reefer 40HQ; atracao prevista em Nova York.",
    },
}

#: Embalagens (caixas/paletes) e a composicao de cada uma por lote.
EMBALAGENS: tuple[dict[str, Any], ...] = (
    {
        "embarque": "E1",
        "tipo": TipoEmbalagem.PALETE,
        "peso_total_kg": 2150.0,
        "quantidade_unidades": 86,
        "lotes": (("L1", 1200.0), ("L2", 950.0)),
    },
    {
        "embarque": "E1",
        "tipo": TipoEmbalagem.CAIXA,
        "peso_total_kg": 600.0,
        "quantidade_unidades": None,
        "lotes": (("L3", 600.0),),
    },
    {
        "embarque": "E2",
        "tipo": TipoEmbalagem.PALETE,
        "peso_total_kg": 900.0,
        "quantidade_unidades": 36,
        "lotes": (("L3", 900.0),),
    },
    {
        "embarque": "E2",
        "tipo": TipoEmbalagem.PALETE,
        "peso_total_kg": 950.0,
        "quantidade_unidades": 38,
        "lotes": (("L5", 950.0),),
    },
)

#: Relacao embarque x pedido e a quantidade atendida por cada embarque.
EMBARQUE_PEDIDOS: tuple[dict[str, Any], ...] = (
    {"embarque": "E1", "pedido": "P2", "quantidade_atendida_kg": 1800.0},
    {"embarque": "E1", "pedido": "P3", "quantidade_atendida_kg": 950.0},
    {"embarque": "E2", "pedido": "P1", "quantidade_atendida_kg": 1500.0},
    {"embarque": "E2", "pedido": "P3", "quantidade_atendida_kg": 350.0},
)

DOCUMENTOS: tuple[dict[str, Any], ...] = (
    {
        "embarque": "E1",
        "tipo": TipoDocumentoExportacao.CERTIFICADO_FITOSSANITARIO,
        "numero": "CF-2026-0001",
        "data_emissao": date(2026, 9, 28),
        "data_validade": date(2026, 12, 28),
        "arquivo_url": "s3://exportacate-documentos/2026/E1/cf-2026-0001.pdf",
    },
    {
        "embarque": "E1",
        "tipo": TipoDocumentoExportacao.INVOICE,
        "numero": "INV-2026-001",
        "data_emissao": date(2026, 9, 30),
        "data_validade": None,
        "arquivo_url": "s3://exportacate-documentos/2026/E1/inv-2026-001.pdf",
    },
    {
        "embarque": "E1",
        "tipo": TipoDocumentoExportacao.NOTA_FISCAL,
        "numero": "NF-2026-001",
        "data_emissao": date(2026, 9, 29),
        "data_validade": None,
        "arquivo_url": "s3://exportacate-documentos/2026/E1/nf-2026-001.pdf",
    },
    {
        "embarque": "E2",
        "tipo": TipoDocumentoExportacao.CERTIFICADO_FITOSSANITARIO,
        "numero": "CF-2026-0002",
        "data_emissao": date(2026, 11, 5),
        "data_validade": date(2027, 1, 5),
        "arquivo_url": "s3://exportacate-documentos/2026/E2/cf-2026-0002.pdf",
    },
    {
        "embarque": "E2",
        "tipo": TipoDocumentoExportacao.INVOICE,
        "numero": "INV-2026-002",
        "data_emissao": date(2026, 11, 8),
        "data_validade": None,
        "arquivo_url": "s3://exportacate-documentos/2026/E2/inv-2026-002.pdf",
    },
    {
        "embarque": "E2",
        "tipo": TipoDocumentoExportacao.NOTA_FISCAL,
        "numero": "NF-2026-002",
        "data_emissao": date(2026, 11, 6),
        "data_validade": None,
        "arquivo_url": "s3://exportacate-documentos/2026/E2/nf-2026-002.pdf",
    },
)

#: Pagamentos dos pedidos (1:1). O valor e calculado a partir do pedido.
PAGAMENTOS: dict[str, dict[str, Any]] = {
    "P1": {
        "pedido": "P1",
        "data_pagamento": None,
        "data_vencimento": date(2027, 1, 5),
        "status": StatusPagamento.PENDENTE,
        "forma_pagamento": "Carta de credito",
        "observacoes": "Carta de credito confirmada; liberacao prevista apos a atracacao.",
    },
    "P2": {
        "pedido": "P2",
        "data_pagamento": date(2026, 10, 28),
        "data_vencimento": date(2026, 11, 15),
        "status": StatusPagamento.PAGO,
        "forma_pagamento": "Transferencia bancaria",
        "observacoes": "Pagamento integral recebido apos a conferencia do desembaraco.",
    },
    "P3": {
        "pedido": "P3",
        "data_pagamento": None,
        "data_vencimento": date(2026, 12, 31),
        "status": StatusPagamento.PENDENTE,
        "forma_pagamento": "Transferencia bancaria",
        "observacoes": "Pedido atendido em duas etapas; valor total do pedido.",
    },
}

#: Ordem usada no resumo exibido ao final da execucao.
ENTIDADES: tuple[str, ...] = (
    "Organizacao",
    "Papel",
    "Usuario",
    "UsuarioOrganizacao",
    "UsuarioFazenda",
    "Fazenda",
    "Pomar",
    "Funcionario",
    "LoteColheita",
    "InspecaoQualidade",
    "Embalagem",
    "Embarque",
    "ClienteImportador",
    "Pedido",
    "DocumentoExportacao",
    "Pagamento",
    "LoteColheita <-> Embalagem",
    "Embarque <-> Pedido",
)


# ---------------------------------------------------------------------------
# Relatorio
# ---------------------------------------------------------------------------


@dataclass
class SeedReport:
    """Contabiliza registros criados e registros ja existentes no banco."""

    created: dict[str, int] = field(default_factory=dict)
    existing: dict[str, int] = field(default_factory=dict)
    credenciais: list[tuple[str, str]] = field(default_factory=list)

    def record_created(self, entity: str) -> None:
        """Registra um registro criado nesta execucao."""
        self.created[entity] = self.created.get(entity, 0) + 1

    def record_existing(self, entity: str) -> None:
        """Registra um registro reaproveitado (ja existente no banco)."""
        self.existing[entity] = self.existing.get(entity, 0) + 1

    def record_credencial(self, email: str, senha: str) -> None:
        """Registra a senha gerada para um usuario recem-criado."""
        self.credenciais.append((email, senha))

    @property
    def total_created(self) -> int:
        """Total de registros criados nesta execucao."""
        return sum(self.created.values())

    @property
    def total_existing(self) -> int:
        """Total de registros que ja existiam no banco."""
        return sum(self.existing.values())

    @property
    def total_registros(self) -> int:
        """Total de registros criados + reaproveitados."""
        return self.total_created + self.total_existing

    def format(self) -> str:
        """Monta o resumo textual do seed."""
        largura = max(len(nome) for nome in ENTIDADES)
        linhas = [
            f"{'Entidade'.ljust(largura)}  {'Criados':>8}  {'Existentes':>11}",
            "-" * (largura + 24),
        ]
        for nome in ENTIDADES:
            criados = self.created.get(nome, 0)
            existentes = self.existing.get(nome, 0)
            linhas.append(f"{nome.ljust(largura)}  {criados:>8}  {existentes:>11}")
        linhas.append("-" * (largura + 24))
        linhas.append(
            f"{'TOTAL'.ljust(largura)}  {self.total_created:>8}  {self.total_existing:>11}"
        )
        return "\n".join(linhas)

    def format_credenciais(self) -> str:
        """Monta o bloco com as senhas geradas nesta execucao."""
        if not self.credenciais:
            return ""
        linhas = ["", " Credenciais geradas (exibidas apenas nesta execucao):"]
        for email, senha in self.credenciais:
            linhas.append(f"   {email}  ->  {senha}")
        linhas.append(" Todos os usuarios nascem com troca de senha obrigatoria.")
        return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Validacao do cenario (executada antes de qualquer escrita)
# ---------------------------------------------------------------------------


def _validate_scenario() -> None:
    """Garante a coerencia interna do cenario antes de gravar no banco."""
    peso_por_lote: dict[str, float] = {}
    peso_por_embarque: dict[str, float] = {}
    for embalagem in EMBALAGENS:
        soma = round(sum(quantidade for _, quantidade in embalagem["lotes"]), 2)
        if abs(soma - embalagem["peso_total_kg"]) > 0.01:
            raise ValueError(
                f"Embalagem do embarque {embalagem['embarque']} com peso inconsistente: "
                f"{soma} kg != {embalagem['peso_total_kg']} kg"
            )
        peso_por_embarque[embalagem["embarque"]] = round(
            peso_por_embarque.get(embalagem["embarque"], 0.0) + embalagem["peso_total_kg"], 2
        )
        for lote, quantidade in embalagem["lotes"]:
            peso_por_lote[lote] = round(peso_por_lote.get(lote, 0.0) + quantidade, 2)

    for lote, quantidade in peso_por_lote.items():
        colhido = LOTES[lote]["quantidade_kg"]
        if quantidade > colhido + 0.01:
            raise ValueError(
                f"Lote {lote} embalado acima da quantidade colhida: {quantidade} kg > {colhido} kg"
            )

    atendido_por_embarque: dict[str, float] = {}
    atendido_por_pedido: dict[str, float] = {}
    for item in EMBARQUE_PEDIDOS:
        atendido_por_embarque[item["embarque"]] = round(
            atendido_por_embarque.get(item["embarque"], 0.0) + item["quantidade_atendida_kg"], 2
        )
        atendido_por_pedido[item["pedido"]] = round(
            atendido_por_pedido.get(item["pedido"], 0.0) + item["quantidade_atendida_kg"], 2
        )

    for embarque, peso in peso_por_embarque.items():
        atendido = atendido_por_embarque.get(embarque, 0.0)
        if abs(peso - atendido) > 0.01:
            raise ValueError(
                f"Embarque {embarque} com peso ({peso} kg) diferente da quantidade "
                f"atendida ({atendido} kg)"
            )

    for pedido, quantidade in PEDIDOS.items():
        atendido = atendido_por_pedido.get(pedido, 0.0)
        if abs(atendido - quantidade["quantidade_solicitada_kg"]) > 0.01:
            raise ValueError(
                f"Pedido {pedido} com quantidade atendida ({atendido} kg) diferente da "
                f"solicitada ({quantidade['quantidade_solicitada_kg']} kg)"
            )

    # Apenas lotes com a inspecao mais recente aprovada podem ser exportados.
    ultima_inspecao: dict[str, tuple[date, ResultadoInspecao]] = {}
    for inspecao in INSPECOES:
        atual = ultima_inspecao.get(inspecao["lote"])
        if atual is None or inspecao["data_inspecao"] >= atual[0]:
            ultima_inspecao[inspecao["lote"]] = (
                inspecao["data_inspecao"],
                inspecao["resultado"],
            )
    for lote in peso_por_lote:
        resultado = ultima_inspecao.get(lote, (date.min, ResultadoInspecao.REPROVADO))[1]
        if resultado is not ResultadoInspecao.APROVADO:
            raise ValueError(f"Lote {lote} sem inspecao aprovada nao pode ser embalado")


# ---------------------------------------------------------------------------
# Helpers de persistencia
# ---------------------------------------------------------------------------


def _normalizar_valor(valor: Any) -> Any:
    """Normaliza enums e numeros para comparacoes estaveis entre ORM e banco."""
    if isinstance(valor, Enum):
        return valor.value
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, Decimal):
        return valor.normalize()
    if isinstance(valor, float):
        return Decimal(str(valor)).normalize()
    if isinstance(valor, int):
        return Decimal(valor).normalize()
    return valor


def _valor_decimal(valor: Any) -> Decimal:
    """Converte um valor numerico para ``Decimal`` sem perda de precisao decimal."""
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor))


def _mostrar_valor(valor: Any) -> Any:
    """Exibe enums pelo seu valor persistido."""
    if isinstance(valor, Enum):
        return valor.value
    return valor


def _encontrar_unico(
    session: Session,
    model: Any,
    *,
    chave_nome: str,
    chave_valores: dict[str, Any],
    filtros: dict[str, Any],
    esperado: dict[str, Any],
    campos_comparados: tuple[str, ...],
) -> Any | None:
    """Encontra no maximo um registro e valida seus atributos relevantes.

    Registros ambiguos sao sempre rejeitados. Registros unicos, mas divergentes
    do cenario, tambem sao rejeitados para que o seed nunca reutilize uma
    entidade preexistente incompativel.
    """
    registros: list[Any] = list(session.execute(select(model).filter_by(**filtros)).scalars().all())
    descricao_chave = ", ".join(
        f"{nome}={_mostrar_valor(valor)!r}" for nome, valor in chave_valores.items()
    )

    if len(registros) > 1:
        identificadores = ", ".join(str(registro.id) for registro in registros)
        raise SeedAmbiguityError(
            f"Ambiguidade no seed: {model.__name__} com {descricao_chave} corresponde "
            f"a {len(registros)} registros (ids: {identificadores}). "
            "A execucao foi interrompida para nao escolher um registro arbitrariamente."
        )

    if not registros:
        return None

    registro = registros[0]
    divergencias: list[str] = []
    for campo in campos_comparados:
        valor_esperado = esperado[campo]
        valor_encontrado = getattr(registro, campo)
        if _normalizar_valor(valor_esperado) != _normalizar_valor(valor_encontrado):
            divergencias.append(
                f"{campo} (esperado {_mostrar_valor(valor_esperado)!r}, "
                f"encontrado {_mostrar_valor(valor_encontrado)!r})"
            )

    if divergencias:
        raise SeedConflictError(
            f"Conflito no seed: {model.__name__} com {descricao_chave} ja existe "
            f"(id={registro.id}), mas possui atributos divergentes: "
            f"{'; '.join(divergencias)}. O registro nao foi reutilizado."
        )

    return registro


def _seed_organizacao(session: Session, report: SeedReport) -> Organizacao:
    """Cria (ou reaproveita) a organizacao (tenant) do cenario."""
    organizacao = _encontrar_unico(
        session,
        Organizacao,
        chave_nome="slug",
        chave_valores={"slug": ORGANIZACAO["slug"]},
        filtros={"slug": ORGANIZACAO["slug"]},
        esperado=ORGANIZACAO,
        campos_comparados=("nome", "slug", "documento"),
    )
    if organizacao is None:
        organizacao = Organizacao(**ORGANIZACAO)
        session.add(organizacao)
        session.flush()
        report.record_created("Organizacao")
    else:
        report.record_existing("Organizacao")
    return organizacao


def _seed_papeis(session: Session, report: SeedReport) -> dict[str, Papel]:
    """Cria (ou reaproveita) o catalogo de papeis do RBAC."""
    papeis: dict[str, Papel] = {}
    for codigo in PAPEIS:
        definicao = definicao_papel(codigo)
        papel = _encontrar_unico(
            session,
            Papel,
            chave_nome="codigo",
            chave_valores={"codigo": codigo},
            filtros={"codigo": codigo},
            esperado={
                "codigo": codigo,
                "nome": definicao.nome if definicao else codigo,
                "nivel": definicao.nivel if definicao else 2,
                "escopo": definicao.escopo if definicao else "ORGANIZACAO",
            },
            campos_comparados=("codigo", "nome", "nivel", "escopo"),
        )
        if papel is None:
            papel = Papel(
                codigo=codigo,
                nome=definicao.nome if definicao else codigo,
                nivel=definicao.nivel if definicao else 2,
                escopo=definicao.escopo if definicao else "ORGANIZACAO",
                descricao=definicao.descricao if definicao else None,
                ativo=True,
            )
            session.add(papel)
            session.flush()
            report.record_created("Papel")
        else:
            report.record_existing("Papel")
        papeis[codigo] = papel
    return papeis


def _gerar_senha_temporaria() -> str:
    """Gera uma senha aleatoria para os usuarios do cenario."""
    return f"Ex_{secrets.token_urlsafe(12)}"


def _seed_usuarios(
    session: Session,
    report: SeedReport,
    papeis: dict[str, Papel],
) -> dict[str, Usuario]:
    """Cria (ou reaproveita) os usuarios de acesso do cenario.

    A senha e gerada aleatoriamente apenas para os usuarios **novos** e
    exibida uma unica vez, ao final da execucao.
    """
    usuarios: dict[str, Usuario] = {}
    for dados in USUARIOS:
        email = dados["email"]
        usuario = session.execute(
            select(Usuario).where(Usuario.email == email)
        ).scalar_one_or_none()
        if usuario is None:
            senha = _gerar_senha_temporaria()
            usuario = Usuario(
                nome=dados["nome"],
                email=email,
                senha_hash=gerar_hash_senha(senha),
                ativo=True,
                deve_trocar_senha=True,
            )
            session.add(usuario)
            session.flush()
            report.record_created("Usuario")
            report.record_credencial(email, senha)
        else:
            report.record_existing("Usuario")
        usuarios[email] = usuario
    return usuarios


def _seed_vinculos_organizacao(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    papeis: dict[str, Papel],
    usuarios: dict[str, Usuario],
) -> None:
    """Vincula cada usuario a organizacao com o papel definido no cenario."""
    for dados in USUARIOS:
        usuario = usuarios[dados["email"]]
        papel = papeis[dados["papel_organizacao"]]
        vinculo = session.execute(
            select(UsuarioOrganizacao).where(
                UsuarioOrganizacao.usuario_id == usuario.id,
                UsuarioOrganizacao.organizacao_id == organizacao.id,
            )
        ).scalar_one_or_none()
        if vinculo is None:
            vinculo = UsuarioOrganizacao(
                usuario_id=usuario.id,
                organizacao_id=organizacao.id,
                papel_id=papel.id,
                ativo=True,
            )
            session.add(vinculo)
            session.flush()
            report.record_created("UsuarioOrganizacao")
        else:
            if vinculo.papel_id != papel.id:
                raise SeedConflictError(
                    f"Conflito no seed: o vinculo de {dados['email']} com a organizacao "
                    f"usa o papel {vinculo.papel.codigo}, mas o cenario espera "
                    f"{dados['papel_organizacao']}."
                )
            report.record_existing("UsuarioOrganizacao")


def _seed_vinculos_fazenda(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    papeis: dict[str, Papel],
    usuarios: dict[str, Usuario],
    fazendas: dict[str, Fazenda],
) -> None:
    """Vincula cada usuario as fazendas indicadas no cenario."""
    for dados in USUARIOS:
        usuario = usuarios[dados["email"]]
        for nome_fazenda, codigo_papel in dados["fazendas"]:
            fazenda = fazendas[nome_fazenda]
            papel = papeis[codigo_papel]
            vinculo = session.execute(
                select(UsuarioFazenda).where(
                    UsuarioFazenda.usuario_id == usuario.id,
                    UsuarioFazenda.fazenda_id == fazenda.id,
                )
            ).scalar_one_or_none()
            if vinculo is None:
                vinculo = UsuarioFazenda(
                    usuario_id=usuario.id,
                    organizacao_id=organizacao.id,
                    fazenda_id=fazenda.id,
                    papel_id=papel.id,
                    ativo=True,
                )
                session.add(vinculo)
                session.flush()
                report.record_created("UsuarioFazenda")
            else:
                if vinculo.papel_id != papel.id:
                    raise SeedConflictError(
                        f"Conflito no seed: o vinculo de {dados['email']} com a fazenda "
                        f"{nome_fazenda} usa o papel {vinculo.papel.codigo}, mas o cenario "
                        f"espera {codigo_papel}."
                    )
                report.record_existing("UsuarioFazenda")


def _seed_fazendas(
    session: Session, report: SeedReport, organizacao: Organizacao
) -> dict[str, Fazenda]:
    """Cria (ou reaproveita) as fazendas do cenario."""
    fazendas: dict[str, Fazenda] = {}
    for dados in FAZENDAS:
        esperado = {**dados, "organizacao_id": organizacao.id}
        fazenda = _encontrar_unico(
            session,
            Fazenda,
            chave_nome="(organizacao_id, nome)",
            chave_valores={"organizacao_id": organizacao.id, "nome": dados["nome"]},
            filtros={"organizacao_id": organizacao.id, "nome": dados["nome"]},
            esperado=esperado,
            campos_comparados=("organizacao_id", "localizacao", "produtor_responsavel"),
        )
        if fazenda is None:
            fazenda = Fazenda(**esperado)
            session.add(fazenda)
            session.flush()
            report.record_created("Fazenda")
        else:
            report.record_existing("Fazenda")
        fazendas[dados["nome"]] = fazenda
    return fazendas


def _seed_pomares(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    fazendas: dict[str, Fazenda],
) -> dict[tuple[str, str], Pomar]:
    """Cria (ou reaproveita) os pomares de cada fazenda."""
    pomares: dict[tuple[str, str], Pomar] = {}
    for dados in POMARES:
        fazenda = fazendas[dados["fazenda"]]
        esperado = {
            "organizacao_id": organizacao.id,
            "fazenda_id": fazenda.id,
            "variedade": dados["variedade"],
            "area_hectares": dados["area_hectares"],
        }
        pomar = _encontrar_unico(
            session,
            Pomar,
            chave_nome="(fazenda_id, variedade)",
            chave_valores=esperado,
            filtros={
                "organizacao_id": organizacao.id,
                "fazenda_id": fazenda.id,
                "variedade": dados["variedade"],
            },
            esperado=esperado,
            campos_comparados=("organizacao_id", "fazenda_id", "variedade", "area_hectares"),
        )
        if pomar is None:
            pomar = Pomar(
                organizacao_id=organizacao.id,
                fazenda_id=fazenda.id,
                variedade=dados["variedade"],
                area_hectares=dados["area_hectares"],
            )
            session.add(pomar)
            session.flush()
            report.record_created("Pomar")
        else:
            report.record_existing("Pomar")
        pomares[(dados["fazenda"], dados["variedade"])] = pomar
    return pomares


def _seed_funcionarios(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    usuarios: dict[str, Usuario],
) -> dict[str, Funcionario]:
    """Cria (ou reaproveita) os funcionarios, usando o email como chave natural."""
    funcionarios: dict[str, Funcionario] = {}
    for dados in FUNCIONARIOS:
        esperado = {
            **dados,
            "organizacao_id": organizacao.id,
            "usuario_id": usuarios[dados["email"]].id if dados["email"] in usuarios else None,
        }
        funcionario = _encontrar_unico(
            session,
            Funcionario,
            chave_nome="(organizacao_id, email)",
            chave_valores={"organizacao_id": organizacao.id, "email": dados["email"]},
            filtros={"organizacao_id": organizacao.id, "email": dados["email"]},
            esperado=esperado,
            campos_comparados=("organizacao_id", "nome", "cargo", "telefone"),
        )
        if funcionario is None:
            funcionario = Funcionario(
                organizacao_id=organizacao.id,
                nome=dados["nome"],
                cargo=dados["cargo"],
                email=dados["email"],
                telefone=dados["telefone"],
                usuario_id=esperado["usuario_id"],
            )
            session.add(funcionario)
            session.flush()
            report.record_created("Funcionario")
        else:
            report.record_existing("Funcionario")
        funcionarios[dados["email"]] = funcionario
    return funcionarios


def _seed_lotes(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    pomares: dict[tuple[str, str], Pomar],
) -> dict[str, LoteColheita]:
    """Cria (ou reaproveita) os lotes de colheita de cada pomar."""
    lotes: dict[str, LoteColheita] = {}
    for chave, dados in LOTES.items():
        pomar = pomares[dados["pomar"]]
        esperado = {
            "organizacao_id": organizacao.id,
            "pomar_id": pomar.id,
            "data_colheita": dados["data_colheita"],
            "quantidade_kg": dados["quantidade_kg"],
            "variedade": dados["variedade"],
        }
        lote = _encontrar_unico(
            session,
            LoteColheita,
            chave_nome="(pomar_id, data_colheita)",
            chave_valores=esperado,
            filtros={
                "organizacao_id": organizacao.id,
                "pomar_id": pomar.id,
                "data_colheita": dados["data_colheita"],
            },
            esperado=esperado,
            campos_comparados=(
                "organizacao_id",
                "pomar_id",
                "data_colheita",
                "quantidade_kg",
                "variedade",
            ),
        )
        if lote is None:
            lote = LoteColheita(
                organizacao_id=organizacao.id,
                pomar_id=pomar.id,
                data_colheita=dados["data_colheita"],
                quantidade_kg=dados["quantidade_kg"],
                variedade=dados["variedade"],
            )
            session.add(lote)
            session.flush()
            report.record_created("LoteColheita")
        else:
            report.record_existing("LoteColheita")
        lotes[chave] = lote
    return lotes


def _seed_inspecoes(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    lotes: dict[str, LoteColheita],
    funcionarios: dict[str, Funcionario],
) -> list[InspecaoQualidade]:
    """Cria (ou reaproveita) as inspecoes de qualidade dos lotes."""
    inspecoes: list[InspecaoQualidade] = []
    for dados in INSPECOES:
        lote = lotes[dados["lote"]]
        inspetor = funcionarios[dados["inspetor"]]
        esperado = {
            "organizacao_id": organizacao.id,
            "lote_id": lote.id,
            "inspetor_id": inspetor.id,
            "classificacao": dados["classificacao"],
            "percentual_defeitos": dados["percentual_defeitos"],
            "resultado": dados["resultado"],
            "observacoes": dados["observacoes"],
            "data_inspecao": dados["data_inspecao"],
        }
        inspecao = _encontrar_unico(
            session,
            InspecaoQualidade,
            chave_nome="(lote_id, data_inspecao)",
            chave_valores=esperado,
            filtros={
                "organizacao_id": organizacao.id,
                "lote_id": lote.id,
                "data_inspecao": dados["data_inspecao"],
            },
            esperado=esperado,
            campos_comparados=(
                "organizacao_id",
                "lote_id",
                "inspetor_id",
                "classificacao",
                "percentual_defeitos",
                "resultado",
                "observacoes",
                "data_inspecao",
            ),
        )
        if inspecao is None:
            inspecao = InspecaoQualidade(
                organizacao_id=organizacao.id,
                lote_id=lote.id,
                inspetor_id=inspetor.id,
                classificacao=dados["classificacao"],
                percentual_defeitos=dados["percentual_defeitos"],
                resultado=dados["resultado"],
                observacoes=dados["observacoes"],
                data_inspecao=dados["data_inspecao"],
            )
            session.add(inspecao)
            session.flush()
            report.record_created("InspecaoQualidade")
        else:
            report.record_existing("InspecaoQualidade")
        inspecoes.append(inspecao)
    return inspecoes


def _seed_clientes(
    session: Session, report: SeedReport, organizacao: Organizacao
) -> dict[str, ClienteImportador]:
    """Cria (ou reaproveita) os clientes importadores."""
    clientes: dict[str, ClienteImportador] = {}
    for dados in CLIENTES:
        esperado = {**dados, "organizacao_id": organizacao.id}
        cliente = _encontrar_unico(
            session,
            ClienteImportador,
            chave_nome="(organizacao_id, nome)",
            chave_valores={"organizacao_id": organizacao.id, "nome": dados["nome"]},
            filtros={"organizacao_id": organizacao.id, "nome": dados["nome"]},
            esperado=esperado,
            campos_comparados=(
                "organizacao_id",
                "pais",
                "contato_nome",
                "contato_email",
                "contato_telefone",
                "endereco",
            ),
        )
        if cliente is None:
            cliente = ClienteImportador(**esperado)
            session.add(cliente)
            session.flush()
            report.record_created("ClienteImportador")
        else:
            report.record_existing("ClienteImportador")
        clientes[dados["nome"]] = cliente
    return clientes


def _seed_pedidos(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    clientes: dict[str, ClienteImportador],
) -> dict[str, Pedido]:
    """Cria (ou reaproveita) os pedidos de compra."""
    pedidos: dict[str, Pedido] = {}
    for chave, dados in PEDIDOS.items():
        cliente = clientes[dados["cliente"]]
        esperado = {
            "organizacao_id": organizacao.id,
            "cliente_id": cliente.id,
            "quantidade_solicitada_kg": dados["quantidade_solicitada_kg"],
            "preco_acordado_por_kg": dados["preco_acordado_por_kg"],
            "prazo_entrega": dados["prazo_entrega"],
        }
        pedido = _encontrar_unico(
            session,
            Pedido,
            chave_nome="(cliente_id, prazo_entrega)",
            chave_valores=esperado,
            filtros={
                "organizacao_id": organizacao.id,
                "cliente_id": cliente.id,
                "prazo_entrega": dados["prazo_entrega"],
            },
            esperado=esperado,
            campos_comparados=(
                "organizacao_id",
                "cliente_id",
                "quantidade_solicitada_kg",
                "preco_acordado_por_kg",
                "prazo_entrega",
            ),
        )
        if pedido is None:
            pedido = Pedido(
                organizacao_id=organizacao.id,
                cliente_id=cliente.id,
                quantidade_solicitada_kg=dados["quantidade_solicitada_kg"],
                preco_acordado_por_kg=dados["preco_acordado_por_kg"],
                prazo_entrega=dados["prazo_entrega"],
            )
            session.add(pedido)
            session.flush()
            report.record_created("Pedido")
        else:
            report.record_existing("Pedido")
        pedidos[chave] = pedido
    return pedidos


def _seed_embarques(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    funcionarios: dict[str, Funcionario],
) -> dict[str, Embarque]:
    """Cria (ou reaproveita) os embarques."""
    embarques: dict[str, Embarque] = {}
    for chave, dados in EMBARQUES.items():
        responsavel = funcionarios[dados["responsavel"]]
        esperado = {
            "organizacao_id": organizacao.id,
            "responsavel_id": responsavel.id,
            "transportadora": dados["transportadora"],
            "navio_rota": dados["navio_rota"],
            "data_saida": dados["data_saida"],
            "data_prevista_chegada": dados["data_prevista_chegada"],
            "status": dados["status"],
            "observacoes": dados["observacoes"],
        }
        embarque = _encontrar_unico(
            session,
            Embarque,
            chave_nome="(transportadora, navio_rota, data_saida)",
            chave_valores=esperado,
            filtros={
                "organizacao_id": organizacao.id,
                "transportadora": dados["transportadora"],
                "navio_rota": dados["navio_rota"],
                "data_saida": dados["data_saida"],
            },
            esperado=esperado,
            campos_comparados=(
                "organizacao_id",
                "responsavel_id",
                "transportadora",
                "navio_rota",
                "data_saida",
                "data_prevista_chegada",
                "status",
                "observacoes",
            ),
        )
        if embarque is None:
            embarque = Embarque(
                organizacao_id=organizacao.id,
                responsavel_id=responsavel.id,
                transportadora=dados["transportadora"],
                navio_rota=dados["navio_rota"],
                data_saida=dados["data_saida"],
                data_prevista_chegada=dados["data_prevista_chegada"],
                status=dados["status"],
                observacoes=dados["observacoes"],
            )
            session.add(embarque)
            session.flush()
            report.record_created("Embarque")
        else:
            report.record_existing("Embarque")
        embarques[chave] = embarque
    return embarques


def _seed_embalagens(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    embarques: dict[str, Embarque],
) -> list[Embalagem]:
    """Cria (ou reaproveita) as embalagens de cada embarque."""
    embalagens: list[Embalagem] = []
    for dados in EMBALAGENS:
        embarque = embarques[dados["embarque"]]
        esperado = {
            "organizacao_id": organizacao.id,
            "embarque_id": embarque.id,
            "tipo": dados["tipo"],
            "peso_total_kg": dados["peso_total_kg"],
            "quantidade_unidades": dados["quantidade_unidades"],
        }
        embalagem = _encontrar_unico(
            session,
            Embalagem,
            chave_nome="(embarque_id, tipo, peso_total_kg)",
            chave_valores=esperado,
            filtros={
                "organizacao_id": organizacao.id,
                "embarque_id": embarque.id,
                "tipo": dados["tipo"],
                "peso_total_kg": dados["peso_total_kg"],
            },
            esperado=esperado,
            campos_comparados=(
                "organizacao_id",
                "embarque_id",
                "tipo",
                "peso_total_kg",
                "quantidade_unidades",
            ),
        )
        if embalagem is None:
            embalagem = Embalagem(
                organizacao_id=organizacao.id,
                embarque_id=embarque.id,
                tipo=dados["tipo"],
                peso_total_kg=dados["peso_total_kg"],
                quantidade_unidades=dados["quantidade_unidades"],
            )
            session.add(embalagem)
            session.flush()
            report.record_created("Embalagem")
        else:
            report.record_existing("Embalagem")
        embalagens.append(embalagem)
    return embalagens


def _seed_lote_embalagem(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    lotes: dict[str, LoteColheita],
    embalagens: list[Embalagem],
) -> None:
    """Popula a tabela associativa ``lote_embalagem`` com as quantidades."""
    for dados, embalagem in zip(EMBALAGENS, embalagens, strict=True):
        for chave_lote, quantidade in dados["lotes"]:
            lote = lotes[chave_lote]
            existentes = session.execute(
                select(
                    lote_embalagem.c.lote_id,
                    lote_embalagem.c.embalagem_id,
                    lote_embalagem.c.quantidade_kg,
                ).where(
                    lote_embalagem.c.lote_id == lote.id,
                    lote_embalagem.c.embalagem_id == embalagem.id,
                )
            ).all()
            if len(existentes) > 1:
                raise SeedAmbiguityError(
                    "Ambiguidade no seed: a associacao LoteColheita <-> Embalagem "
                    f"para lote_id={lote.id} e embalagem_id={embalagem.id} corresponde a "
                    f"{len(existentes)} linhas. A execucao foi interrompida."
                )
            if existentes:
                quantidade_encontrada = existentes[0][2]
                if _valor_decimal(quantidade_encontrada) != _valor_decimal(quantidade):
                    raise SeedConflictError(
                        "Conflito no seed: a associacao LoteColheita <-> Embalagem "
                        f"para lote_id={lote.id} e embalagem_id={embalagem.id} ja existe "
                        f"com quantidade_kg={quantidade_encontrada}, mas o cenario espera "
                        f"{quantidade}. A associacao nao foi reutilizada."
                    )
                report.record_existing("LoteColheita <-> Embalagem")
            else:
                session.execute(
                    lote_embalagem.insert().values(
                        lote_id=lote.id,
                        embalagem_id=embalagem.id,
                        organizacao_id=organizacao.id,
                        quantidade_kg=quantidade,
                    )
                )
                report.record_created("LoteColheita <-> Embalagem")


def _seed_embarque_pedido(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    embarques: dict[str, Embarque],
    pedidos: dict[str, Pedido],
) -> None:
    """Popula a tabela associativa ``embarque_pedido`` com as quantidades."""
    for dados in EMBARQUE_PEDIDOS:
        embarque = embarques[dados["embarque"]]
        pedido = pedidos[dados["pedido"]]
        existentes = session.execute(
            select(
                embarque_pedido.c.embarque_id,
                embarque_pedido.c.pedido_id,
                embarque_pedido.c.quantidade_atendida_kg,
            ).where(
                embarque_pedido.c.embarque_id == embarque.id,
                embarque_pedido.c.pedido_id == pedido.id,
            )
        ).all()
        if len(existentes) > 1:
            raise SeedAmbiguityError(
                "Ambiguidade no seed: a associacao Embarque <-> Pedido "
                f"para embarque_id={embarque.id} e pedido_id={pedido.id} corresponde a "
                f"{len(existentes)} linhas. A execucao foi interrompida."
            )
        if existentes:
            quantidade_encontrada = existentes[0][2]
            quantidade_esperada = dados["quantidade_atendida_kg"]
            if _valor_decimal(quantidade_encontrada) != _valor_decimal(quantidade_esperada):
                raise SeedConflictError(
                    "Conflito no seed: a associacao Embarque <-> Pedido "
                    f"para embarque_id={embarque.id} e pedido_id={pedido.id} ja existe "
                    f"com quantidade_atendida_kg={quantidade_encontrada}, mas o cenario "
                    f"espera {quantidade_esperada}. A associacao nao foi reutilizada."
                )
            report.record_existing("Embarque <-> Pedido")
        else:
            session.execute(
                embarque_pedido.insert().values(
                    embarque_id=embarque.id,
                    pedido_id=pedido.id,
                    organizacao_id=organizacao.id,
                    quantidade_atendida_kg=dados["quantidade_atendida_kg"],
                )
            )
            report.record_created("Embarque <-> Pedido")


def _seed_documentos(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    embarques: dict[str, Embarque],
) -> list[DocumentoExportacao]:
    """Cria (ou reaproveita) os documentos de exportacao de cada embarque."""
    documentos: list[DocumentoExportacao] = []
    for dados in DOCUMENTOS:
        embarque = embarques[dados["embarque"]]
        esperado = {
            "organizacao_id": organizacao.id,
            "embarque_id": embarque.id,
            "tipo": dados["tipo"],
            "numero": dados["numero"],
            "data_emissao": dados["data_emissao"],
            "data_validade": dados["data_validade"],
            "arquivo_url": dados["arquivo_url"],
        }
        documento = _encontrar_unico(
            session,
            DocumentoExportacao,
            chave_nome="(embarque_id, tipo, numero)",
            chave_valores=esperado,
            filtros={
                "organizacao_id": organizacao.id,
                "embarque_id": embarque.id,
                "tipo": dados["tipo"],
                "numero": dados["numero"],
            },
            esperado=esperado,
            campos_comparados=(
                "organizacao_id",
                "embarque_id",
                "tipo",
                "numero",
                "data_emissao",
                "data_validade",
                "arquivo_url",
            ),
        )
        if documento is None:
            documento = DocumentoExportacao(
                organizacao_id=organizacao.id,
                embarque_id=embarque.id,
                tipo=dados["tipo"],
                numero=dados["numero"],
                data_emissao=dados["data_emissao"],
                data_validade=dados["data_validade"],
                arquivo_url=dados["arquivo_url"],
            )
            session.add(documento)
            session.flush()
            report.record_created("DocumentoExportacao")
        else:
            report.record_existing("DocumentoExportacao")
        documentos.append(documento)
    return documentos


def _valor_pagamento_esperado(chave_pedido: str) -> Decimal:
    """Calcula o valor monetario esperado de um pedido com precisao decimal."""
    pedido = PEDIDOS[chave_pedido]
    valor = _valor_decimal(pedido["quantidade_solicitada_kg"]) * _valor_decimal(
        pedido["preco_acordado_por_kg"]
    )
    return valor.quantize(Decimal("0.01"))


def _seed_pagamentos(
    session: Session,
    report: SeedReport,
    organizacao: Organizacao,
    pedidos: dict[str, Pedido],
) -> list[Pagamento]:
    """Cria (ou reaproveita) os pagamentos dos pedidos."""
    pagamentos: list[Pagamento] = []
    for dados in PAGAMENTOS.values():
        pedido = pedidos[dados["pedido"]]
        valor = _valor_pagamento_esperado(dados["pedido"])
        esperado = {
            "organizacao_id": organizacao.id,
            "pedido_id": pedido.id,
            "valor": valor,
            "data_pagamento": dados["data_pagamento"],
            "data_vencimento": dados["data_vencimento"],
            "status": dados["status"],
            "forma_pagamento": dados["forma_pagamento"],
            "observacoes": dados["observacoes"],
        }
        pagamento = _encontrar_unico(
            session,
            Pagamento,
            chave_nome="pedido_id",
            chave_valores={"pedido_id": pedido.id},
            filtros={"organizacao_id": organizacao.id, "pedido_id": pedido.id},
            esperado=esperado,
            campos_comparados=(
                "organizacao_id",
                "pedido_id",
                "valor",
                "data_pagamento",
                "data_vencimento",
                "status",
                "forma_pagamento",
                "observacoes",
            ),
        )
        if pagamento is None:
            pagamento = Pagamento(
                organizacao_id=organizacao.id,
                pedido_id=pedido.id,
                valor=valor,
                data_pagamento=dados["data_pagamento"],
                data_vencimento=dados["data_vencimento"],
                status=dados["status"],
                forma_pagamento=dados["forma_pagamento"],
                observacoes=dados["observacoes"],
            )
            session.add(pagamento)
            session.flush()
            report.record_created("Pagamento")
        else:
            report.record_existing("Pagamento")
        pagamentos.append(pagamento)
    return pagamentos


def _assert_exact_children(
    session: Session,
    model: Any,
    fk_attribute: str,
    expected_by_parent: dict[str, set[str]],
    relation_name: str,
) -> None:
    """Exige que os filhos preexistentes de cada pai sejam exatamente os do cenario."""
    parent_ids = set(expected_by_parent)
    if not parent_ids:
        return

    fk_column = getattr(model, fk_attribute)
    linhas = cast(
        "list[tuple[Any, str]]",
        session.execute(select(model.id, fk_column).where(fk_column.in_(parent_ids))).all(),
    )
    actual_by_parent: dict[str, set[Any]] = {parent_id: set() for parent_id in parent_ids}
    for child_id, parent_id in linhas:
        actual_by_parent.setdefault(parent_id, set()).add(child_id)

    for parent_id, expected_ids in expected_by_parent.items():
        actual_ids = actual_by_parent.get(parent_id, set())
        if actual_ids == expected_ids:
            continue
        extras = sorted(actual_ids - expected_ids)
        faltantes = sorted(expected_ids - actual_ids)
        detalhes: list[str] = []
        if extras:
            detalhes.append(f"registros preexistentes extras: {', '.join(extras)}")
        if faltantes:
            detalhes.append(f"registros do cenario ausentes: {', '.join(faltantes)}")
        raise SeedConflictError(
            f"Conflito no seed: os registros de {relation_name} para o pai id={parent_id} "
            f"nao correspondem exatamente ao cenario ({'; '.join(detalhes)})."
        )


def _validate_persisted_state(
    session: Session,
    *,
    lotes: dict[str, LoteColheita],
    inspecoes: list[InspecaoQualidade],
    embalagens: list[Embalagem],
    embarques: dict[str, Embarque],
    pedidos: dict[str, Pedido],
    documentos: list[DocumentoExportacao],
    pagamentos: list[Pagamento],
) -> None:
    """Valida associacoes e totais realmente persistidos no banco."""
    expected_inspections_by_lote: dict[str, set[str]] = {}
    for dados, inspecao in zip(INSPECOES, inspecoes, strict=True):
        lote_id = lotes[dados["lote"]].id
        expected_inspections_by_lote.setdefault(lote_id, set()).add(inspecao.id)

    expected_packages_by_embarque: dict[str, set[str]] = {}
    expected_documents_by_embarque: dict[str, set[str]] = {}
    expected_lote_embalagem: dict[tuple[str, str], Decimal] = {}
    expected_embarque_pedido: dict[tuple[str, str], Decimal] = {}

    for dados, embalagem in zip(EMBALAGENS, embalagens, strict=True):
        embarque_id = embarques[dados["embarque"]].id
        expected_packages_by_embarque.setdefault(embarque_id, set()).add(embalagem.id)
        for chave_lote, quantidade in dados["lotes"]:
            lote_id = lotes[chave_lote].id
            expected_lote_embalagem[(lote_id, embalagem.id)] = _valor_decimal(quantidade)

    for dados, documento in zip(DOCUMENTOS, documentos, strict=True):
        embarque_id = embarques[dados["embarque"]].id
        expected_documents_by_embarque.setdefault(embarque_id, set()).add(documento.id)

    for dados in EMBARQUE_PEDIDOS:
        embarque_id = embarques[dados["embarque"]].id
        pedido_id = pedidos[dados["pedido"]].id
        expected_embarque_pedido[(embarque_id, pedido_id)] = _valor_decimal(
            dados["quantidade_atendida_kg"]
        )

    _assert_exact_children(
        session,
        InspecaoQualidade,
        "lote_id",
        expected_inspections_by_lote,
        "InspecaoQualidade",
    )
    _assert_exact_children(
        session,
        Embalagem,
        "embarque_id",
        expected_packages_by_embarque,
        "Embalagem",
    )
    _assert_exact_children(
        session,
        DocumentoExportacao,
        "embarque_id",
        expected_documents_by_embarque,
        "DocumentoExportacao",
    )

    lote_ids = {lote.id for lote in lotes.values()}
    embalagem_ids = {embalagem.id for embalagem in embalagens}
    actual_lote_embalagem: dict[tuple[str, str], Decimal] = {}
    if lote_ids and embalagem_ids:
        linhas = cast(
            "list[tuple[str, str, Decimal]]",
            session.execute(
                select(
                    lote_embalagem.c.lote_id,
                    lote_embalagem.c.embalagem_id,
                    lote_embalagem.c.quantidade_kg,
                ).where(
                    or_(
                        lote_embalagem.c.lote_id.in_(lote_ids),
                        lote_embalagem.c.embalagem_id.in_(embalagem_ids),
                    )
                )
            ).all(),
        )
        for lote_id, embalagem_id, quantidade in linhas:
            actual_lote_embalagem[(lote_id, embalagem_id)] = _valor_decimal(quantidade)

    if set(actual_lote_embalagem) != set(expected_lote_embalagem):
        extras = sorted(set(actual_lote_embalagem) - set(expected_lote_embalagem))
        faltantes = sorted(set(expected_lote_embalagem) - set(actual_lote_embalagem))
        raise SeedConflictError(
            "Conflito no seed: as associacoes LoteColheita <-> Embalagem nao "
            "correspondem exatamente ao cenario "
            f"(extras: {extras}; faltantes: {faltantes})."
        )
    for chave, quantidade_esperada in expected_lote_embalagem.items():
        quantidade_encontrada = actual_lote_embalagem[chave]
        if quantidade_encontrada != quantidade_esperada:
            raise SeedConflictError(
                "Conflito no seed: a associacao LoteColheita <-> Embalagem "
                f"{chave} possui quantidade_kg={quantidade_encontrada}, mas o cenario "
                f"espera {quantidade_esperada}."
            )

    embarque_ids = {embarque.id for embarque in embarques.values()}
    pedido_ids = {pedido.id for pedido in pedidos.values()}
    actual_embarque_pedido: dict[tuple[str, str], Decimal] = {}
    if embarque_ids and pedido_ids:
        linhas = cast(
            "list[tuple[str, str, Decimal]]",
            session.execute(
                select(
                    embarque_pedido.c.embarque_id,
                    embarque_pedido.c.pedido_id,
                    embarque_pedido.c.quantidade_atendida_kg,
                ).where(
                    or_(
                        embarque_pedido.c.embarque_id.in_(embarque_ids),
                        embarque_pedido.c.pedido_id.in_(pedido_ids),
                    )
                )
            ).all(),
        )
        for embarque_id, pedido_id, quantidade in linhas:
            actual_embarque_pedido[(embarque_id, pedido_id)] = _valor_decimal(quantidade)

    if set(actual_embarque_pedido) != set(expected_embarque_pedido):
        extras = sorted(set(actual_embarque_pedido) - set(expected_embarque_pedido))
        faltantes = sorted(set(expected_embarque_pedido) - set(actual_embarque_pedido))
        raise SeedConflictError(
            "Conflito no seed: as associacoes Embarque <-> Pedido nao correspondem "
            f"exatamente ao cenario (extras: {extras}; faltantes: {faltantes})."
        )
    for chave, quantidade_esperada in expected_embarque_pedido.items():
        quantidade_encontrada = actual_embarque_pedido[chave]
        if quantidade_encontrada != quantidade_esperada:
            raise SeedConflictError(
                "Conflito no seed: a associacao Embarque <-> Pedido "
                f"{chave} possui quantidade_atendida_kg={quantidade_encontrada}, mas o "
                f"cenario espera {quantidade_esperada}."
            )

    inspections_by_lote: dict[str, list[InspecaoQualidade]] = {}
    if lote_ids:
        for inspecao in session.execute(
            select(InspecaoQualidade).where(InspecaoQualidade.lote_id.in_(lote_ids))
        ).scalars():
            inspections_by_lote.setdefault(inspecao.lote_id, []).append(inspecao)

    packed_lote_ids = {lote_id for lote_id, _ in expected_lote_embalagem}
    for lote_id in packed_lote_ids:
        inspecoes_do_lote = inspections_by_lote.get(lote_id, [])
        if not inspecoes_do_lote:
            raise SeedConflictError(
                f"Conflito no seed: o lote id={lote_id} seria exportado sem inspecao."
            )
        data_mais_recente = max(inspecao.data_inspecao for inspecao in inspecoes_do_lote)
        mais_recentes = [
            inspecao
            for inspecao in inspecoes_do_lote
            if inspecao.data_inspecao == data_mais_recente
        ]
        if len(mais_recentes) > 1:
            raise SeedAmbiguityError(
                f"Ambiguidade no seed: o lote id={lote_id} possui multiplas inspecoes "
                f"na data mais recente {data_mais_recente}."
            )
        if mais_recentes[0].resultado != ResultadoInspecao.APROVADO:
            raise SeedConflictError(
                f"Conflito no seed: a inspecao mais recente do lote id={lote_id} tem "
                f"resultado {mais_recentes[0].resultado.value}; lotes exportados devem "
                "estar aprovados."
            )

    for embalagem in embalagens:
        quantidade_real = sum(
            (
                quantidade
                for (lote_id, embalagem_id), quantidade in actual_lote_embalagem.items()
                if embalagem_id == embalagem.id
            ),
            Decimal("0"),
        )
        quantidade_esperada = _valor_decimal(embalagem.peso_total_kg)
        if quantidade_real != quantidade_esperada:
            raise SeedConflictError(
                f"Conflito no seed: a embalagem id={embalagem.id} soma "
                f"{quantidade_real} kg, mas registra peso_total_kg={quantidade_esperada}."
            )

    expected_embarque_pedido_totais: dict[str, Decimal] = {}
    for dados in EMBARQUE_PEDIDOS:
        embarque_id = embarques[dados["embarque"]].id
        quantidade = _valor_decimal(dados["quantidade_atendida_kg"])
        expected_embarque_pedido_totais[embarque_id] = (
            expected_embarque_pedido_totais.get(embarque_id, Decimal("0")) + quantidade
        )

    for embarque in embarques.values():
        peso_real = sum(
            (
                _valor_decimal(embalagem.peso_total_kg)
                for embalagem in embalagens
                if embalagem.embarque_id == embarque.id
            ),
            Decimal("0"),
        )
        peso_esperado = sum(
            (
                _valor_decimal(embalagem["peso_total_kg"])
                for embalagem in EMBALAGENS
                if embarque.id == embarques[embalagem["embarque"]].id
            ),
            Decimal("0"),
        )
        if peso_real != peso_esperado:
            raise SeedConflictError(
                f"Conflito no seed: o embarque id={embarque.id} possui {peso_real} kg "
                f"embarcados, mas o cenario espera {peso_esperado} kg."
            )
        atendido_real = sum(
            (
                quantidade
                for (embarque_id, _), quantidade in actual_embarque_pedido.items()
                if embarque_id == embarque.id
            ),
            Decimal("0"),
        )
        atendido_esperado = expected_embarque_pedido_totais[embarque.id]
        if atendido_real != atendido_esperado:
            raise SeedConflictError(
                f"Conflito no seed: o embarque id={embarque.id} atende {atendido_real} kg, "
                f"mas o cenario espera {atendido_esperado} kg."
            )

    for pedido in pedidos.values():
        atendido_real = sum(
            (
                quantidade
                for (_, pedido_id), quantidade in actual_embarque_pedido.items()
                if pedido_id == pedido.id
            ),
            Decimal("0"),
        )
        quantidade_esperada = _valor_decimal(pedido.quantidade_solicitada_kg)
        if atendido_real != quantidade_esperada:
            raise SeedConflictError(
                f"Conflito no seed: o pedido id={pedido.id} possui {atendido_real} kg "
                f"atendidos, mas solicita {quantidade_esperada} kg."
            )

    expected_lote_embalado: dict[str, Decimal] = {}
    for (lote_id, _), quantidade in expected_lote_embalagem.items():
        expected_lote_embalado[lote_id] = (
            expected_lote_embalado.get(lote_id, Decimal("0")) + quantidade
        )
    for lote in lotes.values():
        embalado_real = sum(
            (
                quantidade
                for (lote_id, _), quantidade in actual_lote_embalagem.items()
                if lote_id == lote.id
            ),
            Decimal("0"),
        )
        embalado_esperado = expected_lote_embalado.get(lote.id, Decimal("0"))
        if embalado_real != embalado_esperado:
            raise SeedConflictError(
                f"Conflito no seed: o lote id={lote.id} possui {embalado_real} kg "
                f"embalados, mas o cenario espera {embalado_esperado} kg."
            )

    pagamentos_por_pedido: dict[str, Decimal] = {}
    if pedido_ids:
        linhas_pagamentos = session.execute(
            select(Pagamento.pedido_id, Pagamento.valor).where(Pagamento.pedido_id.in_(pedido_ids))
        ).all()
        for pedido_id, valor in linhas_pagamentos:
            if pedido_id in pagamentos_por_pedido:
                raise SeedAmbiguityError(
                    f"Ambiguidade no seed: o pedido id={pedido_id} possui multiplos pagamentos."
                )
            pagamentos_por_pedido[pedido_id] = _valor_decimal(valor)

    for pagamento in pagamentos:
        valor_esperado = _valor_pagamento_esperado(
            next(chave for chave, pedido in pedidos.items() if pedido.id == pagamento.pedido_id)
        )
        valor_encontrado = pagamentos_por_pedido.get(pagamento.pedido_id)
        if valor_encontrado is None or valor_encontrado != valor_esperado:
            raise SeedConflictError(
                f"Conflito no seed: o pagamento do pedido id={pagamento.pedido_id} possui "
                f"valor {valor_encontrado}, mas o cenario espera {valor_esperado}."
            )


def _seed_all(session: Session, report: SeedReport) -> None:
    """Executa a populacao completa do cenario de demonstracao."""
    organizacao = _seed_organizacao(session, report)
    papeis = _seed_papeis(session, report)
    usuarios = _seed_usuarios(session, report, papeis)
    _seed_vinculos_organizacao(session, report, organizacao, papeis, usuarios)
    fazendas = _seed_fazendas(session, report, organizacao)
    pomares = _seed_pomares(session, report, organizacao, fazendas)
    _seed_vinculos_fazenda(session, report, organizacao, papeis, usuarios, fazendas)
    funcionarios = _seed_funcionarios(session, report, organizacao, usuarios)
    lotes = _seed_lotes(session, report, organizacao, pomares)
    inspecoes = _seed_inspecoes(session, report, organizacao, lotes, funcionarios)
    clientes = _seed_clientes(session, report, organizacao)
    pedidos = _seed_pedidos(session, report, organizacao, clientes)
    embarques = _seed_embarques(session, report, organizacao, funcionarios)
    embalagens = _seed_embalagens(session, report, organizacao, embarques)
    _seed_lote_embalagem(session, report, organizacao, lotes, embalagens)
    _seed_embarque_pedido(session, report, organizacao, embarques, pedidos)
    documentos = _seed_documentos(session, report, organizacao, embarques)
    pagamentos = _seed_pagamentos(session, report, organizacao, pedidos)
    _validate_persisted_state(
        session,
        lotes=lotes,
        inspecoes=inspecoes,
        embalagens=embalagens,
        embarques=embarques,
        pedidos=pedidos,
        documentos=documentos,
        pagamentos=pagamentos,
    )


# ---------------------------------------------------------------------------
# API publica
# ---------------------------------------------------------------------------


def _lock_scenario(session: Session) -> None:
    """Serializa execucoes concorrentes do seed no PostgreSQL.

    O advisory lock e de escopo de transacao: e adquirido antes das consultas de
    existencia e liberado automaticamente no commit ou rollback. SQLite, usado
    nos testes, nao recebe o lock.
    """
    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        return
    session.execute(
        text("SELECT pg_advisory_xact_lock(:namespace, :scenario)"),
        {"namespace": 7852026, "scenario": 1},
    )


def _ensure_clean_session(session: Session) -> None:
    """Impede que o seed confirme trabalho pendente de outra origem."""
    pendentes = len(session.new) + len(session.dirty) + len(session.deleted)
    if pendentes:
        raise SeedSessionError(
            "A funcao seed_data(session) exige uma sessao sem alteracoes pendentes. "
            f"Foram encontrados {pendentes} objetos pendentes; faca rollback antes "
            "de executar o seed. Nenhuma alteracao externa foi confirmada."
        )
    if session.in_transaction():
        raise SeedSessionError(
            "A funcao seed_data(session) exige uma sessao sem transacao ativa para "
            "assumir a propria transacao. Faca rollback antes de executar o seed; "
            "alteracoes externas nunca serao confirmadas pelo seed."
        )


def seed_data(session: Session) -> SeedReport:
    """Popula o banco com o cenario de demonstracao (idempotente e conflitante).

    ``seed_data`` assume a responsabilidade exclusiva pela transacao. A sessao
    recebida deve estar limpa e sem transacao ativa; qualquer pendencia externa
    e rejeitada em vez de ser confirmada pelo seed.

    Todas as insercoes sao feitas em uma unica transacao: em caso de erro, a
    transacao e revertida com ``rollback`` e a excecao e propagada.
    """
    _validate_scenario()
    _ensure_clean_session(session)
    report = SeedReport()
    try:
        with session.begin():
            _lock_scenario(session)
            _seed_all(session, report)
    except Exception:
        session.rollback()
        raise
    return report


def seed(*, allow_external: bool = False, assume_yes: bool = False) -> SeedReport:
    """Executa o seed usando a aplicacao configurada pelo ambiente.

    Em banco externo, ``allow_external=True`` e obrigatorio. Em execucao nao
    interativa, ``assume_yes=True`` tambem e obrigatorio. A funcao nunca aceita
    automaticamente a gravacao em banco externo.
    """
    app = create_app(os.environ.get("FLASK_ENV", "default"))
    if _is_external_database(app) and not allow_external:
        raise SeedError(
            "A execucao em banco externo exige allow_external=True. "
            "A opcao assume_yes=True, isoladamente, nao autoriza essa gravacao."
        )
    if not sys.stdin.isatty() and not assume_yes:
        raise SeedError(
            "A execucao nao interativa exige assume_yes=True, alem de allow_external=True "
            "quando o banco for externo."
        )
    with app.app_context():
        return seed_data(db.session())


def _describe_database(app: Any) -> str:
    """Retorna a URI do banco com a senha oculta."""
    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    try:
        return make_url(uri).render_as_string(hide_password=True)
    except Exception:  # pragma: no cover - URI nao interpretavel
        return "desconhecido"


def _is_external_database(app: Any) -> bool:
    """Informa se o banco configurado e externo ao SQLite local."""
    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    try:
        backend = make_url(uri).get_backend_name()
    except Exception:  # pragma: no cover - URI nao interpretavel
        return True
    return backend != "sqlite"


def _confirmar(assume_yes: bool) -> bool:
    """Pede confirmacao antes de gravar; em modo nao interativo exige ``--yes``."""
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        return False
    resposta = input("Confirmar a populacao do banco? [s/N] ").strip().lower()
    return resposta in {"s", "sim", "y", "yes"}


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada da linha de comando (``python -m app.seed``)."""
    parser = argparse.ArgumentParser(
        description="Popula o banco do Exportacate com o cenario de demonstracao."
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Pula a confirmacao normal; nao autoriza sozinho bancos externos.",
    )
    parser.add_argument(
        "--allow-external",
        action="store_true",
        help=(
            "Autoriza explicitamente a execucao em banco externo. Em ambiente nao "
            "interativo, use tambem --yes."
        ),
    )
    args = parser.parse_args(argv)

    app = create_app(os.environ.get("FLASK_ENV", "default"))
    with app.app_context():
        uri = _describe_database(app)
        banco_externo = _is_external_database(app)
        print("=" * 62)  # noqa: T201
        print(" Exportacate - seed de demonstracao")  # noqa: T201
        print("=" * 62)  # noqa: T201
        print(f" Banco: {uri}")  # noqa: T201
        if banco_externo:
            print(" ATENCAO: banco externo detectado (nenhuma operacao destrutiva).")  # noqa: T201
            if not args.allow_external:
                print(  # noqa: T201
                    " ERRO: banco externo exige --allow-external. A opcao --yes, "
                    "sozinha, nao autoriza essa gravacao."
                )
                return 2
        if not _confirmar(args.yes):
            if not sys.stdin.isatty():
                print(  # noqa: T201
                    " ERRO: confirmacao nao interativa exige --yes. Para banco externo, "
                    "use --allow-external --yes."
                )
                return 2
            print(" Seed cancelado.")  # noqa: T201
            return 1
        report = seed_data(db.session())

    print()  # noqa: T201
    print(report.format())  # noqa: T201
    print(report.format_credenciais())  # noqa: T201
    print()  # noqa: T201
    print(f" Total de registros criados: {report.total_created}")  # noqa: T201
    print(f" Total de registros ja existentes: {report.total_existing}")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
