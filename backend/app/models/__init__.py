"""Models package - SQLAlchemy entities for Exportacate.

Entities (11 total):
- Fazenda
- Pomar
- LoteColheita
- InspecaoQualidade
- Embalagem
- Embarque
- ClienteImportador
- Pedido
- DocumentoExportacao
- Pagamento
- Funcionario
"""

# Import base classes first (no db dependency)
from .base import Base, TimestampMixin
from .enums import (
    ResultadoInspecao,
    StatusEmbarque,
    StatusPagamento,
    CargoFuncionario,
    TipoEmbalagem,
    TipoDocumentoExportacao,
)
from .associations import lote_embalagem, embarque_pedido

# Import entities (they use Base from .base)
from .fazenda import Fazenda
from .pomar import Pomar
from .lote_colheita import LoteColheita
from .inspecao_qualidade import InspecaoQualidade
from .embalagem import Embalagem
from .embarque import Embarque
from .cliente_importador import ClienteImportador
from .pedido import Pedido
from .documento_exportacao import DocumentoExportacao
from .pagamento import Pagamento
from .funcionario import Funcionario

# db will be imported from app when needed
# from .. import db

__all__ = [
    # Base
    "Base",
    "TimestampMixin",
    # Enums
    "ResultadoInspecao",
    "StatusEmbarque",
    "StatusPagamento",
    "CargoFuncionario",
    "TipoEmbalagem",
    "TipoDocumentoExportacao",
    # Associations
    "lote_embalagem",
    "embarque_pedido",
    # Entities
    "Fazenda",
    "Pomar",
    "LoteColheita",
    "InspecaoQualidade",
    "Embalagem",
    "Embarque",
    "ClienteImportador",
    "Pedido",
    "DocumentoExportacao",
    "Pagamento",
    "Funcionario",
]
