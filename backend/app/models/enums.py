"""Enumerations used across the domain models."""

import enum


class ResultadoInspecao(enum.StrEnum):
    """Resultado da inspeção de qualidade."""

    APROVADO = "APROVADO"
    REPROVADO = "REPROVADO"


class StatusEmbarque(enum.StrEnum):
    """Status do embarque de exportação."""

    PREPARACAO = "PREPARACAO"
    EM_TRANSITO = "EM_TRANSITO"
    ENTREGUE = "ENTREGUE"
    CANCELADO = "CANCELADO"


class StatusPagamento(enum.StrEnum):
    """Status do pagamento."""

    PENDENTE = "PENDENTE"
    PAGO = "PAGO"
    ATRASADO = "ATRASADO"


class CargoFuncionario(enum.StrEnum):
    """Cargo do funcionário na empresa."""

    INSPECTOR = "INSPECTOR"
    RESPONSAVEL_EMBARQUE = "RESPONSAVEL_EMBARQUE"
    OUTRO = "OUTRO"


class TipoEmbalagem(enum.StrEnum):
    """Tipo de embalagem."""

    CAIXA = "CAIXA"
    PALETE = "PALETE"


class TipoDocumentoExportacao(enum.StrEnum):
    """Tipo de documento de exportação."""

    CERTIFICADO_FITOSSANITARIO = "CERTIFICADO_FITOSSANITARIO"
    INVOICE = "INVOICE"
    NOTA_FISCAL = "NOTA_FISCAL"


class StatusAtribuicao(enum.StrEnum):
    """Status de uma atribuição de inspeção de qualidade.

    `PENDENTE`: a inspeção foi atribuída e ainda não foi registrada.
    `CONCLUIDA`: a inspeção foi registrada pelo responsável.
    `CANCELADA`: a atribuição foi cancelada antes da conclusão.
    """

    PENDENTE = "PENDENTE"
    CONCLUIDA = "CONCLUIDA"
    CANCELADA = "CANCELADA"
