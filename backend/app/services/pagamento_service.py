"""Servico de Pagamento (financeiro)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select

from app import db
from app.auth.escopo import buscar_escopado, filtro_organizacao
from app.exceptions import BusinessRuleError, ConflictError, NotFoundError, ValidationError
from app.models import Pagamento, Pedido
from app.models.enums import StatusPagamento
from app.schemas.validation import get_date, get_decimal, get_enum, get_str, reject_unknown
from app.serializers import serialize_pagamento
from app.services.base import BaseService
from app.services.quantidades import dias_de_atraso, pagamento_em_atraso
from app.utils.query import apply_sort, paginate

CAMPOS = {
    "pedido_id",
    "valor",
    "data_pagamento",
    "data_vencimento",
    "status",
    "forma_pagamento",
    "observacoes",
}

ORDENACAO = {
    "data_vencimento": Pagamento.data_vencimento,
    "valor": Pagamento.valor,
    "status": Pagamento.status,
    "created_at": Pagamento.created_at,
}

TRANSICOES: dict[StatusPagamento, set[StatusPagamento]] = {
    StatusPagamento.PENDENTE: {StatusPagamento.PAGO, StatusPagamento.ATRASADO},
    StatusPagamento.ATRASADO: {StatusPagamento.PAGO},
    StatusPagamento.PAGO: set(),
}


def valor_total_pedido(pedido: Pedido) -> Decimal:
    """Valor total do pedido (quantidade x preco)."""
    return Decimal(str(pedido.quantidade_solicitada_kg)) * Decimal(
        str(pedido.preco_acordado_por_kg)
    )


class PagamentoService(BaseService):
    """Regras de negocio do pagamento."""

    model = Pagamento

    #: Pagamentos sao dados de escopo organizacao.
    escopo_fazenda = False

    @classmethod
    def _pedidos(cls) -> dict[str, Pedido]:
        return {
            pedido.id: pedido
            for pedido in db.session.execute(
                select(Pedido).where(filtro_organizacao(Pedido.organizacao_id))
            ).scalars()
        }

    @classmethod
    def _serializar(cls, pagamento: Pagamento, pedidos: dict[str, Pedido]) -> dict[str, Any]:
        pedido = pedidos.get(pagamento.pedido_id)
        hoje = date.today()
        atrasado = pagamento_em_atraso(pagamento.status.value, pagamento.data_vencimento, hoje=hoje)
        dias_atraso = dias_de_atraso(pagamento.status.value, pagamento.data_vencimento, hoje=hoje)
        return serialize_pagamento(
            pagamento,
            dias_atraso=dias_atraso,
            atrasado=atrasado,
            valor_total_pedido=float(valor_total_pedido(pedido)) if pedido else None,
        )

    @classmethod
    def _validar_transicao(cls, atual: StatusPagamento, novo: StatusPagamento) -> None:
        """Garante que a transicao de status e permitida pela maquina de estados."""
        if novo not in TRANSICOES[atual]:
            raise BusinessRuleError(
                f"Transicao de status invalida: {atual.value} -> {novo.value}.",
                details={
                    "status": (
                        f"Transicoes permitidas a partir de {atual.value}: "
                        f"{', '.join(sorted(item.value for item in TRANSICOES[atual])) or 'nenhuma'}."
                    )
                },
            )

    @classmethod
    def listar(
        cls,
        *,
        status: str | None = None,
        pedido_id: str | None = None,
        vencimento_inicio: str | None = None,
        vencimento_fim: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        consulta = cls.base_query()

        if status:
            status_enum = get_enum({"status": status}, "status", StatusPagamento)
            hoje = date.today()
            if status_enum is StatusPagamento.ATRASADO:
                # Criterio canonico de atraso: nao quitado e vencimento vencido.
                # O status gravado `ATRASADO` tambem entra no filtro (marcacao
                # manual de atraso).
                consulta = consulta.where(
                    or_(
                        Pagamento.status == StatusPagamento.ATRASADO,
                        and_(
                            Pagamento.status != StatusPagamento.PAGO,
                            Pagamento.data_vencimento < hoje,
                        ),
                    )
                )
            elif status_enum is StatusPagamento.PENDENTE:
                # Pagamentos em aberto que ainda nao venceram.
                consulta = consulta.where(
                    Pagamento.status == StatusPagamento.PENDENTE,
                    Pagamento.data_vencimento >= hoje,
                )
            else:
                consulta = consulta.where(Pagamento.status == status_enum)
        if pedido_id:
            consulta = consulta.where(Pagamento.pedido_id == pedido_id.strip())
        if vencimento_inicio:
            consulta = consulta.where(
                Pagamento.data_vencimento
                >= get_date({"vencimento": vencimento_inicio}, "vencimento")
            )
        if vencimento_fim:
            consulta = consulta.where(
                Pagamento.data_vencimento <= get_date({"vencimento": vencimento_fim}, "vencimento")
            )

        consulta = apply_sort(
            consulta,
            Pagamento,
            ORDENACAO,
            sort=sort,
            order=order,
            default="data_vencimento",
        )
        itens, meta = paginate(consulta, page, per_page)
        pedidos = cls._pedidos()
        return [cls._serializar(pagamento, pedidos) for pagamento in itens], meta

    @classmethod
    def obter(cls, pagamento_id: str) -> dict[str, Any]:
        pagamento = cls.get_or_404(pagamento_id, message="Pagamento nao encontrado.")
        return cls._serializar(pagamento, cls._pedidos())

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        pedido_id = get_str(dados, "pedido_id", max_length=36)
        pedido = buscar_escopado(Pedido, pedido_id)
        if pedido is None:
            raise NotFoundError("Pedido nao encontrado.", details={"pedido_id": "Inexistente."})

        existente = db.session.execute(
            select(func.count())
            .select_from(Pagamento)
            .where(
                Pagamento.pedido_id == pedido.id,
                filtro_organizacao(Pagamento.organizacao_id),
            )
        ).scalar_one()
        if existente:
            raise ConflictError(
                "Ja existe um pagamento registrado para este pedido.",
                details={"pedido_id": "Pedido ja possui pagamento."},
            )

        valor = get_decimal(dados, "valor", min_value="0.01", decimal_places=2)
        total_pedido = valor_total_pedido(pedido)
        if valor > total_pedido:
            raise BusinessRuleError(
                "O valor do pagamento nao pode ultrapassar o valor total do pedido.",
                details={"valor": f"Valor maximo: {total_pedido}."},
            )

        status = get_enum(
            dados, "status", StatusPagamento, required=False, default=StatusPagamento.PENDENTE
        )
        data_pagamento = get_date(dados, "data_pagamento", required=False, default=None)
        if data_pagamento is not None:
            cls._validar_data_pagamento(data_pagamento)
        if status is StatusPagamento.PAGO and data_pagamento is None:
            raise ValidationError(
                "Pagamento com status PAGO exige a data de pagamento.",
                details={"data_pagamento": "Campo obrigatorio para status PAGO."},
            )
        if status is not StatusPagamento.PAGO and data_pagamento is not None:
            raise ValidationError(
                "Somente pagamentos com status PAGO possuem data de pagamento.",
                details={"data_pagamento": "Data nao permitida para este status."},
            )

        pagamento = Pagamento(
            organizacao_id=cls.organizacao_id(),
            pedido_id=pedido.id,
            valor=valor,
            data_vencimento=get_date(dados, "data_vencimento"),
            data_pagamento=data_pagamento,
            status=status,
            forma_pagamento=get_str(
                dados, "forma_pagamento", required=False, default=None, max_length=100
            ),
            observacoes=get_str(dados, "observacoes", required=False, default=None, max_length=500),
        )
        db.session.add(pagamento)
        db.session.commit()
        return cls._serializar(pagamento, cls._pedidos())

    @classmethod
    def atualizar(cls, pagamento_id: str, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        if "pedido_id" in dados:
            # O pagamento pertence a um pedido: transferi-lo mudaria a
            # origem da cobranca (e burlaria o teto financeiro).
            raise ValidationError(
                "O pagamento nao pode ser transferido para outro pedido.",
                details={"pedido_id": "Imoveis entre pedidos."},
            )
        pagamento = cls.get_or_404(pagamento_id, message="Pagamento nao encontrado.")
        pedido = buscar_escopado(Pedido, pagamento.pedido_id)
        quitado = pagamento.status is StatusPagamento.PAGO

        if "valor" in dados:
            valor = get_decimal(dados, "valor", min_value="0.01", decimal_places=2)
            if quitado:
                # Um pagamento quitado e historico: o valor nao e reescrito.
                raise BusinessRuleError(
                    "O valor de um pagamento quitado nao pode ser alterado.",
                    details={"valor": "Registre um ajuste em vez de reescrever o historico."},
                )
            if pedido is not None:
                total_pedido = valor_total_pedido(pedido)
                if valor > total_pedido:
                    raise BusinessRuleError(
                        "O valor do pagamento nao pode ultrapassar o valor total do pedido.",
                        details={"valor": f"Valor maximo: {total_pedido}."},
                    )
            pagamento.valor = valor

        if "data_vencimento" in dados:
            if quitado:
                raise BusinessRuleError(
                    "O vencimento de um pagamento quitado nao pode ser alterado.",
                    details={
                        "data_vencimento": "Registre um ajuste em vez de reescrever o historico."
                    },
                )
            pagamento.data_vencimento = get_date(dados, "data_vencimento")

        if "forma_pagamento" in dados:
            pagamento.forma_pagamento = get_str(
                dados, "forma_pagamento", required=False, default=None, max_length=100
            )
        if "observacoes" in dados:
            pagamento.observacoes = get_str(
                dados, "observacoes", required=False, default=None, max_length=500
            )

        status_atual = pagamento.status
        status_novo = (
            get_enum(dados, "status", StatusPagamento) if "status" in dados else status_atual
        )
        data_pagamento = get_date(dados, "data_pagamento", required=False, default=None)
        if data_pagamento is not None:
            cls._validar_data_pagamento(data_pagamento)

        if "status" in dados and status_novo is not status_atual:
            # Alterar o status pela edicao tambem respeita a maquina de
            # transicoes (nao e possivel "desquitar" um pagamento PAGO).
            cls._validar_transicao(status_atual, status_novo)
            if status_novo is StatusPagamento.PAGO:
                pagamento.data_pagamento = data_pagamento or date.today()
            else:
                pagamento.data_pagamento = None
            pagamento.status = status_novo
        elif data_pagamento is not None:
            # `data_pagamento` so existe em pagamentos quitados.
            if status_novo is not StatusPagamento.PAGO:
                raise ValidationError(
                    "Somente pagamentos com status PAGO possuem data de pagamento.",
                    details={"data_pagamento": "Data nao permitida para este status."},
                )
            pagamento.data_pagamento = data_pagamento

        db.session.commit()
        return cls._serializar(pagamento, cls._pedidos())

    @classmethod
    def _validar_data_pagamento(cls, data_pagamento: date) -> None:
        """Um pagamento nao pode ser quitado no futuro."""
        if data_pagamento > date.today():
            raise ValidationError(
                "A data de pagamento nao pode ser futura.",
                details={"data_pagamento": "Data posterior a hoje."},
            )

    @classmethod
    def alterar_status(cls, pagamento_id: str, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, {"status", "data_pagamento"})
        pagamento = cls.get_or_404(pagamento_id, message="Pagamento nao encontrado.")
        status = get_enum(dados, "status", StatusPagamento)
        data_pagamento = get_date(dados, "data_pagamento", required=False, default=None)
        if data_pagamento is not None:
            cls._validar_data_pagamento(data_pagamento)

        if status is not pagamento.status:
            cls._validar_transicao(pagamento.status, status)

        if status is StatusPagamento.PAGO:
            if data_pagamento is not None:
                pagamento.data_pagamento = data_pagamento
            elif pagamento.data_pagamento is None:
                pagamento.data_pagamento = date.today()
        else:
            if data_pagamento is not None:
                raise ValidationError(
                    "Somente pagamentos com status PAGO possuem data de pagamento.",
                    details={"data_pagamento": "Data nao permitida para este status."},
                )
            pagamento.data_pagamento = None
        pagamento.status = status

        db.session.commit()
        return cls._serializar(pagamento, cls._pedidos())

    @classmethod
    def excluir(cls, pagamento_id: str) -> None:
        pagamento = cls.get_or_404(pagamento_id, message="Pagamento nao encontrado.")
        if pagamento.status is StatusPagamento.PAGO:
            raise ConflictError(
                "Pagamento ja quitado nao pode ser excluido.",
                details={"status": "Pagamento com status PAGO."},
            )
        db.session.delete(pagamento)
        db.session.commit()
