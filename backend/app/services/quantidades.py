"""Consultas agregadas compartilhadas pelos servicos de dominio.

Centraliza os calculos que sustentam as invariantes do ciclo exportador
(quantidade embalada, quantidade disponivel, status de qualidade, quantidade
atendida). Isso evita que cada servico implemente a mesma regra com semantica
diferente.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app import db
from app.auth.escopo import filtro_organizacao
from app.models.associations import embarque_pedido, lote_embalagem
from app.models.enums import StatusPagamento
from app.models.inspecao_qualidade import InspecaoQualidade

STATUS_APROVADO = "APROVADO"
STATUS_REPROVADO = "REPROVADO"
STATUS_NAO_INSPECIONADO = "NAO_INSPECIONADO"


def pagamento_em_atraso(
    status: str,
    data_vencimento: date | None,
    *,
    hoje: date | None = None,
) -> bool:
    """Criterio canonico de atraso do pagamento.

    Um pagamento esta atrasado quando **nao foi quitado** (`PAGO`) e a data de
    vencimento ja passou. Esse e o unico criterio usado pela API, pelo
    dashboard e pelo serializer (evita contagens divergentes).
    """
    if status == StatusPagamento.PAGO.value:
        return False
    if data_vencimento is None:
        return False
    return data_vencimento < (hoje or date.today())


def dias_de_atraso(
    status: str,
    data_vencimento: date | None,
    *,
    hoje: date | None = None,
) -> int:
    """Dias de atraso do pagamento (0 quando nao ha atraso)."""
    if not pagamento_em_atraso(status, data_vencimento, hoje=hoje):
        return 0
    referencia = hoje or date.today()
    assert data_vencimento is not None  # garantido por `pagamento_em_atraso`
    return (referencia - data_vencimento).days


def ultima_inspecao(lote_id: str) -> InspecaoQualidade | None:
    """Inspecao mais recente de um lote (data de inspecao, desempate por id)."""
    return (
        db.session.execute(
            select(InspecaoQualidade)
            .where(InspecaoQualidade.lote_id == lote_id)
            .order_by(
                InspecaoQualidade.data_inspecao.desc(),
                InspecaoQualidade.created_at.desc(),
                InspecaoQualidade.id.desc(),
            )
        )
        .scalars()
        .first()
    )


def status_qualidade(lote_id: str) -> str:
    """Status derivado da ultima inspecao: APROVADO, REPROVADO ou NAO_INSPECIONADO."""
    inspecao = ultima_inspecao(lote_id)
    if inspecao is None:
        return STATUS_NAO_INSPECIONADO
    return inspecao.resultado.value


def lote_esta_aprovado(lote_id: str) -> bool:
    """Indica se o lote pode seguir para embalagem."""
    return status_qualidade(lote_id) == STATUS_APROVADO


def quantidade_embalada(lote_id: str) -> Decimal:
    """Quantidade (kg) do lote ja distribuida em embalagens."""
    total: Decimal = db.session.execute(
        select(func.coalesce(func.sum(lote_embalagem.c.quantidade_kg), 0)).where(
            lote_embalagem.c.lote_id == lote_id,
            filtro_organizacao(lote_embalagem.c.organizacao_id),
        )
    ).scalar_one()
    return Decimal(str(total or 0))


def quantidade_disponivel(lote_id: str, quantidade_total: Decimal | float | None = None) -> Decimal:
    """Quantidade (kg) do lote ainda disponivel para embalagem."""
    if quantidade_total is None:
        from app.auth.escopo import buscar_escopado
        from app.models.lote_colheita import LoteColheita

        lote = buscar_escopado(LoteColheita, lote_id)
        if lote is None:
            return Decimal("0")
        quantidade_total = Decimal(str(lote.quantidade_kg or 0))
    disponivel = Decimal(str(quantidade_total)) - quantidade_embalada(lote_id)
    return disponivel if disponivel > 0 else Decimal("0")


def peso_total_embalagem(embalagem_id: str) -> Decimal:
    """Soma das quantidades (kg) dos lotes que compoem a embalagem."""
    total: Decimal = db.session.execute(
        select(func.coalesce(func.sum(lote_embalagem.c.quantidade_kg), 0)).where(
            lote_embalagem.c.embalagem_id == embalagem_id,
            filtro_organizacao(lote_embalagem.c.organizacao_id),
        )
    ).scalar_one()
    return Decimal(str(total or 0))


def peso_total_embarque(embarque_id: str) -> Decimal:
    """Peso total (kg) das embalagens do embarque."""
    from app.models.embalagem import Embalagem

    total: Decimal = db.session.execute(
        select(func.coalesce(func.sum(Embalagem.peso_total_kg), 0)).where(
            Embalagem.embarque_id == embarque_id,
            filtro_organizacao(Embalagem.organizacao_id),
        )
    ).scalar_one()
    return Decimal(str(total or 0))


def quantidade_atendida_embarque(embarque_id: str) -> Decimal:
    """Soma das quantidades (kg) atendidas do embarque para os pedidos."""
    total: Decimal = db.session.execute(
        select(func.coalesce(func.sum(embarque_pedido.c.quantidade_atendida_kg), 0)).where(
            embarque_pedido.c.embarque_id == embarque_id,
            filtro_organizacao(embarque_pedido.c.organizacao_id),
        )
    ).scalar_one()
    return Decimal(str(total or 0))


def quantidade_atendida_pedido(pedido_id: str) -> Decimal:
    """Soma das quantidades (kg) do pedido já atendidas por embarques."""
    total: Decimal = db.session.execute(
        select(func.coalesce(func.sum(embarque_pedido.c.quantidade_atendida_kg), 0)).where(
            embarque_pedido.c.pedido_id == pedido_id,
            filtro_organizacao(embarque_pedido.c.organizacao_id),
        )
    ).scalar_one()
    return Decimal(str(total or 0))
