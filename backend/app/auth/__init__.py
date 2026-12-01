"""Nucleo de autenticacao e autorizacao do Exportacate.

Modulos:
- `permissions`: catalogo de permissoes e matriz papel -> permissoes (RBAC).
- `senhas`: hash/verificacao de senha e de tokens opacos.
- `sessoes`: emissao, validacao e revogacao de sessoes.
- `contexto`: contexto de acesso da requisicao (usuario, organizacao, permissoes).
- `escopo`: filtros de organizacao e de fazenda aplicados nas consultas.
- `decorators`: decorators de rota (`autenticado`, `requer_permissao`).
"""

from .contexto import ContextoAcesso, contexto_atual, definir_contexto, limpar_contexto
from .decorators import (
    autenticado,
    contexto_serializavel,
    exigir_autenticacao,
    requer_permissao,
)
from .http import carregar_contexto
from .permissions import (
    PAPEIS,
    PERMISSOES_FAZENDA,
    PERMISSOES_ORGANIZACAO,
    DefinicaoPapel,
    permissoes_do_papel,
)
from .senhas import gerar_hash_senha, hash_token, verificar_senha

__all__ = [
    "ContextoAcesso",
    "DefinicaoPapel",
    "PAPEIS",
    "PERMISSOES_FAZENDA",
    "PERMISSOES_ORGANIZACAO",
    "autenticado",
    "carregar_contexto",
    "contexto_atual",
    "contexto_serializavel",
    "definir_contexto",
    "exigir_autenticacao",
    "gerar_hash_senha",
    "hash_token",
    "limpar_contexto",
    "permissoes_do_papel",
    "requer_permissao",
    "verificar_senha",
]
