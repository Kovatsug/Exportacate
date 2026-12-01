"""Servico de Documento de Exportacao."""

from __future__ import annotations

from typing import Any, cast

from sqlalchemy import func, select

from app import db
from app.auth.escopo import buscar_escopado, filtro_organizacao
from app.exceptions import ConflictError, NotFoundError, ValidationError
from app.models import DocumentoExportacao, Embarque
from app.models.enums import StatusEmbarque, TipoDocumentoExportacao
from app.schemas.validation import get_date, get_enum, get_str, get_url, reject_unknown
from app.serializers import serialize_documento
from app.services.base import BaseService
from app.utils.query import apply_sort, paginate

CAMPOS = {
    "embarque_id",
    "tipo",
    "numero",
    "data_emissao",
    "data_validade",
    "arquivo_url",
}

ORDENACAO = {
    "data_emissao": DocumentoExportacao.data_emissao,
    "tipo": DocumentoExportacao.tipo,
    "numero": DocumentoExportacao.numero,
    "created_at": DocumentoExportacao.created_at,
}


class DocumentoService(BaseService):
    """Regras de negocio do documento de exportacao."""

    model = DocumentoExportacao

    #: Documentos sao dados de escopo organizacao.
    escopo_fazenda = False

    @classmethod
    def _numero_em_uso(
        cls, tipo: TipoDocumentoExportacao, numero: str, ignorar_id: str | None = None
    ) -> bool:
        consulta = select(DocumentoExportacao.id).where(
            DocumentoExportacao.tipo == tipo,
            DocumentoExportacao.numero == numero,
            DocumentoExportacao.organizacao_id == cls.organizacao_id(),
        )
        if ignorar_id:
            consulta = consulta.where(DocumentoExportacao.id != ignorar_id)
        return db.session.execute(consulta).first() is not None

    @classmethod
    def _validar_embarque_em_preparacao(cls, embarque: Embarque) -> None:
        """Garante que o embarque ainda esteja em PREPARACAO.

        Regra de dominio: a documentacao de uma carga despachada e historico
        e nao pode ser criada, alterada, transferida ou removida.
        """
        if embarque.status == StatusEmbarque.PREPARACAO:
            return
        raise ConflictError(
            "O embarque ja saiu: a documentacao da carga despachada e imutavel.",
            details={"status": embarque.status.value},
        )

    @classmethod
    def listar(
        cls,
        *,
        embarque_id: str | None = None,
        tipo: str | None = None,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        order: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        consulta = cls.base_query()

        if embarque_id:
            consulta = consulta.where(DocumentoExportacao.embarque_id == embarque_id.strip())
        if tipo:
            consulta = consulta.where(
                DocumentoExportacao.tipo
                == cast(
                    TipoDocumentoExportacao,
                    get_enum({"tipo": tipo}, "tipo", TipoDocumentoExportacao),
                )
            )

        consulta = apply_sort(
            consulta,
            DocumentoExportacao,
            ORDENACAO,
            sort=sort,
            order=order,
            default="data_emissao",
        )
        itens, meta = paginate(consulta, page, per_page)
        return [serialize_documento(documento) for documento in itens], meta

    @classmethod
    def obter(cls, documento_id: str) -> dict[str, Any]:
        documento = cls.get_or_404(documento_id, message="Documento nao encontrado.")
        return serialize_documento(documento)

    @classmethod
    def criar(cls, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        embarque_id = get_str(dados, "embarque_id", max_length=36)
        embarque = buscar_escopado(Embarque, embarque_id)
        if embarque is None:
            raise NotFoundError("Embarque nao encontrado.", details={"embarque_id": "Inexistente."})
        cls._validar_embarque_em_preparacao(embarque)

        tipo = get_enum(dados, "tipo", TipoDocumentoExportacao)
        numero = get_str(dados, "numero", max_length=100)
        if cls._numero_em_uso(tipo, numero):
            raise ConflictError(
                "Ja existe um documento deste tipo com esse numero.",
                details={"numero": "Numero ja utilizado para este tipo."},
            )

        data_emissao = get_date(dados, "data_emissao")
        data_validade = get_date(dados, "data_validade", required=False, default=None)
        if data_validade is not None and data_validade < data_emissao:
            raise ValidationError(
                "A data de validade nao pode ser anterior a data de emissao.",
                details={"data_validade": "Data invalida."},
            )

        documento = DocumentoExportacao(
            organizacao_id=cls.organizacao_id(),
            embarque_id=embarque.id,
            tipo=tipo,
            numero=numero,
            data_emissao=data_emissao,
            data_validade=data_validade,
            arquivo_url=get_url(dados, "arquivo_url", required=False, default=None, max_length=500),
        )
        db.session.add(documento)
        db.session.commit()
        return serialize_documento(documento)

    @classmethod
    def atualizar(cls, documento_id: str, dados: dict[str, Any]) -> dict[str, Any]:
        reject_unknown(dados, CAMPOS)
        documento = cls.get_or_404(documento_id, message="Documento nao encontrado.")

        embarque_atual = buscar_escopado(Embarque, documento.embarque_id)
        if embarque_atual is not None:
            cls._validar_embarque_em_preparacao(embarque_atual)

        if "embarque_id" in dados:
            embarque_id = get_str(dados, "embarque_id", max_length=36)
            embarque = buscar_escopado(Embarque, embarque_id)
            if embarque is None:
                raise NotFoundError(
                    "Embarque nao encontrado.", details={"embarque_id": "Inexistente."}
                )
            # Transferir o documento para outro embarque tambem compoe a
            # carga: o destino precisa estar em PREPARACAO.
            cls._validar_embarque_em_preparacao(embarque)
            documento.embarque_id = embarque.id

        if "tipo" in dados:
            documento.tipo = get_enum(dados, "tipo", TipoDocumentoExportacao)
        if "numero" in dados:
            documento.numero = get_str(dados, "numero", max_length=100)
        if (
            documento.tipo is not None
            and documento.numero
            and cls._numero_em_uso(documento.tipo, documento.numero, ignorar_id=documento.id)
        ):
            raise ConflictError(
                "Ja existe um documento deste tipo com esse numero.",
                details={"numero": "Numero ja utilizado para este tipo."},
            )

        if "data_emissao" in dados:
            documento.data_emissao = get_date(dados, "data_emissao")
        if "data_validade" in dados:
            documento.data_validade = get_date(dados, "data_validade", required=False, default=None)
        if documento.data_validade is not None and documento.data_validade < documento.data_emissao:
            raise ValidationError(
                "A data de validade nao pode ser anterior a data de emissao.",
                details={"data_validade": "Data invalida."},
            )
        if "arquivo_url" in dados:
            documento.arquivo_url = get_url(
                dados, "arquivo_url", required=False, default=None, max_length=500
            )

        db.session.commit()
        return serialize_documento(documento)

    @classmethod
    def excluir(cls, documento_id: str) -> None:
        """Exclui um documento (bloqueado depois que o embarque saiu)."""
        documento = cls.get_or_404(documento_id, message="Documento nao encontrado.")
        embarque = buscar_escopado(Embarque, documento.embarque_id)
        if embarque is not None:
            cls._validar_embarque_em_preparacao(embarque)
        db.session.delete(documento)
        db.session.commit()

    @classmethod
    def obter_embarque(cls, documento_id: str) -> dict[str, Any]:
        from app.serializers import serialize_embarque

        documento = cls.get_or_404(documento_id, message="Documento nao encontrado.")
        embarque = buscar_escopado(Embarque, documento.embarque_id)
        if embarque is None:
            raise NotFoundError("Embarque nao encontrado.")
        return serialize_embarque(embarque)

    @classmethod
    def contar_por_embarque(cls) -> dict[str, int]:
        return dict(
            db.session.execute(
                select(DocumentoExportacao.embarque_id, func.count())
                .where(filtro_organizacao(DocumentoExportacao.organizacao_id))
                .group_by(DocumentoExportacao.embarque_id)
            ).all()
        )
