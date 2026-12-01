"""Hash de senhas e de tokens opacos.

- Senhas: `werkzeug.security` (scrypt por padrao), com salt aleatorio por
  senha. A senha em claro **nunca** e persistida nem registrada em log.
- Tokens de sessao e de recuperacao: SHA-256. Um token e aleatorio (32 bytes),
  portanto o hash e suficiente para comparar sem depender de senha lenta; o banco
  nunca guarda o token em claro.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from werkzeug.security import check_password_hash, generate_password_hash

#: Tamanho (em bytes) do token opaco de sessao.
TAMANHO_TOKEN = 32


def gerar_hash_senha(senha: str) -> str:
    """Gera o hash seguro de uma senha (scrypt + salt)."""
    return generate_password_hash(senha)


def verificar_senha(senha: str, senha_hash: str) -> bool:
    """Compara a senha informada com o hash armazenado (tempo constante)."""
    if not senha or not senha_hash:
        return False
    try:
        return check_password_hash(senha_hash, senha)
    except (ValueError, TypeError):
        return False


def gerar_token() -> str:
    """Gera um token opaco aleatorio (URL-safe)."""
    return secrets.token_urlsafe(TAMANHO_TOKEN)


def hash_token(token: str) -> str:
    """Hash SHA-256 (hexadecimal) de um token opaco."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_conferem(token: str, token_hash: str) -> bool:
    """Compara um token com o hash armazenado, em tempo constante."""
    if not token or not token_hash:
        return False
    return hmac.compare_digest(hash_token(token), token_hash)
