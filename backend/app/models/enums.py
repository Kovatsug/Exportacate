"""Enumerations used across the domain models."""

import enum


class ResultadoInspecao(str, enum.Enum):
    """Resultado da inspeção de qualidade."""

    APROVADO = "APROVADO"
    REPROVADO = "REPROVADO"


class StatusEmbarque(str, enum.Enum):
    """Status do embarque de exportação."""

    PREPARACAO = "PREPARACAO"
    EM_TRANSITO = "EM_TRANSITO"
    ENTREGUE = "ENTREGUE"
    CANCELADO = "CANCELADO"


class StatusPagamento(str, enum.Enum):
    """Status do pagamento."""

    PENDENTE = "PENDENTE"
    PAGO = "PAGO"
    ATRASADO = "ATRASADO"


class CargoFuncionario(str, enum.Enum):
    """Cargo do funcionário na empresa."""

    INSPECTOR = "INSPECTOR"
    RESPONSAVEL_EMBARQUE = "RESPONSAVEL_EMBARQUE"
    OUTRO = "OUTRO"


class TipoEmbalagem(str, enum.Enum):
    """Tipo de embalagem."""

    CAIXA = "CAIXA"
    PALETE = "PALETE"


class TipoDocumentoExportacao(str, enum.Enum):
    """Tipo de documento de exportação."""

    CERTIFICADO_FITOSSANITARIO = "CERTIFICADO_FITOSSANITARIO"
    INVOICE = "INVOICE"
    NOTA_FISCAL = "NOTA_FISCAL"
