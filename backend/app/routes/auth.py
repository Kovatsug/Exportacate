"""Rotas de autenticacao.

- `POST /api/auth/login` -> emite a sessao e devolve o token **uma unica vez**;
- `POST /api/auth/logout` -> revoga a sessao corrente;
- `GET  /api/auth/me`    -> dados do usuario, permissoes e organizacao ativa;
- `POST /api/auth/senha` -> troca de senha (exige a senha atual);
- `POST /api/auth/recuperar-senha` -> emite token de recuperacao;
- `POST /api/auth/redefinir-senha` -> redefine a senha pelo token.

O token **nao** e devolvido por nenhum endpoint apos o login: o frontend o
guarda em cookie `HttpOnly` (BFF) e o encaminha no cabecalho `Authorization`.
"""

from __future__ import annotations

from flask import Blueprint, request

from app.auth.decorators import autenticado, contexto_serializavel, exigir_autenticacao
from app.auth.http import COOKIE_SESSAO, extrair_token
from app.exceptions import ValidationError
from app.routes.helpers import criado, json_body, ok
from app.services.auth_service import AuthService

bp = Blueprint("auth", __name__, url_prefix="/auth")


def _dados_login() -> tuple[str, str]:
    """Valida e normaliza `email`/`senha` do corpo da requisicao."""
    dados = json_body()
    email = str(dados.get("email") or "").strip().lower()
    senha = str(dados.get("senha") or "")
    if not email:
        raise ValidationError("Campo 'email' e obrigatorio.", details={"email": "Obrigatorio."})
    if not senha:
        raise ValidationError("Campo 'senha' e obrigatorio.", details={"senha": "Obrigatorio."})
    return email, senha


@bp.post("/login")
def login():
    """Autentica o usuario e devolve o token da sessao."""
    email, senha = _dados_login()
    usuario, token = AuthService.login(
        email,
        senha,
        ip=request.remote_addr,
        user_agent=request.headers.get("User-Agent"),
    )
    return criado(
        {
            "token": token,
            "usuario": AuthService.resumo_sessao(usuario),
            "cookie": COOKIE_SESSAO,
        }
    )


@bp.post("/logout")
def logout():
    """Revoga a sessao corrente."""
    revogado = AuthService.logout(extrair_token())
    return ok({"revogada": revogado})


@bp.get("/me")
@autenticado
def me():
    """Dados do usuario autenticado e do seu contexto de acesso."""
    contexto = exigir_autenticacao()
    return ok(contexto_serializavel(contexto))


@bp.post("/senha")
@autenticado
def trocar_senha():
    """Troca a senha do usuario autenticado."""
    contexto = exigir_autenticacao()
    dados = json_body()
    senha_atual = str(dados.get("senha_atual") or "")
    nova_senha = str(dados.get("nova_senha") or "")
    if not senha_atual:
        raise ValidationError(
            "Campo 'senha_atual' e obrigatorio.", details={"senha_atual": "Obrigatorio."}
        )
    if not nova_senha:
        raise ValidationError(
            "Campo 'nova_senha' e obrigatorio.", details={"nova_senha": "Obrigatorio."}
        )
    AuthService.trocar_senha(
        contexto.usuario,
        senha_atual,
        nova_senha,
        sessao_atual=extrair_token(),
    )
    return ok({"mensagem": "Senha alterada. Entre novamente com a nova senha."})


@bp.post("/recuperar-senha")
def recuperar_senha():
    """Solicita a recuperacao de senha.

    A resposta e **sempre** igual, exista o e-mail ou nao: assim a API nao
    permite enumerar contas.
    """
    dados = json_body()
    email = str(dados.get("email") or "").strip().lower()
    if not email:
        raise ValidationError("Campo 'email' e obrigatorio.", details={"email": "Obrigatorio."})
    token = AuthService.solicitar_recuperacao(email)
    # Em producao o token seria enviado por e-mail; a API nunca o devolve.
    return ok(
        {
            "mensagem": "Se o e-mail estiver cadastrado, enviaremos as instrucoes de recuperacao.",
            "token": token if token and _expor_token_recuperacao() else None,
        }
    )


@bp.post("/redefinir-senha")
def redefinir_senha():
    """Redefine a senha a partir de um token de recuperacao."""
    dados = json_body()
    token = str(dados.get("token") or "")
    nova_senha = str(dados.get("nova_senha") or "")
    if not token:
        raise ValidationError("Campo 'token' e obrigatorio.", details={"token": "Obrigatorio."})
    if not nova_senha:
        raise ValidationError(
            "Campo 'nova_senha' e obrigatorio.", details={"nova_senha": "Obrigatorio."}
        )
    usuario = AuthService.redefinir_senha(token, nova_senha)
    return ok({"mensagem": "Senha redefinida.", "usuario": AuthService.resumo_sessao(usuario)})


def _expor_token_recuperacao() -> bool:
    """Indica se o token de recuperacao pode ser devolvido na resposta.

    Por padrao **nao**: em producao o token seria enviado por e-mail. A
    exposicao existe apenas para desenvolvimento e testes automatizados
    (flag `EXPOR_TOKEN_RECUPERACAO`).
    """
    from flask import current_app

    return bool(current_app.config.get("EXPOR_TOKEN_RECUPERACAO", False))
