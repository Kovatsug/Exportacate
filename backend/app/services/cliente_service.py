"""Servico de ClienteImportador."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select

from app import db
from app.auth.escopo import filtro_organizacao
from app.exceptions import ConflictError, ValidationError
from app.models import ClienteImportador, Pedido
from app.schemas.validation import get_str, reject_unknown
from app.serializers import serialize_cliente
from app.services.base import BaseService
from app.utils.query import apply_sort, paginate

CAMPOS = {
    "nome",
    "pais",
    "contato_nome",
    "contato_email",
    "contato_telefone",
    "endereco",
}

ORDENACAO = {
    "nome": ClienteImportador.nome,
    "pais": ClienteImportador.pais,
    "created_at": ClienteImportador.created_at,
}


def _validar_email(email: str | None) -> str | None:
    """Valida formato basico de e-mail (sem dependencias externas)."""
    if email is None:
        return None
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise ValidationError(
            "Campo 'contato_email' deve ser um e-mail valido.",
            details={"contato_email": "E-mail invalido."},
        )
    return email


class ClienteService(BaseService):
    """Regras de negocio do cliente importador."""

    model = ClienteImportador

    #: Clientes sao dados de escopo organizacao (nao dependem de fazenda).
    escopo_fazenda = False

    @classmethod
    def _pedidos_por_cliente(cls) -> dict[str, int]:
        return dict(
            db.session.execute(
                select(Pedido.cliente_id, func.count())
                .where(filtro_organizacao(Pedido.organizacao_id))
                .group_by(Pedido.cliente_id)
            ).all()
        )

    @classmethod
    def _nome_em_uso(cls, nome: str, ignorar_id: str | None = None) -> bool:
        consulta = select(ClienteImportador.id).where(
            ClienteImportador.nome == nome,
            ClienteImportador.organizacao_id == cls.organizacao_id(),
        )
        if ignorar_id:
            consulta = consulta.where(ClienteImportador.id != ignorar_id)
        return db.session.execute(consulta).first() is not None

    @classmethod
    def listar(
        cls,
        *,
        q: str | None = None,
        pais: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        consulta = cls.base_query()

        if q:
            padrao = f"%{q.strip()}%"
            consulta = consulta.where(
                or_(
                    ClienteImportador.nome.ilike(padrao),
                    ClienteImportador.pais.ilike(padrao),
                    ClienteImportador.contato_nome.ilike(padrao),
                )
            )
        if pais:
            consulta = consulta.where(ClienteImportador.pais == pais.strip())

        consulta = apply_sort(
            consulta,
            ClienteImportador,
            ORDENACAO,
            sort=sort,
            order=order,
            default="nome",
        )
        itens, meta = paginate(consulta, page, per_page)
        contagens = cls._pedidos_por_cliente()
        return [
            serialize_cliente(cliente, pedidos_count=contagens.get(cliente.id, 0))
            for cliente in itens
        ], meta

    @classmethod
    def obter(cls, cliente_id: str) -> dict[str, Any]:
        cliente = cls.get_or_404(cliente_id, message="Cliente nao encontrado.")
        contagens = cls._pedidos_por_cliente()
        return serialize_cliente(cliente, pedidos_count=contagens.get(cliente.id, 0))

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        nome = get_str(dados, "nome", max_length=150)
        pais = get_str(dados, "pais", max_length=100)
        if cls._nome_em_uso(nome):
            raise ConflictError(
                "Ja existe um cliente importador com esse nome.",
                details={"nome": "Nome ja cadastrado."},
            )
        cliente = ClienteImportador(
            organizacao_id=cls.organizacao_id(),
            nome=nome,
            pais=pais,
            contato_nome=get_str(
                dados, "contato_nome", required=False, default=None, max_length=150
            ),
            contato_email=_validar_email(
                get_str(dados, "contato_email", required=False, default=None, max_length=150)
            ),
            contato_telefone=get_str(
                dados, "contato_telefone", required=False, default=None, max_length=30
            ),
            endereco=get_str(dados, "endereco", required=False, default=None, max_length=500),
        )
        db.session.add(cliente)
        db.session.commit()
        return serialize_cliente(cliente, pedidos_count=0)

    @classmethod
    def atualizar(cls, cliente_id: str, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        cliente = cls.get_or_404(cliente_id, message="Cliente nao encontrado.")

        if "nome" in dados:
            nome = get_str(dados, "nome", max_length=150)
            if cls._nome_em_uso(nome, ignorar_id=cliente.id):
                raise ConflictError(
                    "Ja existe um cliente importador com esse nome.",
                    details={"nome": "Nome ja cadastrado."},
                )
            cliente.nome = nome
        if "pais" in dados:
            cliente.pais = get_str(dados, "pais", max_length=100)
        if "contato_nome" in dados:
            cliente.contato_nome = get_str(
                dados, "contato_nome", required=False, default=None, max_length=150
            )
        if "contato_email" in dados:
            cliente.contato_email = _validar_email(
                get_str(dados, "contato_email", required=False, default=None, max_length=150)
            )
        if "contato_telefone" in dados:
            cliente.contato_telefone = get_str(
                dados, "contato_telefone", required=False, default=None, max_length=30
            )
        if "endereco" in dados:
            cliente.endereco = get_str(
                dados, "endereco", required=False, default=None, max_length=500
            )

        db.session.commit()
        contagens = cls._pedidos_por_cliente()
        return serialize_cliente(cliente, pedidos_count=contagens.get(cliente.id, 0))

    @classmethod
    def excluir(cls, cliente_id: str) -> None:
        cliente = cls.get_or_404(cliente_id, message="Cliente nao encontrado.")
        pedidos = db.session.execute(
            select(func.count())
            .select_from(Pedido)
            .where(
                Pedido.cliente_id == cliente.id,
                filtro_organizacao(Pedido.organizacao_id),
            )
        ).scalar_one()
        if pedidos:
            raise ConflictError(
                "Cliente possui pedidos vinculados e nao pode ser excluido.",
                details={"pedidos": int(pedidos)},
            )
        db.session.delete(cliente)
        db.session.commit()

    @classmethod
    def listar_pedidos(cls, cliente_id: str) -> list[dict[str, Any]]:
        from app.services.pedido_service import PedidoService

        cliente = cls.get_or_404(cliente_id, message="Cliente nao encontrado.")
        pedidos, _ = PedidoService.listar(cliente_id=cliente.id, per_page=100)
        return pedidos
