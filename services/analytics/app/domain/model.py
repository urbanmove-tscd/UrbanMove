"""Modelo de dominio de analytics.

Analytics no tiene base de datos transaccional: su almacenamiento es la capa
CURATED del Data Lake, donde la Lambda datamart_builder deja los data marts.
Analytics solo los lee, los combina en indicadores (KPIs) y los sirve por API
al dashboard. Nunca toca las bases de datos de otros microservicios.
"""

from pydantic import BaseModel

# Data marts que genera lambdas/datamart_builder (ver docs/data-lake.md)
KNOWN_MARTS = (
    "flota",
    "demanda",
    "demanda_por_hora",
    "reservas",
    "viajes",
    "usuarios",
    "usuarios_activos",
    "mantenimiento",
    "operaciones",
)

# Estados de vehículo del enunciado (sección 5)
VEHICLE_STATUSES = (
    "AVAILABLE",
    "RESERVED",
    "IN_USE",
    "LOW_BATTERY",
    "WITHDRAWN",
    "CHARGING",
    "REPAIRING",
    "READY_FOR_SERVICE",
    "RETIRED",
)


class Mart(BaseModel):
    mart: str
    generated_at: str | None = None
    events_used: int = 0
    rows: list[dict]
    stale: bool = False  # True si S3 no respondió y se sirve la última copia en caché


class MartNotFound(Exception):
    """El data mart no existe o todavía no se ha generado."""


class StorageUnavailable(Exception):
    """No se puede leer el Data Lake y no hay copia en caché."""
