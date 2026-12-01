"""Servico de autenticacao: login, logout, sessao e troca de senha.

Regras de negocio:

- a senha e verificada com `werkzeug.security` (scrypt) e **nunca** e
  registrada em log nem devolvida pela API;
- o login so e concluido quando a conta esta **ativa**;
- cada login bem-sucedido emite uma **sessao** com token opaco (o banco
  guarda apenas o hash SHA-256 do token);
- a troca de senha exige a senha atual, valida a nova senha e **revoga**
  as outras sessoes do usuario;
- a recuperacao de senha nao revela se o e-mail existe (sempre responde o
  mesmo) e emite um token de uso unico, com validade limitada.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from app import db
from app.auth.senhas import gerar_hash_senha, gerar_token, hash_token, verificar_senha
from app.auth.sessoes import (
    criar_sessao,
    revogar_sessao,
    revogar_sessoes_do_usuario,
    sessao_por_token,
    tocar_sessao,
)
from app.exceptions import AuthenticationError, ValidationError
from app.models import Usuario, UsuarioOrganizacao

#: Validade do token de recuperacao de senha.
VALIDADE_TOKEN_RECUPERACAO_HORAS = 2

#: Senha minima exigida na criacao/troca de senha.
TAMANHO_MINIMO_SENHA = 8


def _agora() -> datetime:
    return datetime.now(UTC)


def validar_forca_senha(senha: str, *, campo: str = "senha") -> None:
    """Valida a politica minima de senha (8 caracteres, nao trivial)."""
    if len(senha) < TAMANHO_MINIMO_SENHA:
        raise ValidationError(
            f"Campo '{campo}' deve ter ao menos {TAMANHO_MINIMO_SENHA} caracteres.",
            details={campo: f"Minimo de {TAMANHO_MINIMO_SENHA} caracteres."},
        )
    if senha.lower() in {"12345678", "password", "senha123", "exportacate"}:
        raise ValidationError(
            f"Campo '{campo}' e muito previsivel.",
            details={campo: "Escolha uma senha mais dificil de adivinhar."},
        )


def _usuario_por_email(email: str) -> Usuario | None:
    """Usuario pelo e-mail (comparacao sem distincao de caixa).

    O `UNIQUE` de `usuario.email` e case-sensitive no PostgreSQL: comparar
    com `lower()` evita que `Ana@x.com` e `ana@x.com` sejam contas distintas
    (e que uma senha redefinida deixe de valer para a outra grafia).
    """
    consulta = select(Usuario).where(func.lower(Usuario.email) == email.strip().lower())
    return db.session.execute(consulta).scalars().first()


def _organizacao_padrao(usuario: Usuario) -> str | None:
    """Organizacao ativa apos o login (primeira vinculo do usuario)."""
    vinculo = db.session.execute(
        select(UsuarioOrganizacao)
        .where(
            UsuarioOrganizacao.usuario_id == usuario.id,
            UsuarioOrganizacao.ativo.is_(True),
        )
        .order_by(UsuarioOrganizacao.created_at)
        .limit(1)
    ).scalar_one_or_none()
    return vinculo.organizacao_id if vinculo is not None else None


class AuthService:
    """Regras de negocio de autenticacao."""

    # ------------------------------------------------------------------
    # Login / logout
    # ------------------------------------------------------------------
    @classmethod
    def login(
        cls,
        email: str,
        senha: str,
        *,
        ip: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[Usuario, str]:
        """Autentica o usuario e devolve `(usuario, token)`.

        Levanta `AuthenticationError` para credenciais invalidas ou conta
        inativa — a mesma mensagem nos dois casos, para nao permitir
        enumeracao de contas.
        """
        usuario = _usuario_por_email(email)
        if usuario is None or not usuario.ativo:
            # Calcula um hash descartavel para manter o tempo de resposta
            # parecido com o caso de senha errada (evita enumeracao).
            verificar_senha(senha, gerar_hash_senha("senha-inexistente"))
            raise AuthenticationError("E-mail ou senha invalidos.")

        if not verificar_senha(senha, usuario.senha_hash):
            raise AuthenticationError("E-mail ou senha invalidos.")

        organizacao_id = _organizacao_padrao(usuario)
        _sessao, token = criar_sessao(
            usuario,
            organizacao_ativa_id=organizacao_id,
            ip=ip,
            user_agent=user_agent,
        )
        usuario.ultimo_login_em = _agora()
        db.session.commit()
        return usuario, token

    @classmethod
    def logout(cls, token: str | None) -> bool:
        """Revoga a sessao do token informado (`True` se havia sessao)."""
        if not token:
            return False
        sessao = sessao_por_token(token)
        if sessao is None:
            return False
        revogar_sessao(sessao)
        return True

    @classmethod
    def renovar(cls, token: str) -> bool:
        """Renova a validade da sessao (atividade)."""
        sessao = sessao_por_token(token)
        if sessao is None:
            return False
        tocar_sessao(sessao)
        return True

    @classmethod
    def trocar_senha(
        cls,
        usuario: Usuario,
        senha_atual: str,
        nova_senha: str,
        *,
        sessao_atual: str | None = None,
    ) -> None:
        """Troca a senha do usuario e revoga as outras sessoes."""
        if not verificar_senha(senha_atual, usuario.senha_hash):
            raise AuthenticationError("Senha atual incorreta.")
        validar_forca_senha(nova_senha, campo="nova_senha")
        if senha_atual == nova_senha:
            raise ValidationError(
                "A nova senha deve ser diferente da senha atual.",
                details={"nova_senha": "Escolha uma senha diferente."},
            )

        usuario.senha_hash = gerar_hash_senha(nova_senha)
        usuario.senha_alterada_em = _agora()
        usuario.deve_trocar_senha = False

        # Revoga as sessoes do usuario (a atual tambem: o frontend recebe um
        # novo token no login seguinte). A revogacao faz parte da **mesma**
        # transacao da troca de senha.
        revogar_sessoes_do_usuario(usuario.id)
        db.session.commit()

    # ------------------------------------------------------------------
    # Recuperacao de senha
    # ------------------------------------------------------------------
    @classmethod
    def solicitar_recuperacao(cls, email: str) -> str | None:
        """Emite um token de recuperacao; devolve `None` se o e-mail nao existe.

        A resposta da API e sempre a mesma: o chamador **nao** deve revelar
        se o e-mail esta cadastrado.
        """
        usuario = _usuario_por_email(email)
        if usuario is None or not usuario.ativo:
            return None
        token = gerar_token()
        usuario.token_recuperacao_hash = hash_token(token)
        usuario.token_recuperacao_expira_em = _agora() + timedelta(
            hours=VALIDADE_TOKEN_RECUPERACAO_HORAS
        )
        db.session.commit()
        return token

    @classmethod
    def redefinir_senha(cls, token: str, nova_senha: str) -> Usuario:
        """Redefine a senha a partir de um token de recuperacao valido."""
        if not token:
            raise AuthenticationError("Token de recuperacao invalido.")
        consulta = select(Usuario).where(Usuario.token_recuperacao_hash == hash_token(token))
        usuario = db.session.execute(consulta).scalar_one_or_none()
        if usuario is None:
            raise AuthenticationError("Token de recuperacao invalido.")
        expira_em = usuario.token_recuperacao_expira_em
        if expira_em is None:
            raise AuthenticationError("Token de recuperacao invalido.")
        if expira_em.tzinfo is None:
            expira_em = expira_em.replace(tzinfo=UTC)
        if expira_em <= _agora():
            raise AuthenticationError("Token de recuperacao expirado.")

        validar_forca_senha(nova_senha, campo="nova_senha")
        usuario.senha_hash = gerar_hash_senha(nova_senha)
        usuario.senha_alterada_em = _agora()
        usuario.deve_trocar_senha = False
        usuario.token_recuperacao_hash = None
        usuario.token_recuperacao_expira_em = None
        # Mesma transacao: a senha nova e a revogacao das sessoes antigas
        # sao confirmadas (ou desfeitas) juntas.
        revogar_sessoes_do_usuario(usuario.id)
        db.session.commit()
        return usuario

    # ------------------------------------------------------------------
    # consultas auxiliares
    # ------------------------------------------------------------------
    @classmethod
    def usuario_por_email(cls, email: str) -> Usuario | None:
        """Usuario pelo e-mail (sem sessao)."""
        return _usuario_por_email(email)

    @classmethod
    def criar_usuario(
        cls,
        *,
        nome: str,
        email: str,
        senha: str,
        ativo: bool = True,
        deve_trocar_senha: bool = False,
    ) -> Usuario:
        """Cria um usuario (usado pelo CLI de bootstrap e pelos servicos)."""
        email_normalizado = email.strip().lower()
        if _usuario_por_email(email_normalizado) is not None:
            raise ValidationError(
                "Ja existe um usuario com esse e-mail.",
                details={"email": "E-mail ja cadastrado."},
            )
        validar_forca_senha(senha)
        usuario = Usuario(
            nome=nome.strip(),
            email=email_normalizado,
            senha_hash=gerar_hash_senha(senha),
            ativo=ativo,
            deve_trocar_senha=deve_trocar_senha,
            senha_alterada_em=_agora(),
        )
        db.session.add(usuario)
        db.session.commit()
        return usuario

    @classmethod
    def definir_senha(cls, usuario: Usuario, senha: str, *, deve_trocar: bool = True) -> None:
        """Define (ou redefine) a senha de um usuario."""
        validar_forca_senha(senha)
        usuario.senha_hash = gerar_hash_senha(senha)
        usuario.senha_alterada_em = _agora()
        usuario.deve_trocar_senha = deve_trocar
        db.session.commit()

    @classmethod
    def resumo_sessao(cls, usuario: Usuario) -> dict[str, Any]:
        """Dados publicos do usuario autenticado."""
        return {
            "id": usuario.id,
            "nome": usuario.nome,
            "email": usuario.email,
            "ativo": usuario.ativo,
            "deve_trocar_senha": usuario.deve_trocar_senha,
            "ultimo_login_em": (
                usuario.ultimo_login_em.isoformat() if usuario.ultimo_login_em else None
            ),
        }
