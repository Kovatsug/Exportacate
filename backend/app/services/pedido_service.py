"""Servico de Pedido (comercial)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select

from app import db
from app.auth.escopo import buscar_escopado, filtro_organizacao
from app.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models import ClienteImportador, Embarque, Pagamento, Pedido
from app.models.associations import embarque_pedido
from app.models.enums import StatusPagamento
from app.schemas.validation import get_date, get_decimal, get_enum, get_str, reject_unknown
from app.serializers import serialize_pagamento, serialize_pedido
from app.services.base import BaseService
from app.services.quantidades import (
    dias_de_atraso,
    pagamento_em_atraso,
    quantidade_atendida_pedido,
)
from app.utils.query import apply_sort, paginate

CAMPOS = {
    "cliente_id",
    "quantidade_solicitada_kg",
    "preco_acordado_por_kg",
    "prazo_entrega",
}

ORDENACAO = {
    "prazo_entrega": Pedido.prazo_entrega,
    "quantidade_solicitada_kg": Pedido.quantidade_solicitada_kg,
    "preco_acordado_por_kg": Pedido.preco_acordado_por_kg,
    "created_at": Pedido.created_at,
}


def valor_total(pedido: Pedido) -> Decimal:
    """Valor total do pedido (quantidade x preco)."""
    return Decimal(str(pedido.quantidade_solicitada_kg)) * Decimal(
        str(pedido.preco_acordado_por_kg)
    )


class PedidoService(BaseService):
    """Regras de negocio do pedido."""

    model = Pedido

    #: Pedidos sao dados de escopo organizacao.
    escopo_fazenda = False

    @classmethod
    def _clientes(cls, pedido_ids: list[str] | None = None) -> dict[str, str]:
        consulta = select(ClienteImportador.id, ClienteImportador.nome).join(
            Pedido, Pedido.cliente_id == ClienteImportador.id
        )
        consulta = consulta.where(filtro_organizacao(Pedido.organizacao_id))
        if pedido_ids is not None:
            if not pedido_ids:
                return {}
            consulta = consulta.where(Pedido.id.in_(pedido_ids))
        return dict(db.session.execute(consulta.distinct()).all())

    @classmethod
    def _pagamentos(cls, pedido_ids: list[str] | None = None) -> dict[str, Pagamento]:
        consulta = select(Pagamento).where(
            filtro_organizacao(Pagamento.organizacao_id),
        )
        if pedido_ids is not None:
            if not pedido_ids:
                return {}
            consulta = consulta.where(Pagamento.pedido_id.in_(pedido_ids))
        return {
            pagamento.pedido_id: pagamento for pagamento in db.session.execute(consulta).scalars()
        }

    @classmethod
    def _embarques_por_pedido(cls, pedido_ids: list[str] | None = None) -> dict[str, int]:
        consulta = (
            select(embarque_pedido.c.pedido_id, func.count())
            .where(
                filtro_organizacao(embarque_pedido.c.organizacao_id),
            )
            .group_by(embarque_pedido.c.pedido_id)
        )
        if pedido_ids is not None:
            if not pedido_ids:
                return {}
            consulta = consulta.where(embarque_pedido.c.pedido_id.in_(pedido_ids))
        return dict(db.session.execute(consulta).all())

    @classmethod
    def _atendidos_por_pedido(cls, pedido_ids: list[str] | None = None) -> dict[str, Decimal]:
        """Quantidade ja atendida por pedido (uma unica consulta agregada)."""
        consulta = (
            select(
                embarque_pedido.c.pedido_id,
                func.coalesce(func.sum(embarque_pedido.c.quantidade_atendida_kg), 0),
            )
            .where(
                filtro_organizacao(embarque_pedido.c.organizacao_id),
            )
            .group_by(embarque_pedido.c.pedido_id)
        )
        if pedido_ids is not None:
            if not pedido_ids:
                return {}
            consulta = consulta.where(embarque_pedido.c.pedido_id.in_(pedido_ids))
        linhas = db.session.execute(consulta).all()
        return {str(pedido_id): Decimal(str(quantidade or 0)) for pedido_id, quantidade in linhas}

    @classmethod
    def _serializar(cls, pedido: Pedido, contexto: dict[str, Any]) -> dict[str, Any]:
        atendido = Decimal(str(contexto["atendidos"].get(pedido.id, 0) or 0))
        solicitado = Decimal(str(pedido.quantidade_solicitada_kg))
        pagamento = contexto["pagamentos"].get(pedido.id)
        return serialize_pedido(
            pedido,
            cliente_nome=contexto["clientes"].get(pedido.cliente_id),
            quantidade_atendida_kg=float(atendido),
            saldo_kg=float(solicitado - atendido),
            embarques_count=contexto["embarques"].get(pedido.id, 0),
            pagamento=cls._serializar_pagamento(pagamento) if pagamento is not None else None,
        )

    @classmethod
    def _serializar_pagamento(cls, pagamento: Pagamento) -> dict[str, Any]:
        """Serializa o pagamento do pedido com o atraso real (criterio canonico)."""
        hoje = date.today()
        return serialize_pagamento(
            pagamento,
            atrasado=pagamento_em_atraso(pagamento.status.value, pagamento.data_vencimento),
            dias_atraso=dias_de_atraso(
                pagamento.status.value, pagamento.data_vencimento, hoje=hoje
            ),
        )

    @classmethod
    def _contexto(cls, pedido_ids: list[str] | None = None) -> dict[str, Any]:
        """Monta o contexto de serializacao.

        Quando `pedido_ids` e informado, o contexto e restrito a esses pedidos
        (evita carregar a base inteira e fazer N+1 na listagem paginada).
        """
        return {
            "clientes": cls._clientes(pedido_ids),
            "pagamentos": cls._pagamentos(pedido_ids),
            "embarques": cls._embarques_por_pedido(pedido_ids),
            "atendidos": cls._atendidos_por_pedido(pedido_ids),
        }

    @classmethod
    def listar(
        cls,
        *,
        cliente_id: str | None = None,
        status_pagamento: str | None = None,
        prazo_inicio: str | None = None,
        prazo_fim: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        consulta = cls.base_query()

        if cliente_id:
            consulta = consulta.where(Pedido.cliente_id == cliente_id.strip())

        if prazo_inicio:
            consulta = consulta.where(
                Pedido.prazo_entrega >= get_date({"prazo": prazo_inicio}, "prazo")
            )
        if prazo_fim:
            consulta = consulta.where(
                Pedido.prazo_entrega <= get_date({"prazo": prazo_fim}, "prazo")
            )

        if status_pagamento:
            status = get_enum(
                {"status_pagamento": status_pagamento}, "status_pagamento", StatusPagamento
            )
            hoje = date.today()
            consulta = consulta.outerjoin(Pagamento, Pagamento.pedido_id == Pedido.id)
            if status is StatusPagamento.PENDENTE:
                # Em aberto e ainda nao vencido (criterio canonico de atraso).
                consulta = consulta.where(
                    or_(
                        Pagamento.id.is_(None),
                        and_(
                            Pagamento.status == StatusPagamento.PENDENTE,
                            Pagamento.data_vencimento >= hoje,
                        ),
                    )
                )
            elif status is StatusPagamento.ATRASADO:
                # Nao quitado e vencido, ou marcado manualmente como atrasado.
                consulta = consulta.where(
                    or_(
                        Pagamento.status == StatusPagamento.ATRASADO,
                        and_(
                            Pagamento.status != StatusPagamento.PAGO,
                            Pagamento.data_vencimento < hoje,
                        ),
                    )
                )
            else:
                consulta = consulta.where(Pagamento.status == status)

        consulta = apply_sort(
            consulta,
            Pedido,
            ORDENACAO,
            sort=sort,
            order=order,
            default="prazo_entrega",
        )
        itens, meta = paginate(consulta, page, per_page)
        contexto = cls._contexto([pedido.id for pedido in itens])
        return [cls._serializar(pedido, contexto) for pedido in itens], meta

    @classmethod
    def obter(cls, pedido_id: str) -> dict[str, Any]:
        pedido = cls.get_or_404(pedido_id, message="Pedido nao encontrado.")
        return cls._serializar(pedido, cls._contexto())

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        cliente_id = get_str(dados, "cliente_id", max_length=36)
        cliente = buscar_escopado(ClienteImportador, cliente_id)
        if cliente is None:
            raise NotFoundError("Cliente nao encontrado.", details={"cliente_id": "Inexistente."})

        quantidade = get_decimal(
            dados, "quantidade_solicitada_kg", min_value="0.01", decimal_places=2
        )
        preco = get_decimal(dados, "preco_acordado_por_kg", min_value="0.0001", decimal_places=4)
        prazo = get_date(dados, "prazo_entrega")
        if prazo < date.today():
            raise BusinessRuleError(
                "O prazo de entrega nao pode ser anterior a data de hoje.",
                details={"prazo_entrega": "Prazo invalido."},
            )

        pedido = Pedido(
            organizacao_id=cls.organizacao_id(),
            cliente_id=cliente.id,
            quantidade_solicitada_kg=quantidade,
            preco_acordado_por_kg=preco,
            prazo_entrega=prazo,
        )
        db.session.add(pedido)
        db.session.commit()
        return cls._serializar(pedido, cls._contexto())

    @classmethod
    def atualizar(cls, pedido_id: str, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        pedido = cls.get_or_404(pedido_id, message="Pedido nao encontrado.")

        if "cliente_id" in dados:
            cliente_id = get_str(dados, "cliente_id", max_length=36)
            cliente = buscar_escopado(ClienteImportador, cliente_id)
            if cliente is None:
                raise NotFoundError(
                    "Cliente nao encontrado.", details={"cliente_id": "Inexistente."}
                )
            pedido.cliente_id = cliente.id

        if "quantidade_solicitada_kg" in dados:
            quantidade = get_decimal(
                dados, "quantidade_solicitada_kg", min_value="0.01", decimal_places=2
            )
            atendido = quantidade_atendida_pedido(pedido.id)
            if quantidade < atendido:
                raise BusinessRuleError(
                    "A quantidade solicitada nao pode ser menor que a quantidade ja atendida.",
                    details={
                        "quantidade_solicitada_kg": (
                            f"Ja foram atendidos {atendido} kg deste pedido."
                        )
                    },
                )
            pedido.quantidade_solicitada_kg = quantidade

        if "preco_acordado_por_kg" in dados:
            pedido.preco_acordado_por_kg = get_decimal(
                dados, "preco_acordado_por_kg", min_value="0.0001", decimal_places=4
            )

        if "prazo_entrega" in dados:
            prazo = get_date(dados, "prazo_entrega")
            if prazo < date.today():
                raise BusinessRuleError(
                    "O prazo de entrega nao pode ser anterior a data de hoje.",
                    details={"prazo_entrega": "Prazo invalido."},
                )
            pedido.prazo_entrega = prazo

        # O teto financeiro do pedido tambem vale na edicao: o pagamento
        # vinculado nao pode passar a ser maior que o novo valor total.
        cls._validar_pagamento_ate_o_total(pedido)

        db.session.commit()
        return cls._serializar(pedido, cls._contexto())

    @classmethod
    def _validar_pagamento_ate_o_total(cls, pedido: Pedido) -> None:
        """Garante que o pagamento vinculado caiba no valor total do pedido."""
        pagamento = db.session.execute(
            select(Pagamento).where(
                Pagamento.pedido_id == pedido.id,
                filtro_organizacao(Pagamento.organizacao_id),
            )
        ).scalar_one_or_none()
        if pagamento is None:
            return
        total = valor_total(pedido)
        if Decimal(str(pagamento.valor)) > total:
            raise BusinessRuleError(
                "O valor total do pedido nao pode ficar abaixo do valor ja pago.",
                details={
                    "valor_total": (
                        f"Valor total apos a alteracao: {total}. "
                        f"Pagamento vinculado: {pagamento.valor}."
                    )
                },
            )

    @classmethod
    def excluir(cls, pedido_id: str) -> None:
        pedido = cls.get_or_404(pedido_id, message="Pedido nao encontrado.")
        pagamento = db.session.execute(
            select(func.count())
            .select_from(Pagamento)
            .where(
                Pagamento.pedido_id == pedido.id,
                filtro_organizacao(Pagamento.organizacao_id),
            )
        ).scalar_one()
        if pagamento:
            raise ConflictError(
                "Pedido possui pagamento vinculado e nao pode ser excluido.",
                details={"pagamentos": int(pagamento)},
            )
        embarques = db.session.execute(
            select(func.count())
            .select_from(embarque_pedido)
            .where(
                embarque_pedido.c.pedido_id == pedido.id,
                filtro_organizacao(embarque_pedido.c.organizacao_id),
            )
        ).scalar_one()
        if embarques:
            raise ConflictError(
                "Pedido possui embarques vinculados e nao pode ser excluido.",
                details={"embarques": int(embarques)},
            )
        db.session.delete(pedido)
        db.session.commit()

    @classmethod
    def obter_pagamento(cls, pedido_id: str) -> dict[str, Any]:
        pedido = cls.get_or_404(pedido_id, message="Pedido nao encontrado.")
        pagamento = db.session.execute(
            select(Pagamento).where(
                Pagamento.pedido_id == pedido.id,
                filtro_organizacao(Pagamento.organizacao_id),
            )
        ).scalar_one_or_none()
        if pagamento is None:
            raise NotFoundError("Pedido nao possui pagamento registrado.")
        dados = cls._serializar_pagamento(pagamento)
        dados["valor_total_pedido"] = float(valor_total(pedido))
        return dados

    @classmethod
    def listar_embarques(cls, pedido_id: str) -> list[dict[str, Any]]:
        from app.serializers import serialize_embarque

        pedido = cls.get_or_404(pedido_id, message="Pedido nao encontrado.")
        linhas = db.session.execute(
            select(Embarque, embarque_pedido.c.quantidade_atendida_kg)
            .join(embarque_pedido, embarque_pedido.c.embarque_id == Embarque.id)
            .where(
                embarque_pedido.c.pedido_id == pedido.id,
                filtro_organizacao(embarque_pedido.c.organizacao_id),
                filtro_organizacao(Embarque.organizacao_id),
            )
        ).all()
        return [
            {**serialize_embarque(embarque), "quantidade_atendida_kg": float(str(quantidade))}
            for embarque, quantidade in linhas
        ]
