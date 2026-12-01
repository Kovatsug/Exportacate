"""Servico de dominio de Embarques.

Regras de negocio implementadas (ver `docs/API.md`):

- o responsavel deve existir (404) e ter o cargo `RESPONSAVEL_EMBARQUE` (422);
- `data_prevista_chegada` deve ser maior ou igual a `data_saida` (400);
- transicoes de status permitidas:
  `PREPARACAO -> EM_TRANSITO`, `EM_TRANSITO -> ENTREGUE`,
  `PREPARACAO -> CANCELADO`, `EM_TRANSITO -> CANCELADO` (demais: 422);
- um pedido vinculado deve existir (404) e a quantidade atendida deve ser
  positiva (422);
- a soma atendida do pedido nao pode ultrapassar a quantidade solicitada
  do pedido (422);
- a soma atendida do embarque nao pode ultrapassar o peso total embalado do
  embarque (422);
- a exclusao do embarque e bloqueada (409) quando ha pedidos, embalagens ou
  documentos vinculados, ou quando o status nao e `PREPARACAO`.

O servico nao conhece HTTP: recebe dados ja validados e devolve modelos
SQLAlchemy (ou dicionarios de apoio) prontos para serializacao.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import selectinload

from app import db
from app.auth.escopo import (
    buscar_escopado,
    buscar_escopado_para_atualizar,
    filtro_organizacao,
)
from app.exceptions import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.models.associations import embarque_pedido
from app.models.documento_exportacao import DocumentoExportacao
from app.models.embalagem import Embalagem
from app.models.embarque import Embarque
from app.models.enums import CargoFuncionario, StatusEmbarque
from app.models.funcionario import Funcionario
from app.models.pedido import Pedido
from app.serializers import numero
from app.services.base import BaseService
from app.services.quantidades import (
    peso_total_embarque,
    quantidade_atendida_embarque,
    quantidade_atendida_pedido,
)
from app.utils.query import apply_sort, paginate

#: Colunas permitidas na ordenacao de embarques.
COLUNAS_ORDENACAO = {
    "data_saida": Embarque.data_saida,
    "data_prevista_chegada": Embarque.data_prevista_chegada,
    "status": Embarque.status,
    "transportadora": Embarque.transportadora,
    "responsavel_id": Embarque.responsavel_id,
    "created_at": Embarque.created_at,
    "updated_at": Embarque.updated_at,
}


class EmbarqueService(BaseService):
    """Regras de negocio de embarques e do vinculo embarque <-> pedido."""

    model = Embarque

    #: Embarques sao dados de escopo organizacao.
    escopo_fazenda = False

    #: Transicoes de status permitidas.
    TRANSICOES_PERMITIDAS = frozenset(
        {
            (StatusEmbarque.PREPARACAO, StatusEmbarque.EM_TRANSITO),
            (StatusEmbarque.EM_TRANSITO, StatusEmbarque.ENTREGUE),
            (StatusEmbarque.PREPARACAO, StatusEmbarque.CANCELADO),
            (StatusEmbarque.EM_TRANSITO, StatusEmbarque.CANCELADO),
        }
    )

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @classmethod
    def listar(
        cls,
        *,
        status: StatusEmbarque | None = None,
        responsavel_id: str | None = None,
        transportadora: str | None = None,
        data_inicio: Any = None,
        data_fim: Any = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[Embarque], dict[str, int]]:
        """Lista embarques paginados com filtros e ordenacao validada."""
        stmt = cls.base_query().options(selectinload(Embarque.responsavel))
        if status is not None:
            stmt = stmt.where(Embarque.status == status)
        if responsavel_id:
            stmt = stmt.where(Embarque.responsavel_id == responsavel_id)
        if transportadora:
            stmt = stmt.where(Embarque.transportadora.ilike(f"%{transportadora}%"))
        if data_inicio is not None:
            stmt = stmt.where(Embarque.data_saida >= data_inicio)
        if data_fim is not None:
            stmt = stmt.where(Embarque.data_saida <= data_fim)
        stmt = apply_sort(
            stmt,
            Embarque,
            COLUNAS_ORDENACAO,
            sort=sort,
            order=order,
            default="data_saida",
        )
        return paginate(stmt, page, per_page)

    @classmethod
    def obter(cls, embarque_id: str) -> tuple[Embarque, dict[str, Any]]:
        """Detalhe de um embarque com os extras usados na serializacao."""
        embarque = cls.get_or_404(embarque_id, message="Embarque nao encontrado.")
        return embarque, cls.extras(embarque)

    @classmethod
    def extras(cls, embarque: Embarque) -> dict[str, Any]:
        """Dados agregados do embarque (peso, contagens e pedidos)."""
        responsavel = embarque.responsavel
        return {
            "responsavel_nome": responsavel.nome if responsavel is not None else None,
            "peso_total_kg": numero(peso_total_embarque(embarque.id)),
            "embalagens_count": cls._contar(Embalagem, Embalagem.embarque_id, embarque.id),
            "documentos_count": cls._contar(
                DocumentoExportacao, DocumentoExportacao.embarque_id, embarque.id
            ),
            "pedidos": cls.pedidos_vinculados(embarque.id),
        }

    @classmethod
    def pedidos_vinculados(cls, embarque_id: str) -> list[dict[str, Any]]:
        """Pedidos atendidos pelo embarque (`[{pedido_id, quantidade_atendida_kg}]`)."""
        linhas = db.session.execute(
            select(
                embarque_pedido.c.pedido_id,
                embarque_pedido.c.quantidade_atendida_kg,
            )
            .where(
                embarque_pedido.c.embarque_id == embarque_id,
                filtro_organizacao(embarque_pedido.c.organizacao_id),
            )
            .order_by(embarque_pedido.c.pedido_id)
        ).all()
        return [
            {"pedido_id": pedido_id, "quantidade_atendida_kg": numero(quantidade)}
            for pedido_id, quantidade in linhas
        ]

    @classmethod
    def listar_embalagens(
        cls, embarque_id: str, *, page: int = 1, per_page: int = 20
    ) -> tuple[list[Embalagem], dict[str, int]]:
        """Embalagens do embarque (paginado)."""
        cls.get_or_404(embarque_id, message="Embarque nao encontrado.")
        stmt = (
            select(Embalagem)
            .where(
                Embalagem.embarque_id == embarque_id,
                filtro_organizacao(Embalagem.organizacao_id),
            )
            .order_by(Embalagem.created_at.asc())
        )
        return paginate(stmt, page, per_page)

    @classmethod
    def listar_documentos(
        cls, embarque_id: str, *, page: int = 1, per_page: int = 20
    ) -> tuple[list[DocumentoExportacao], dict[str, int]]:
        """Documentos de exportacao do embarque (paginado)."""
        cls.get_or_404(embarque_id, message="Embarque nao encontrado.")
        stmt = (
            select(DocumentoExportacao)
            .where(
                DocumentoExportacao.embarque_id == embarque_id,
                filtro_organizacao(DocumentoExportacao.organizacao_id),
            )
            .order_by(DocumentoExportacao.data_emissao.desc())
        )
        return paginate(stmt, page, per_page)

    # ------------------------------------------------------------------
    # Escrita
    # ------------------------------------------------------------------
    @classmethod
    def criar(cls, payload: dict[str, Any]) -> tuple[Embarque, dict[str, Any]]:
        """Cria um embarque e (opcionalmente) vincula pedidos."""
        responsavel = cls._validar_responsavel(payload["responsavel_id"])
        data_saida = payload["data_saida"]
        data_prevista_chegada = payload.get("data_prevista_chegada")
        cls._validar_datas(data_saida, data_prevista_chegada)

        embarque = Embarque(
            organizacao_id=cls.organizacao_id(),
            data_saida=data_saida,
            data_prevista_chegada=data_prevista_chegada,
            transportadora=payload["transportadora"],
            navio_rota=payload.get("navio_rota"),
            status=payload.get("status") or StatusEmbarque.PREPARACAO,
            observacoes=payload.get("observacoes"),
            responsavel_id=responsavel.id,
        )
        db.session.add(embarque)
        db.session.flush()

        for item in payload.get("pedidos") or []:
            # Na criacao o embarque ainda nao possui embalagens: o limite de
            # peso embalado so pode ser avaliado no vinculo de pedidos.
            cls._vincular_pedido(
                embarque.id,
                item["pedido_id"],
                item["quantidade_atendida_kg"],
                validar_peso=False,
            )

        db.session.commit()
        return embarque, cls.extras(embarque)

    @classmethod
    def atualizar(
        cls, embarque_id: str, payload: dict[str, Any]
    ) -> tuple[Embarque, dict[str, Any]]:
        """Atualiza os campos editaveis de um embarque."""
        embarque = cls.get_or_404(embarque_id, message="Embarque nao encontrado.")
        # A carga despachada e imutavel: depois de PREPARACAO os dados do
        # embarque (saida, responsavel, transportadora) sao historico.
        cls._validar_em_preparacao(embarque)

        data_saida = payload.get("data_saida", embarque.data_saida)
        data_prevista_chegada = payload.get("data_prevista_chegada", embarque.data_prevista_chegada)
        cls._validar_datas(data_saida, data_prevista_chegada)

        if "responsavel_id" in payload:
            responsavel = cls._validar_responsavel(payload["responsavel_id"])
            embarque.responsavel_id = responsavel.id
        if "data_saida" in payload:
            embarque.data_saida = data_saida
        if "data_prevista_chegada" in payload:
            embarque.data_prevista_chegada = data_prevista_chegada
        if "transportadora" in payload:
            embarque.transportadora = payload["transportadora"]
        if "navio_rota" in payload:
            embarque.navio_rota = payload["navio_rota"]
        if "observacoes" in payload:
            embarque.observacoes = payload["observacoes"]

        db.session.commit()
        return embarque, cls.extras(embarque)

    @classmethod
    def excluir(cls, embarque_id: str) -> None:
        """Exclui um embarque (bloqueado com vinculos ou fora de PREPARACAO)."""
        embarque = cls.get_or_404(embarque_id, message="Embarque nao encontrado.")
        if embarque.status != StatusEmbarque.PREPARACAO:
            raise ConflictError(
                "Nao e possivel excluir um embarque que ja saiu.",
                details={"status": embarque.status.value},
            )
        if cls._contar_pedidos(embarque.id):
            raise ConflictError(
                "Nao e possivel excluir um embarque com pedidos vinculados.",
                details={"pedidos": "Remova os pedidos vinculados antes."},
            )
        if cls._contar(Embalagem, Embalagem.embarque_id, embarque.id):
            raise ConflictError(
                "Nao e possivel excluir um embarque com embalagens vinculadas.",
                details={"embalagens": "Remova as embalagens vinculadas antes."},
            )
        if cls._contar(DocumentoExportacao, DocumentoExportacao.embarque_id, embarque.id):
            raise ConflictError(
                "Nao e possivel excluir um embarque com documentos vinculados.",
                details={"documentos": "Remova os documentos vinculados antes."},
            )
        db.session.delete(embarque)
        db.session.commit()

    @classmethod
    def alterar_status(
        cls, embarque_id: str, status: StatusEmbarque
    ) -> tuple[Embarque, dict[str, Any]]:
        """Aplica uma transicao de status validada.

        A gravacao e **condicional** (`UPDATE ... WHERE status = :atual`):
        com duas transicoes simultaneas a partir do mesmo estado (por
        exemplo `PREPARACAO -> EM_TRANSITO` e `PREPARACAO -> CANCELADO`),
        apenas umaeca — a outra recebe 409, em vez de sobrescrever o
        resultado da primeira.
        """
        embarque = cls.get_or_404(embarque_id, message="Embarque nao encontrado.")
        atual = embarque.status
        if (atual, status) not in cls.TRANSICOES_PERMITIDAS:
            raise BusinessRuleError(
                f"Transicao de status invalida: {atual.value} -> {status.value}.",
                details={
                    "status": (
                        "Transicoes permitidas: PREPARACAO -> EM_TRANSITO, "
                        "EM_TRANSITO -> ENTREGUE, PREPARACAO -> CANCELADO, "
                        "EM_TRANSITO -> CANCELADO."
                    )
                },
            )
        resultado = cast(
            "CursorResult[Any]",
            db.session.execute(
                update(Embarque)
                .where(Embarque.id == embarque.id, Embarque.status == atual)
                .values(status=status)
                .execution_options(synchronize_session=False)
            ),
        )
        if resultado.rowcount == 0:
            raise ConflictError(
                "O status do embarque foi alterado por outra operacao.",
                details={"status": f"Status atual: {atual.value}."},
            )
        db.session.commit()
        return embarque, cls.extras(embarque)

    @classmethod
    def vincular_pedido(
        cls, embarque_id: str, pedido_id: str, quantidade: Decimal
    ) -> tuple[Embarque, dict[str, Any]]:
        """Vincula (ou atualiza) um pedido atendido pelo embarque."""
        embarque = cls.get_or_404(embarque_id, message="Embarque nao encontrado.")
        # O vinculo de pedidos faz parte da composicao da carga: depois do
        # despacho, a quantidade embarcada e historico e nao pode ser reescrita.
        cls._validar_em_preparacao(embarque)
        cls._vincular_pedido(embarque.id, pedido_id, quantidade, validar_peso=True)
        db.session.commit()
        return embarque, cls.extras(embarque)

    @classmethod
    def remover_pedido(cls, embarque_id: str, pedido_id: str) -> tuple[Embarque, dict[str, Any]]:
        """Remove o vinculo entre o embarque e o pedido."""
        embarque = cls.get_or_404(embarque_id, message="Embarque nao encontrado.")
        cls._validar_em_preparacao(embarque)
        pedido = buscar_escopado(Pedido, pedido_id)
        if pedido is None:
            raise NotFoundError(
                "Pedido nao encontrado.", details={"pedido_id": "Pedido inexistente."}
            )
        if cls._quantidade_vinculada(embarque.id, pedido.id) is None:
            raise NotFoundError(
                "Pedido nao vinculado a este embarque.",
                details={"pedido_id": "Vinculo inexistente."},
            )
        db.session.execute(
            embarque_pedido.delete().where(
                embarque_pedido.c.embarque_id == embarque.id,
                embarque_pedido.c.pedido_id == pedido.id,
            )
        )
        db.session.flush()
        db.session.commit()
        return embarque, cls.extras(embarque)

    # ------------------------------------------------------------------
    # Regras internas
    # ------------------------------------------------------------------
    @classmethod
    def _vincular_pedido(
        cls,
        embarque_id: str,
        pedido_id: str,
        quantidade: Decimal,
        *,
        validar_peso: bool,
    ) -> None:
        """Valida e grava (ou atualiza) o vinculo embarque <-> pedido.

        As linhas do **pedido** e do **embarque** sao bloqueadas
        (`SELECT ... FOR UPDATE`) antes de calcular as somas: sem o lock, duas
        requisicoes simultaneas liam a mesma quantidade ja atendida e as duas
        passavam na validacao — o pedido podia ser atendido acima da
        quantidade solicitada, ou o embarque acima do peso embalado.

        A ordem de travamento e sempre a mesma (pedido -> embarque), o que
        evita deadlock entre operacoes concorrentes.
        """
        pedido = buscar_escopado_para_atualizar(Pedido, pedido_id)
        if pedido is None:
            raise NotFoundError(
                "Pedido nao encontrado.", details={"pedido_id": "Pedido inexistente."}
            )
        cls._bloquear_embarque(embarque_id)

        quantidade = Decimal(str(quantidade))
        if quantidade <= 0:
            raise BusinessRuleError(
                "A quantidade atendida deve ser maior que zero.",
                details={"quantidade_atendida_kg": "Valor deve ser maior que zero."},
            )

        atual = cls._quantidade_vinculada(embarque_id, pedido.id) or Decimal("0")
        solicitado = Decimal(str(pedido.quantidade_solicitada_kg or 0))
        atendido_pedido = Decimal(str(quantidade_atendida_pedido(pedido.id)))
        if (atendido_pedido - atual) + quantidade > solicitado:
            raise BusinessRuleError(
                "A quantidade atendida ultrapassa a quantidade solicitada do pedido.",
                details={
                    "quantidade_atendida_kg": (
                        f"Quantidade solicitada: {numero(solicitado):.2f} kg; "
                        f"ja atendido em outros embarques: "
                        f"{numero(atendido_pedido - atual):.2f} kg."
                    )
                },
            )

        if validar_peso:
            peso_embarcado = Decimal(str(peso_total_embarque(embarque_id)))
            atendido_embarque = Decimal(str(quantidade_atendida_embarque(embarque_id)))
            if (atendido_embarque - atual) + quantidade > peso_embarcado:
                raise BusinessRuleError(
                    "A quantidade atendida ultrapassa o peso total embalado do embarque.",
                    details={
                        "quantidade_atendida_kg": (
                            f"Peso total embalado: {numero(peso_embarcado):.2f} kg; "
                            f"ja atendido: {numero(atendido_embarque - atual):.2f} kg."
                        )
                    },
                )

        existente = db.session.execute(
            select(embarque_pedido.c.quantidade_atendida_kg).where(
                embarque_pedido.c.embarque_id == embarque_id,
                embarque_pedido.c.pedido_id == pedido.id,
                filtro_organizacao(embarque_pedido.c.organizacao_id),
            )
        ).first()
        if existente is None:
            db.session.execute(
                embarque_pedido.insert().values(
                    embarque_id=embarque_id,
                    pedido_id=pedido.id,
                    organizacao_id=cls.organizacao_id(),
                    quantidade_atendida_kg=quantidade,
                )
            )
        else:
            db.session.execute(
                embarque_pedido.update()
                .where(
                    embarque_pedido.c.embarque_id == embarque_id,
                    embarque_pedido.c.pedido_id == pedido.id,
                )
                .values(quantidade_atendida_kg=quantidade)
            )
        db.session.flush()

    @classmethod
    def _bloquear_embarque(cls, embarque_id: str) -> Embarque | None:
        """Bloqueia a linha do embarque (`SELECT ... FOR UPDATE`)."""
        embarque = buscar_escopado_para_atualizar(Embarque, embarque_id)
        if embarque is None:
            raise NotFoundError(
                "Embarque nao encontrado.", details={"embarque_id": "Embarque inexistente."}
            )
        return embarque

    @classmethod
    def _quantidade_vinculada(cls, embarque_id: str, pedido_id: str) -> Decimal | None:
        """Quantidade atendida do pedido neste embarque (`None` se nao vinculado)."""
        linha = db.session.execute(
            select(embarque_pedido.c.quantidade_atendida_kg).where(
                embarque_pedido.c.embarque_id == embarque_id,
                embarque_pedido.c.pedido_id == pedido_id,
                filtro_organizacao(embarque_pedido.c.organizacao_id),
            )
        ).first()
        if linha is None:
            return None
        return Decimal(str(linha[0]))

    @classmethod
    def _validar_responsavel(cls, responsavel_id: str) -> Funcionario:
        """Valida existencia (404) e cargo do responsavel (422)."""
        funcionario = buscar_escopado(Funcionario, responsavel_id)
        if funcionario is None:
            raise NotFoundError(
                "Funcionario nao encontrado.",
                details={"responsavel_id": "Funcionario inexistente."},
            )
        if funcionario.cargo != CargoFuncionario.RESPONSAVEL_EMBARQUE:
            raise BusinessRuleError(
                "O responsavel deve ter o cargo RESPONSAVEL_EMBARQUE.",
                details={"responsavel_id": f"Cargo atual: {funcionario.cargo.value}."},
            )
        return funcionario

    @classmethod
    def _validar_em_preparacao(cls, embarque: Embarque) -> None:
        """Garante que o embarque ainda esteja em PREPARACAO.

        Regra de dominio: a carga despachada e imutavel. Qualquer escrita
        (campos do embarque, vinculo de pedidos, embalagens e documentos)
        depois do despacho retorna `409` (`CONFLICT`).
        """
        if embarque.status == StatusEmbarque.PREPARACAO:
            return
        raise ConflictError(
            "O embarque ja saiu: a carga despachada nao pode ser alterada.",
            details={"status": embarque.status.value},
        )

    @classmethod
    def _validar_datas(cls, data_saida: Any, data_prevista_chegada: Any) -> None:
        """`data_prevista_chegada` deve ser maior ou igual a `data_saida`."""
        if data_prevista_chegada is None or data_saida is None:
            return
        if data_prevista_chegada < data_saida:
            raise ValidationError(
                "Campo 'data_prevista_chegada' deve ser maior ou igual a 'data_saida'.",
                details={"data_prevista_chegada": "Data anterior a data de saida."},
            )

    @classmethod
    def _contar(cls, model: Any, coluna: Any, valor: str) -> int:
        """Conta registros de um modelo filtrados por uma coluna."""
        total = db.session.execute(
            select(func.count())
            .select_from(model)
            .where(coluna == valor, filtro_organizacao(model.organizacao_id))
        ).scalar_one()
        return int(total)

    @classmethod
    def _contar_pedidos(cls, embarque_id: str) -> int:
        """Quantidade de pedidos vinculados ao embarque."""
        total = db.session.execute(
            select(func.count())
            .select_from(embarque_pedido)
            .where(
                embarque_pedido.c.embarque_id == embarque_id,
                filtro_organizacao(embarque_pedido.c.organizacao_id),
            )
        ).scalar_one()
        return int(total)
