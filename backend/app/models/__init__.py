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
from .associations import embarque_pedido, lote_embalagem
from .base import Base, TimestampMixin
from .cliente_importador import ClienteImportador
from .documento_exportacao import DocumentoExportacao
from .embalagem import Embalagem
from .embarque import Embarque
from .enums import (
    CargoFuncionario,
    ResultadoInspecao,
    StatusEmbarque,
    StatusPagamento,
    TipoDocumentoExportacao,
    TipoEmbalagem,
)

# Import entities (they use Base from .base)
from .fazenda import Fazenda
from .funcionario import Funcionario
from .inspecao_qualidade import InspecaoQualidade
from .lote_colheita import LoteColheita
from .pagamento import Pagamento
from .pedido import Pedido
from .pomar import Pomar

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
