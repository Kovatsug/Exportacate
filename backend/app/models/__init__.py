"""Models package - SQLAlchemy entities for Exportacate.

Entities (11 de dominio + 7 de identidade/tenancy):
- Fazenda
- Pomar
- LoteColheita
- InspecaoQualidade
- InspecaoAtribuicao
- Embalagem
- Embarque
- ClienteImportador
- Pedido
- DocumentoExportacao
- Pagamento
- Funcionario
- Organizacao
- Usuario
- Papel
- UsuarioOrganizacao
- UsuarioFazenda
- Sessao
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
    StatusAtribuicao,
    StatusEmbarque,
    StatusPagamento,
    TipoDocumentoExportacao,
    TipoEmbalagem,
)

# Import entities (they use Base from .base)
from .fazenda import Fazenda
from .funcionario import Funcionario
from .inspecao_atribuicao import InspecaoAtribuicao
from .inspecao_qualidade import InspecaoQualidade
from .lote_colheita import LoteColheita
from .organizacao import Organizacao
from .pagamento import Pagamento
from .papel import Papel
from .pedido import Pedido
from .pomar import Pomar
from .sessao import Sessao
from .usuario import Usuario
from .usuario_fazenda import UsuarioFazenda
from .usuario_organizacao import UsuarioOrganizacao
from .usuario_plataforma import UsuarioPlataforma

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
    "StatusAtribuicao",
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
    "InspecaoAtribuicao",
    "Embalagem",
    "Embarque",
    "ClienteImportador",
    "Pedido",
    "DocumentoExportacao",
    "Pagamento",
    "Funcionario",
    # Identidade e tenancy
    "Organizacao",
    "Usuario",
    "Papel",
    "UsuarioOrganizacao",
    "UsuarioFazenda",
    "UsuarioPlataforma",
    "Sessao",
]
