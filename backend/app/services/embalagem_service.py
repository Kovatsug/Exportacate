"""Servico de dominio de Embalagens.

Regras de negocio implementadas (ver `docs/API.md`):

- uma embalagem pertence a um embarque existente (404 caso contrario);
- `quantidade_unidades` so e aceito para embalagens do tipo `PALETE` (400);
- somente lotes APROVADOS na ultima inspecao podem ser embalados (422);
- a quantidade de um lote nao pode ultrapassar a quantidade colhida nem o
  saldo disponivel do lote (422);
- `peso_total_kg` e SEMPRE recalculado como a soma das quantidades dos lotes
  da embalagem; se o caller informar um valor divergente, a operacao falha
  com 422 informando o valor correto;
- a exclusao de uma embalagem e bloqueada (409) quando o embarque ja saiu
  (status diferente de `PREPARACAO`).

O servico nao conhece HTTP: recebe dados ja validados e devolve modelos
SQLAlchemy (ou dicionarios de apoio) prontos para serializacao.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app import db
from app.auth.escopo import buscar_escopado, buscar_escopado_para_atualizar, filtro_organizacao
from app.exceptions import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.models.associations import lote_embalagem
from app.models.embalagem import Embalagem
from app.models.embarque import Embarque
from app.models.enums import StatusEmbarque, TipoEmbalagem
from app.models.lote_colheita import LoteColheita
from app.serializers import data_iso, numero
from app.services.base import BaseService
from app.services.quantidades import (
    lote_esta_aprovado,
    peso_total_embalagem,
    peso_total_embarque,
    quantidade_atendida_embarque,
    quantidade_disponivel,
    status_qualidade,
    ultima_inspecao,
)
from app.utils.query import apply_sort, paginate

#: Colunas permitidas na ordenacao de embalagens.
COLUNAS_ORDENACAO = {
    "tipo": Embalagem.tipo,
    "peso_total_kg": Embalagem.peso_total_kg,
    "embarque_id": Embalagem.embarque_id,
    "created_at": Embalagem.created_at,
    "updated_at": Embalagem.updated_at,
}


class EmbalagemService(BaseService):
    """Regras de negocio de embalagens e do vinculo lote <-> embalagem."""

    model = Embalagem

    #: Embalagens sao dados de escopo organizacao.
    escopo_fazenda = False

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @classmethod
    def listar(
        cls,
        *,
        embarque_id: str | None = None,
        tipo: TipoEmbalagem | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[Embalagem], dict[str, int]]:
        """Lista embalagens paginadas com filtros e ordenacao validada."""
        stmt = cls.base_query()
        if embarque_id:
            stmt = stmt.where(Embalagem.embarque_id == embarque_id)
        if tipo is not None:
            stmt = stmt.where(Embalagem.tipo == tipo)
        stmt = apply_sort(
            stmt,
            Embalagem,
            COLUNAS_ORDENACAO,
            sort=sort,
            order=order,
            default="created_at",
        )
        return paginate(stmt, page, per_page)

    @classmethod
    def obter(cls, embalagem_id: str) -> tuple[Embalagem, dict[str, Any]]:
        """Detalhe de uma embalagem com os extras usados na serializacao."""
        embalagem = cls.get_or_404(embalagem_id, message="Embalagem nao encontrada.")
        return embalagem, cls.extras(embalagem)

    @classmethod
    def extras(cls, embalagem: Embalagem) -> dict[str, Any]:
        """Dados agregados da embalagem (lotes + rastro textual)."""
        return {
            "lotes": cls.lotes(embalagem.id),
            "rastreabilidade": cls.rastreabilidade_texto(embalagem.id),
        }

    @classmethod
    def lotes(cls, embalagem_id: str) -> list[dict[str, Any]]:
        """Lotes vinculados a embalagem (`[{lote_id, quantidade_kg}]`)."""
        return [
            {"lote_id": item["lote_id"], "quantidade_kg": item["quantidade_kg"]}
            for item in cls.lotes_detalhe(embalagem_id)
        ]

    @classmethod
    def lotes_detalhe(cls, embalagem_id: str) -> list[dict[str, Any]]:
        """Lotes vinculados com rastreabilidade (pomar, fazenda, inspecao)."""
        linhas = db.session.execute(
            select(lote_embalagem.c.lote_id, lote_embalagem.c.quantidade_kg)
            .where(
                lote_embalagem.c.embalagem_id == embalagem_id,
                filtro_organizacao(lote_embalagem.c.organizacao_id),
            )
            .order_by(lote_embalagem.c.lote_id)
        ).all()

        detalhes: list[dict[str, Any]] = []
        for lote_id, quantidade in linhas:
            lote = buscar_escopado(LoteColheita, str(lote_id))
            if lote is None:  # pragma: no cover - integridade referencial
                continue
            pomar = lote.pomar
            fazenda = pomar.fazenda if pomar is not None else None
            detalhes.append(
                {
                    "lote_id": lote.id,
                    "quantidade_kg": numero(quantidade),
                    "quantidade_colhida_kg": numero(lote.quantidade_kg),
                    "variedade": lote.variedade,
                    "pomar_id": lote.pomar_id,
                    "pomar_variedade": pomar.variedade if pomar is not None else None,
                    "fazenda_id": pomar.fazenda_id if pomar is not None else None,
                    "fazenda_nome": fazenda.nome if fazenda is not None else None,
                    "ultima_inspecao": cls._inspecao_payload(lote.id),
                }
            )
        return detalhes

    @classmethod
    def rastreabilidade_texto(cls, embalagem_id: str) -> str:
        """Rastro textual resumido: lote -> pomar -> fazenda."""
        partes = []
        for item in cls.lotes_detalhe(embalagem_id):
            partes.append(
                f"Lote {item['lote_id']} ({item['variedade']}) | "
                f"Pomar: {item['pomar_variedade'] or '-'} | "
                f"Fazenda: {item['fazenda_nome'] or '-'}"
            )
        return "; ".join(partes)

    @classmethod
    def rastreabilidade(cls, embalagem_id: str) -> dict[str, Any]:
        """Dados completos de rastreabilidade (embalagem, lotes e embarque)."""
        embalagem = cls.get_or_404(embalagem_id, message="Embalagem nao encontrada.")
        embarque = buscar_escopado(Embarque, embalagem.embarque_id)
        return {
            "embalagem": embalagem,
            "lotes": cls.lotes_detalhe(embalagem.id),
            "embarque": embarque,
        }

    # ------------------------------------------------------------------
    # Escrita
    # ------------------------------------------------------------------
    @classmethod
    def criar(cls, payload: dict[str, Any]) -> tuple[Embalagem, dict[str, Any]]:
        """Cria uma embalagem e (opcionalmente) vincula lotes."""
        embarque = buscar_escopado(Embarque, payload["embarque_id"])
        if embarque is None:
            raise NotFoundError(
                "Embarque nao encontrado.",
                details={"embarque_id": "Embarque inexistente."},
            )
        cls._validar_embarque_em_preparacao(embarque)

        tipo: TipoEmbalagem = payload["tipo"]
        cls._validar_quantidade_unidades(tipo, payload.get("quantidade_unidades"))

        embalagem = Embalagem(
            organizacao_id=cls.organizacao_id(),
            embarque_id=embarque.id,
            tipo=tipo,
            peso_total_kg=Decimal("0.00"),
            quantidade_unidades=payload.get("quantidade_unidades"),
        )
        db.session.add(embalagem)
        db.session.flush()

        # Ordem estavel de travamento: os lotes sao bloqueados em ordem de
        # id, evitando deadlock entre duas operacoes que empacotam varios
        # lotes ao mesmo tempo.
        itens = sorted(payload.get("lotes") or [], key=lambda item: str(item["lote_id"]))
        for item in itens:
            cls._vincular_lote(embalagem.id, item["lote_id"], item["quantidade_kg"])

        peso = peso_total_embalagem(embalagem.id)
        cls._validar_peso_informado(payload.get("peso_total_kg"), peso)
        embalagem.peso_total_kg = peso
        cls._validar_quantidade_atendida(embalagem.embarque_id)
        db.session.commit()
        return embalagem, cls.extras(embalagem)

    @classmethod
    def atualizar(
        cls, embalagem_id: str, payload: dict[str, Any]
    ) -> tuple[Embalagem, dict[str, Any]]:
        """Atualiza os campos editaveis de uma embalagem."""
        embalagem = cls.get_or_404(embalagem_id, message="Embalagem nao encontrada.")
        cls._validar_embarque_em_preparacao(cls._embalagem_embarque(embalagem))

        tipo = payload.get("tipo", embalagem.tipo)
        unidades = payload.get("quantidade_unidades", embalagem.quantidade_unidades)
        cls._validar_quantidade_unidades(tipo, unidades)

        if "tipo" in payload:
            embalagem.tipo = tipo
        if "quantidade_unidades" in payload:
            embalagem.quantidade_unidades = payload["quantidade_unidades"]

        peso = peso_total_embalagem(embalagem.id)
        cls._validar_peso_informado(payload.get("peso_total_kg"), peso)
        embalagem.peso_total_kg = peso
        cls._validar_quantidade_atendida(embalagem.embarque_id)
        db.session.commit()
        return embalagem, cls.extras(embalagem)

    @classmethod
    def excluir(cls, embalagem_id: str) -> None:
        """Exclui uma embalagem (bloqueado se o embarque ja saiu)."""
        embalagem = cls.get_or_404(embalagem_id, message="Embalagem nao encontrada.")
        cls._validar_embarque_em_preparacao(cls._embalagem_embarque(embalagem))
        db.session.execute(
            lote_embalagem.delete().where(lote_embalagem.c.embalagem_id == embalagem.id)
        )
        db.session.delete(embalagem)
        db.session.commit()

    @classmethod
    def adicionar_lote(
        cls, embalagem_id: str, lote_id: str, quantidade: Decimal
    ) -> tuple[Embalagem, dict[str, Any]]:
        """Adiciona (ou atualiza) um lote na embalagem e recalcula o peso."""
        embalagem = cls.get_or_404(embalagem_id, message="Embalagem nao encontrada.")
        cls._validar_embarque_em_preparacao(cls._embalagem_embarque(embalagem))
        cls._vincular_lote(embalagem.id, lote_id, quantidade)
        cls._recalcular_peso(embalagem)
        db.session.commit()
        return embalagem, cls.extras(embalagem)

    @classmethod
    def remover_lote(cls, embalagem_id: str, lote_id: str) -> tuple[Embalagem, dict[str, Any]]:
        """Remove o vinculo entre a embalagem e o lote e recalcula o peso."""
        embalagem = cls.get_or_404(embalagem_id, message="Embalagem nao encontrada.")
        cls._validar_embarque_em_preparacao(cls._embalagem_embarque(embalagem))
        lote = buscar_escopado(LoteColheita, lote_id)
        if lote is None:
            raise NotFoundError("Lote nao encontrado.", details={"lote_id": "Lote inexistente."})
        if cls._quantidade_vinculada(embalagem.id, lote.id) is None:
            raise NotFoundError(
                "Lote nao vinculado a esta embalagem.",
                details={"lote_id": "Vinculo inexistente."},
            )
        db.session.execute(
            lote_embalagem.delete().where(
                lote_embalagem.c.embalagem_id == embalagem.id,
                lote_embalagem.c.lote_id == lote.id,
            )
        )
        db.session.flush()
        cls._recalcular_peso(embalagem)
        db.session.commit()
        return embalagem, cls.extras(embalagem)

    # ------------------------------------------------------------------
    # Regras internas
    # ------------------------------------------------------------------
    @classmethod
    def _vincular_lote(cls, embalagem_id: str, lote_id: str, quantidade: Decimal) -> None:
        """Valida e grava (ou atualiza) o vinculo lote <-> embalagem.

        A linha do lote e **bloqueada** (`SELECT ... FOR UPDATE`) antes de
        calcular o saldo disponivel: sem o lock, duas requisicoes
        simultaneas que embalassem o mesmo lote leriam a mesma soma
        (quantidade ja embalada) e as duas passariam na validacao — o lote
        seria embarcado com mais kg do que foi colhido.
        """
        lote = buscar_escopado_para_atualizar(LoteColheita, lote_id)
        if lote is None:
            raise NotFoundError("Lote nao encontrado.", details={"lote_id": "Lote inexistente."})

        quantidade = Decimal(str(quantidade))
        if quantidade <= 0:
            raise BusinessRuleError(
                "A quantidade do lote deve ser maior que zero.",
                details={"quantidade_kg": "Valor deve ser maior que zero."},
            )

        if not lote_esta_aprovado(lote.id):
            raise BusinessRuleError(
                "Somente lotes APROVADOS na ultima inspecao podem ser embalados.",
                details={"lote_id": f"Status de qualidade atual: {status_qualidade(lote.id)}."},
            )

        atual = cls._quantidade_vinculada(embalagem_id, lote.id) or Decimal("0")
        disponivel = quantidade_disponivel(lote.id)
        if quantidade > disponivel + atual:
            raise BusinessRuleError(
                "A quantidade ultrapassa o saldo disponivel do lote.",
                details={
                    "quantidade_kg": (
                        f"Quantidade colhida: {numero(lote.quantidade_kg):.2f} kg; "
                        f"disponivel: {numero(disponivel):.2f} kg."
                    )
                },
            )

        existente = db.session.execute(
            select(lote_embalagem.c.quantidade_kg).where(
                lote_embalagem.c.embalagem_id == embalagem_id,
                lote_embalagem.c.lote_id == lote.id,
                filtro_organizacao(lote_embalagem.c.organizacao_id),
            )
        ).first()
        if existente is None:
            db.session.execute(
                lote_embalagem.insert().values(
                    embalagem_id=embalagem_id,
                    lote_id=lote.id,
                    organizacao_id=cls.organizacao_id(),
                    quantidade_kg=quantidade,
                )
            )
        else:
            db.session.execute(
                lote_embalagem.update()
                .where(
                    lote_embalagem.c.embalagem_id == embalagem_id,
                    lote_embalagem.c.lote_id == lote.id,
                )
                .values(quantidade_kg=quantidade)
            )
        db.session.flush()

    @classmethod
    def _quantidade_vinculada(cls, embalagem_id: str, lote_id: str) -> Decimal | None:
        """Quantidade do lote na embalagem (`None` quando nao vinculado)."""
        linha = db.session.execute(
            select(lote_embalagem.c.quantidade_kg).where(
                lote_embalagem.c.embalagem_id == embalagem_id,
                lote_embalagem.c.lote_id == lote_id,
                filtro_organizacao(lote_embalagem.c.organizacao_id),
            )
        ).first()
        if linha is None:
            return None
        return Decimal(str(linha[0]))

    @classmethod
    def _recalcular_peso(cls, embalagem: Embalagem) -> None:
        """Recalcula e persiste `peso_total_kg` a partir dos lotes."""
        db.session.flush()
        embalagem.peso_total_kg = peso_total_embalagem(embalagem.id)
        cls._validar_quantidade_atendida(embalagem.embarque_id)

    @classmethod
    def _embalagem_embarque(cls, embalagem: Embalagem) -> Embarque | None:
        """Embarque da embalagem (`None` quando o vinculo nao existe mais)."""
        return buscar_escopado(Embarque, embalagem.embarque_id)

    @classmethod
    def _validar_embarque_em_preparacao(cls, embarque: Embarque | None) -> None:
        """A composicao da carga so pode mudar enquanto o embarque nao saiu.

        Depois do despacho, o peso e o conteudo da carga sao o historico do
        embarque: altera-los quebraria a rastreabilidade.
        """
        if embarque is None or embarque.status == StatusEmbarque.PREPARACAO:
            return
        raise ConflictError(
            "Nao e possivel alterar a composicao de uma embalagem de um embarque que ja saiu.",
            details={"status": embarque.status.value},
        )

    @classmethod
    def _validar_quantidade_atendida(cls, embarque_id: str) -> None:
        """A quantidade atendida do embarque nao pode passar do peso embalado."""
        peso_embarcado = Decimal(str(peso_total_embarque(embarque_id)))
        atendido = Decimal(str(quantidade_atendida_embarque(embarque_id)))
        if atendido > peso_embarcado:
            raise BusinessRuleError(
                "A quantidade atendida do embarque passaria a ser maior que o peso embalado.",
                details={
                    "peso_total_kg": (
                        f"Peso total embalado: {numero(peso_embarcado):.2f} kg; "
                        f"quantidade atendida: {numero(atendido):.2f} kg."
                    )
                },
            )

    @classmethod
    def _validar_peso_informado(cls, informado: Decimal | None, calculado: Decimal) -> None:
        """Compara o peso informado pelo caller com o peso calculado."""
        if informado is None:
            return
        if Decimal(str(informado)) != Decimal(str(calculado)):
            raise BusinessRuleError(
                "peso_total_kg e sempre recalculado a partir da soma das quantidades dos lotes.",
                details={"peso_total_kg": f"Valor correto: {numero(calculado):.2f}."},
            )

    @classmethod
    def _validar_quantidade_unidades(
        cls, tipo: TipoEmbalagem, quantidade_unidades: int | None
    ) -> None:
        """`quantidade_unidades` so existe para embalagens do tipo PALETE."""
        if quantidade_unidades is not None and tipo != TipoEmbalagem.PALETE:
            raise ValidationError(
                "Campo 'quantidade_unidades' so e aceito para embalagens do tipo PALETE.",
                details={"quantidade_unidades": "Invalido para o tipo CAIXA."},
            )

    @classmethod
    def _inspecao_payload(cls, lote_id: str) -> dict[str, Any] | None:
        """Ultima inspecao de qualidade do lote (`None` quando nao inspecionado)."""
        inspecao = ultima_inspecao(lote_id)
        if inspecao is None:
            return None
        inspetor = inspecao.inspetor
        return {
            "id": inspecao.id,
            "resultado": inspecao.resultado.value,
            "classificacao": inspecao.classificacao,
            "percentual_defeitos": numero(inspecao.percentual_defeitos),
            "data_inspecao": data_iso(inspecao.data_inspecao),
            "inspetor_id": inspecao.inspetor_id,
            "inspetor_nome": inspetor.nome if inspetor is not None else None,
        }
