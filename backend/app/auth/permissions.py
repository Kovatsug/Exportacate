"""Catalogo de permissoes e matriz papel -> permissoes (RBAC).

A matriz vive em **codigo** (e nao em tabela) para que o modelo de acesso seja
versionado, revisavel e testavel; a tabela `papel` guarda apenas o catalogo
(nome, nivel, escopo) e permite desativar um papel sem apagar historico.

Hierarquia de acesso
--------------------

1. **Plataforma** (`ADMIN_PLATAFORMA`): administracao global do SaaS. E
   distinto do administrador de uma organizacao e nunca e criado
   automaticamente.
2. **Organizacao** (`ADMIN_ORGANIZACAO`, `GERENTE`, `FUNCIONARIO`): papel do
   usuario dentro da empresa. Define as permissoes de escopo organizacao e o
   alcance das fazendas que ele enxerga.
3. **Fazenda** (`GERENTE_FAZENDA`, `OPERADOR`, `INSPETOR`): papel do usuario
   em uma fazenda especifica (vinculo `UsuarioFazenda`).

Regra de nao ampliacao
----------------------

As permissoes de nivel fazenda **nunca** concedem capacidades de escopo
organizacao (gerenciar usuarios, pedidos, pagamentos...). Consequentemente, um
vinculo de nivel inferior nunca amplia os privilegios concedidos em nivel
superior: ele apenas **restringe** o alcance a uma fazenda e concede o conjunto
de capacidades de producao proprio do papel.
"""

from __future__ import annotations

from dataclasses import dataclass

# --------------------------------------------------------------------------
# Permissoes de escopo ORGANIZACAO (independentes de fazenda)
# --------------------------------------------------------------------------
PERMISSOES_ORGANIZACAO: frozenset[str] = frozenset(
    {
        "dashboard:ler",
        "organizacao:ler",
        "organizacao:gerenciar",
        "usuarios:ler",
        "usuarios:gerenciar",
        "clientes:ler",
        "clientes:gerenciar",
        "pedidos:ler",
        "pedidos:gerenciar",
        "pagamentos:ler",
        "pagamentos:gerenciar",
        "embarques:ler",
        "embarques:gerenciar",
        "embalagens:ler",
        "embalagens:gerenciar",
        "documentos:ler",
        "documentos:gerenciar",
        "funcionarios:ler",
        "funcionarios:gerenciar",
    }
)

# --------------------------------------------------------------------------
# Permissoes de escopo FAZENDA (aplicadas sobre as fazendas vinculadas)
# --------------------------------------------------------------------------
PERMISSOES_FAZENDA: frozenset[str] = frozenset(
    {
        "fazendas:ler",
        "fazendas:gerenciar",
        "pomares:ler",
        "pomares:gerenciar",
        "lotes:ler",
        "lotes:gerenciar",
        "inspecoes:ler",
        "inspecoes:registrar",
        "inspecoes:atribuir",
        "inspecoes:gerenciar",
        "atribuicoes:ler",
        "atribuicoes:concluir",
    }
)

PERMISSOES_PLATAFORMA: frozenset[str] = PERMISSOES_ORGANIZACAO | PERMISSOES_FAZENDA

ESCOPO_PLATAFORMA = "PLATAFORMA"
ESCOPO_ORGANIZACAO = "ORGANIZACAO"
ESCOPO_FAZENDA = "FAZENDA"


@dataclass(frozen=True)
class DefinicaoPapel:
    """Definicao de um papel (codigo, nivel, escopo e permissoes)."""

    codigo: str
    nome: str
    nivel: int
    escopo: str
    descricao: str
    permissoes: frozenset[str]

    @property
    def eh_plataforma(self) -> bool:
        return self.escopo == ESCOPO_PLATAFORMA

    @property
    def eh_fazenda(self) -> bool:
        return self.escopo == ESCOPO_FAZENDA


# --------------------------------------------------------------------------
# Matriz papel -> permissoes
# --------------------------------------------------------------------------
PAPEIS: dict[str, DefinicaoPapel] = {
    "ADMIN_PLATAFORMA": DefinicaoPapel(
        codigo="ADMIN_PLATAFORMA",
        nome="Administrador da plataforma",
        nivel=1,
        escopo=ESCOPO_PLATAFORMA,
        descricao=(
            "Administracao global do SaaS: gerencia organizacoes clientes. "
            "Distinto do administrador de uma organizacao."
        ),
        permissoes=PERMISSOES_PLATAFORMA,
    ),
    "ADMIN_ORGANIZACAO": DefinicaoPapel(
        codigo="ADMIN_ORGANIZACAO",
        nome="Administrador da organizacao",
        nivel=2,
        escopo=ESCOPO_ORGANIZACAO,
        descricao=(
            "Gerencia usuarios, vinculos e recursos da propria organizacao. "
            "Nao acessa outras organizacoes nem pode se tornar admin da plataforma."
        ),
        permissoes=(PERMISSOES_ORGANIZACAO - {"organizacao:gerenciar"}) | PERMISSOES_FAZENDA,
    ),
    "GERENTE": DefinicaoPapel(
        codigo="GERENTE",
        nome="Gerente",
        nivel=2,
        escopo=ESCOPO_ORGANIZACAO,
        descricao=(
            "Gerencia as operacoes autorizadas da organizacao, inclusive usuarios "
            "e fazendas, sem poder conceder privilegios superiores aos proprios."
        ),
        permissoes=(PERMISSOES_ORGANIZACAO - {"organizacao:gerenciar"} - {"organizacao:ler"})
        | PERMISSOES_FAZENDA,
    ),
    "FUNCIONARIO": DefinicaoPapel(
        codigo="FUNCIONARIO",
        nome="Funcionario",
        nivel=2,
        escopo=ESCOPO_ORGANIZACAO,
        descricao=(
            "Acesso de leitura aos dados da organizacao. O acesso a producao "
            "(fazendas, pomares, lotes e inspecoes) depende de vinculos de fazenda."
        ),
        permissoes=frozenset(
            {
                "dashboard:ler",
                "organizacao:ler",
                "clientes:ler",
                "pedidos:ler",
                "pagamentos:ler",
                "embarques:ler",
                "embalagens:ler",
                "documentos:ler",
                "funcionarios:ler",
            }
        ),
    ),
    "GERENTE_FAZENDA": DefinicaoPapel(
        codigo="GERENTE_FAZENDA",
        nome="Gerente da fazenda",
        nivel=3,
        escopo=ESCOPO_FAZENDA,
        descricao="Gerencia a producao e as inspecoes das fazendas vinculadas.",
        permissoes=frozenset(
            {
                "fazendas:ler",
                "fazendas:gerenciar",
                "pomares:ler",
                "pomares:gerenciar",
                "lotes:ler",
                "lotes:gerenciar",
                "inspecoes:ler",
                "inspecoes:registrar",
                "inspecoes:atribuir",
                "inspecoes:gerenciar",
                "atribuicoes:ler",
            }
        ),
    ),
    "OPERADOR": DefinicaoPapel(
        codigo="OPERADOR",
        nome="Operador",
        nivel=3,
        escopo=ESCOPO_FAZENDA,
        descricao="Opera lotes e registra a producao das fazendas vinculadas.",
        permissoes=frozenset(
            {
                "fazendas:ler",
                "pomares:ler",
                "lotes:ler",
                "lotes:gerenciar",
                "inspecoes:ler",
                "atribuicoes:ler",
            }
        ),
    ),
    "INSPETOR": DefinicaoPapel(
        codigo="INSPETOR",
        nome="Inspetor",
        nivel=3,
        escopo=ESCOPO_FAZENDA,
        descricao=(
            "Inspetor (inclusive terceirizado): registra inspecoes das fazendas "
            "vinculadas e conclui as atribuicoes recebidas."
        ),
        permissoes=frozenset(
            {
                "fazendas:ler",
                "lotes:ler",
                "inspecoes:ler",
                "inspecoes:registrar",
                "atribuicoes:ler",
                "atribuicoes:concluir",
            }
        ),
    ),
}

#: Papeis que podem ser vinculados no nivel de organizacao.
PAPEIS_ORGANIZACAO: tuple[str, ...] = (
    "ADMIN_ORGANIZACAO",
    "GERENTE",
    "FUNCIONARIO",
)

#: Papeis que podem ser vinculados no nivel de fazenda.
PAPEIS_FAZENDA: tuple[str, ...] = (
    "GERENTE_FAZENDA",
    "OPERADOR",
    "INSPETOR",
)

#: Papeis de organizacao que enxergam **todas** as fazendas da organizacao.
PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS: frozenset[str] = frozenset({"ADMIN_ORGANIZACAO", "GERENTE"})


def permissoes_do_papel(codigo: str) -> frozenset[str]:
    """Permissoes do papel pelo codigo (conjunto vazio se desconhecido)."""
    definicao = PAPEIS.get(codigo)
    return definicao.permissoes if definicao else frozenset()


def definicao_papel(codigo: str) -> DefinicaoPapel | None:
    """Definicao completa do papel pelo codigo."""
    return PAPEIS.get(codigo)


def eh_papel_de_fazenda(codigo: str) -> bool:
    """Indica se o codigo corresponde a um papel de nivel fazenda."""
    definicao = PAPEIS.get(codigo)
    return definicao is not None and definicao.eh_fazenda
