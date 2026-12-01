"""Emissao, validacao e revogacao de sessoes.

A sessao e identificada por um token **opaco** (aleatorio, 32 bytes). No banco
guarda-se apenas o hash SHA-256 do token, o que permite revogacao imediata
(logout, desativacao do usuario, troca de senha) — ao contrario de um JWT
autocontido, que so pode ser invalidado por expiracao ou lista de revogacao.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app import db
from app.auth.senhas import gerar_token, hash_token
from app.models import Sessao, Usuario

#: Duracao da sessao a partir da emissao (renovavel por atividade).
DURACAO_SESSAO_HORAS = 12

#: Duracao maxima absoluta de uma sessao, mesmo com atividade continua.
DURACAO_MAXIMA_SESSAO_HORAS = 24 * 7


def _agora() -> datetime:
    return datetime.now(UTC)


def criar_sessao(
    usuario: Usuario,
    *,
    organizacao_ativa_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[Sessao, str]:
    """Cria uma sessao e devolve `(sessao, token)`.

    O token em claro e devolvido **uma unica vez** (e apenas para ir ao
    cliente); o banco guarda somente o hash.
    """
    agora = _agora()
    token = gerar_token()
    sessao = Sessao(
        usuario_id=usuario.id,
        token_hash=hash_token(token),
        organizacao_ativa_id=organizacao_ativa_id,
        expira_em=agora + timedelta(hours=DURACAO_SESSAO_HORAS),
        ultimo_uso_em=agora,
        ip=(ip or None) and ip[:45],
        user_agent=(user_agent or None) and user_agent[:255],
    )
    db.session.add(sessao)
    db.session.commit()
    return sessao, token


def sessao_por_token(token: str) -> Sessao | None:
    """Busca a sessao ativa correspondente a um token em claro."""
    if not token:
        return None
    consulta = select(Sessao).where(Sessao.token_hash == hash_token(token))
    sessao = db.session.execute(consulta).scalar_one_or_none()
    if sessao is None:
        return None
    if sessao.revogada_em is not None:
        return None
    agora = _agora()
    expira_em = sessao.expira_em
    if expira_em.tzinfo is None:
        expira_em = expira_em.replace(tzinfo=UTC)
    if expira_em <= agora:
        return None
    return sessao


def tocar_sessao(sessao: Sessao) -> None:
    """Registra a atividade e renova a validade da sessao."""
    agora = _agora()
    sessao.ultimo_uso_em = agora
    sessao.expira_em = agora + timedelta(hours=DURACAO_SESSAO_HORAS)
    db.session.commit()


def revogar_sessao(sessao: Sessao) -> None:
    """Revoga uma sessao especifica (logout)."""
    if sessao.revogada_em is None:
        sessao.revogada_em = _agora()
        db.session.commit()


def revogar_sessoes_do_usuario(
    usuario_id: str,
    *,
    exceto: Sessao | None = None,
) -> int:
    """Revoga sessoes de um usuario (troca de senha, desativacao).

    A revogacao e **global** (todas as sessoes do usuario): a senha e uma
    credencial global e uma sessao nao esta presa a um tenant. A
    desativacao **por organizacao** nao usa esta funcao — o acesso a
    organizacao desativada e bloqueado pela revalidacao do vinculo, a cada
    requisicao, e as sessoes do usuario continuam valendo nas demais
    organizacoes em que ele participa.

    A revogacao **nao** confirma a transacao: quem chama e responsavel pelo
    `commit()`. Sem isso, a operacao seria dividida em duas transacoes (a
    senha trocada era confirmada antes de as sessoes serem revogadas) e uma
    falha na revogacao deixaria as sessoes antigas valendo.
    """
    criterios = [
        Sessao.usuario_id == usuario_id,
        Sessao.revogada_em.is_(None),
    ]
    sessoes = db.session.execute(select(Sessao).where(*criterios)).scalars().all()
    agora = _agora()
    total = 0
    for sessao in sessoes:
        if exceto is not None and sessao.id == exceto.id:
            continue
        sessao.revogada_em = agora
        total += 1
    return total
