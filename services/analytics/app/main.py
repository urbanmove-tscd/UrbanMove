"""Microservicio Analytics.

Responsabilidad: consultas agregadas de demanda, flota, reservas, viajes,
mantenimiento y recolocación a partir de los data marts. Alimenta el dashboard.

Su almacenamiento propio es la capa CURATED del Data Lake (la escribe la
Lambda datamart_builder). Analytics no usa el Data Lake como base de datos
transaccional ni lee las bases de datos de otros servicios.

Estructura hexagonal:
- domain/model.py       -> Mart, estados, errores
- service.py            -> cálculo de indicadores (solo usa los puertos)
- ports/ports.py        -> MartRepository, FailedEventsMonitor
- api.py                -> entrada: endpoints REST
- adapters/marts.py     -> salida: S3 (curated/) o carpeta local
- adapters/dlq.py       -> salida: tamaño de la dead-letter queue (SQS)

Configuración:
- MARTS_DIR          carpeta local con curated/ (tests y pruebas sin LocalStack)
- DATALAKE_BUCKET    bucket S3 del Data Lake (por defecto urbanmove-datalake)
- AWS_ENDPOINT_URL   si está definida se usa S3/SQS (LocalStack)
- MARTS_CACHE_SECONDS segundos de caché de cada data mart (por defecto 15)
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from urbanmove_common.logging_utils import add_correlation_middleware, get_logger

from .adapters.dlq import NoDeadLetterMonitor, SqsDeadLetterMonitor
from .adapters.marts import LocalMartRepository, S3MartRepository
from .api import SERVICE_NAME, router
from .service import AnalyticsService

logger = get_logger(SERVICE_NAME)


def build_service() -> AnalyticsService:
    cache_seconds = float(os.getenv("MARTS_CACHE_SECONDS", "15"))
    if os.getenv("MARTS_DIR") or not os.getenv("AWS_ENDPOINT_URL"):
        root = os.getenv("MARTS_DIR", "marts")
        logger.info(f"leyendo data marts de la carpeta local {root}")
        return AnalyticsService(LocalMartRepository(root), NoDeadLetterMonitor(), cache_seconds)
    return AnalyticsService(S3MartRepository(), SqsDeadLetterMonitor(), cache_seconds)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.analytics_service = build_service()
    yield


app = FastAPI(
    title="UrbanMove - Analytics",
    version="1.0.0",
    description="Consultas agregadas de demanda, flota, reservas, viajes, mantenimiento y recolocación a partir de los data marts. Alimenta el dashboard.",
    lifespan=lifespan,
)
add_correlation_middleware(app, logger)

app.include_router(router)
