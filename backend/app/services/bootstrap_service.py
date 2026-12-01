"""Bootstrap seguro dos primeiros acessos (administradores).

Este servico implementa a criacao dos **primeiros** administradores do
Exportacate, sem senha padrao no repositorio:

- o administrador da **plataforma** (`ADMIN_PLATAFORMA`) e criado apenas por
  esta via (CLI). Nao existe rota HTTP que crie esse vinculo: e o que impede
  que um administrador de organizacao se autoelevasse;
- o administrador de **organizacao** (`ADMIN_ORGANIZACAO`) tambem pode ser
  criado por aqui, o que resolve o caso do primeiro acesso de um cliente.

Regras:

- a senha e **sempre** informada pelo operador (digitada com confirmacao) ou
  **gerada aleatoriamente**; nunca existe um valor padrao no codigo;
- a senha gerada e exibida **uma unica vez** e nunca e persistida em claro;
- o catalogo de papeis e sincronizado antes de qualquer vinculo, para que o
  RBAC funcione mesmo em um banco recem-migrado;
- nenhuma operacao e destrutiva: o servico apenas cria registros.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from dataclasses import dataclass

from sqlalchemy import select

from app import db
from app.auth.permissions import PAPEIS_ORGANIZACAO
from app.exceptions import ConflictError, NotFoundError, ValidationError
from app.models import Organizacao, Papel, Usuario, UsuarioOrganizacao, UsuarioPlataforma

#: Conjunto de caracteres usados na senha aleatoria.
_ALFABETO = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789!@#$%&*"

#: Tamanho da senha aleatoria gerada pela CLI.
TAMANHO_SENHA_ALEATORIA = 20


@dataclass(frozen=True)
class ResultadoBootstrap:
    """Resultado de uma operacao de bootstrap.

    Atributos:
        usuario: Usuario criado (ou ja existente).
        organizacao: Organizacao involveda (apenas no escopo de organizacao).
        papel: Codigo do papel concedido.
        senha_gerada: Senha aleatoria gerada pela operacao, quando aplicavel.
            O valor e exibido **uma unica vez** ao operador.
        criado: `True` quando o usuario foi criado agora; `False` quando o
            vinculo ja existia (operacao idempotente).
    """

    usuario: Usuario
    organizacao: Organizacao | None
    papel: str
    senha_gerada: str | None = None
    criado: bool = True


def gerar_senha_aleatoria(tamanho: int = TAMANHO_SENHA_ALEATORIA) -> str:
    """Gera uma senha forte e aleatoria (sem caracteres ambiguos)."""
    if tamanho < 12:
        raise ValidationError("A senha gerada deve ter ao menos 12 caracteres.")
    return "".join(secrets.choice(_ALFABETO) for _ in range(tamanho))


def normalizar_slug(nome: str) -> str:
    """Converte um nome em um `slug` (minusculo, sem acentos, com hifens)."""
    base = unicodedata.normalize("NFKD", nome.strip().lower())
    base = "".join(caractere for caractere in base if not unicodedata.combining(caractere))
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    if not base:
        raise ValidationError(
            "Nao foi possivel gerar o slug da organizacao a partir do nome informado.",
            details={"nome": "Use um nome com letras ou numeros."},
        )
    return base[:60]


def sincronizar_papeis() -> int:
    """Garante que o catalogo de papeis do RBAC exista no banco.

    Idempotente: roda sem efeito quando o catalogo ja esta completo.
    """
    from app.services.usuario_service import UsuarioService

    return UsuarioService.sincronizar_catalogo_papeis()


def _papel(codigo: str) -> Papel:
    """Papel ativo do catalogo pelo codigo."""
    papel = db.session.execute(
        select(Papel).where(Papel.codigo == codigo, Papel.ativo.is_(True))
    ).scalar_one_or_none()
    if papel is None:
        raise NotFoundError(
            f"Papel '{codigo}' nao encontrado no catalogo. "
            "Execute a sincronizacao do catalogo de papeis."
        )
    return papel


def _usuario_por_email(email: str) -> Usuario | None:
    return db.session.execute(
        select(Usuario).where(Usuario.email == email.strip().lower())
    ).scalar_one_or_none()


def _criar_usuario(nome: str, email: str, senha: str, *, deve_trocar_senha: bool) -> Usuario:
    """Cria a conta de acesso (reusa `AuthService` para validar a senha)."""
    from app.services.auth_service import AuthService

    nome_limpo = nome.strip()
    if not nome_limpo:
        raise ValidationError("Campo 'nome' e obrigatorio.", details={"nome": "Obrigatorio."})
    return AuthService.criar_usuario(
        nome=nome_limpo,
        email=email,
        senha=senha,
        ativo=True,
        deve_trocar_senha=deve_trocar_senha,
    )


def buscar_organizacao(referencia: str) -> Organizacao:
    """Localiza uma organizacao pelo `slug` ou pelo `id`."""
    referencia = referencia.strip()
    if not referencia:
        raise ValidationError(
            "Informe a organizacao (slug ou id).", details={"organizacao": "Obrigatorio."}
        )
    organizacao = db.session.execute(
        select(Organizacao).where(Organizacao.slug == referencia)
    ).scalar_one_or_none()
    if organizacao is None:
        organizacao = db.session.execute(
            select(Organizacao).where(Organizacao.id == referencia)
        ).scalar_one_or_none()
    if organizacao is None:
        raise NotFoundError(
            f"Organizacao '{referencia}' nao encontrada.",
            details={"organizacao": "Use o slug ou o id de uma organizacao existente."},
        )
    return organizacao


def criar_organizacao(
    nome: str,
    *,
    slug: str | None = None,
    documento: str | None = None,
) -> Organizacao:
    """Cria uma organizacao (tenant) com `slug` unico."""
    nome_limpo = nome.strip()
    if not nome_limpo:
        raise ValidationError("Campo 'nome' e obrigatorio.", details={"nome": "Obrigatorio."})

    slug_base = (slug or normalizar_slug(nome_limpo)).strip().lower()
    if db.session.execute(
        select(Organizacao).where(Organizacao.slug == slug_base)
    ).scalar_one_or_none():
        raise ConflictError(
            f"Ja existe uma organizacao com o slug '{slug_base}'.",
            details={"slug": "Escolha outro slug."},
        )

    organizacao = Organizacao(
        nome=nome_limpo,
        slug=slug_base,
        documento=(documento or None),
        ativo=True,
    )
    db.session.add(organizacao)
    db.session.commit()
    return organizacao


def criar_admin_plataforma(
    nome: str,
    email: str,
    senha: str,
    *,
    deve_trocar_senha: bool = True,
) -> ResultadoBootstrap:
    """Cria (ou reaproveita) o administrador da **plataforma**.

    O vinculo de plataforma e separado do vinculo de organizacao: nenhum
    usuario da API consegue se tornar administrador global.
    """
    sincronizar_papeis()
    papel = _papel("ADMIN_PLATAFORMA")

    usuario = _usuario_por_email(email)
    if usuario is None:
        usuario = _criar_usuario(nome, email, senha, deve_trocar_senha=deve_trocar_senha)
        criado = True
    else:
        criado = False

    vinculo = db.session.execute(
        select(UsuarioPlataforma).where(UsuarioPlataforma.usuario_id == usuario.id)
    ).scalar_one_or_none()
    if vinculo is None:
        db.session.add(
            UsuarioPlataforma(
                usuario_id=usuario.id,
                papel_id=papel.id,
                ativo=True,
            )
        )
        db.session.commit()
    else:
        vinculo.papel_id = papel.id
        vinculo.ativo = True
        db.session.commit()

    return ResultadoBootstrap(
        usuario=usuario,
        organizacao=None,
        papel="ADMIN_PLATAFORMA",
        criado=criado,
    )


def criar_admin_organizacao(
    nome: str,
    email: str,
    senha: str,
    organizacao: str,
    *,
    deve_trocar_senha: bool = True,
) -> ResultadoBootstrap:
    """Cria (ou reaproveita) o administrador de uma organizacao existente."""
    return criar_usuario_organizacao(
        nome,
        email,
        senha,
        organizacao,
        papel="ADMIN_ORGANIZACAO",
        deve_trocar_senha=deve_trocar_senha,
    )


def criar_usuario_organizacao(
    nome: str,
    email: str,
    senha: str,
    organizacao: str,
    *,
    papel: str = "ADMIN_ORGANIZACAO",
    deve_trocar_senha: bool = True,
) -> ResultadoBootstrap:
    """Cria (ou reaproveita) um usuario vinculado a uma organizacao."""
    if papel not in PAPEIS_ORGANIZACAO:
        raise ValidationError(
            f"Papel '{papel}' invalido para vinculo de organizacao.",
            details={"papel": f"Use um de: {', '.join(PAPEIS_ORGANIZACAO)}."},
        )

    sincronizar_papeis()
    papel_registro = _papel(papel)
    organizacao_registro = buscar_organizacao(organizacao)

    usuario = _usuario_por_email(email)
    if usuario is None:
        usuario = _criar_usuario(nome, email, senha, deve_trocar_senha=deve_trocar_senha)
        criado = True
    else:
        criado = False

    vinculo = db.session.execute(
        select(UsuarioOrganizacao).where(
            UsuarioOrganizacao.usuario_id == usuario.id,
            UsuarioOrganizacao.organizacao_id == organizacao_registro.id,
        )
    ).scalar_one_or_none()
    if vinculo is None:
        db.session.add(
            UsuarioOrganizacao(
                usuario_id=usuario.id,
                organizacao_id=organizacao_registro.id,
                papel_id=papel_registro.id,
                ativo=True,
            )
        )
        db.session.commit()
    else:
        vinculo.papel_id = papel_registro.id
        vinculo.ativo = True
        db.session.commit()

    return ResultadoBootstrap(
        usuario=usuario,
        organizacao=organizacao_registro,
        papel=papel,
        criado=criado,
    )


def listar_organizacoes() -> list[dict[str, object]]:
    """Lista simples das organizacoes (slug, id e nome)."""
    organizacoes = (
        db.session.execute(select(Organizacao).order_by(Organizacao.nome)).scalars().all()
    )
    return [
        {
            "id": organizacao.id,
            "nome": organizacao.nome,
            "slug": organizacao.slug,
            "ativo": organizacao.ativo,
        }
        for organizacao in organizacoes
    ]
