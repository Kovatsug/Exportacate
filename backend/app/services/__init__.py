"""Camada de servicos: regras de negocio do Exportacate.

Os servicos nao conhecem HTTP. Eles recebem dados validados, aplicam as
regras do dominio e devolvem modelos ou dicionarios prontos para serializacao.
"""

from app.services.base import BaseService

__all__ = ["BaseService"]
