"""Microservicio Availability.

Responsabilidad: Estado operativo de cada vehículo (AVAILABLE, RESERVED, IN_USE, LOW_BATTERY, WITHDRAWN, CHARGING, REPAIRING, READY_FOR_SERVICE, RETIRED) y su zona.

- GET /availability?zone=Z01, GET /vehicles/{id}
- POST /vehicles/{id}/transition (valida la máquina de estados)
- Consumidor de la cola urbanmove-availability (VehiclePurchased, VehicleReserved,
  ReservationCancelled/Expired, RideStarted/Finished, eventos de mantenimiento y recolocación).
  Sin este consumidor el estado de los vehículos nunca cambiaría al reservar o viajar.
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from urbanmove_common.consumer import SqsEventConsumer
from urbanmove_common.logging_utils import add_correlation_middleware, get_logger

from .adapters.db import SqliteVehicleRepository, init_db
from .adapters.events import SnsEventPublisher
from .api import SERVICE_NAME, router
from .service import AvailabilityService

logger = get_logger(SERVICE_NAME)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    service = AvailabilityService(
        repository=SqliteVehicleRepository(), publisher=SnsEventPublisher(source=SERVICE_NAME)
    )
    app.state.availability_service = service

    consumer = None
    if os.getenv("AWS_ENDPOINT_URL"):
        consumer = SqsEventConsumer("urbanmove-availability", service.handle_event)
        consumer.start()
    yield
    if consumer:
        consumer.stop()


app = FastAPI(
    title="UrbanMove - Availability",
    version="0.1.0",
    description="Estado operativo de cada vehículo (AVAILABLE, RESERVED, IN_USE, LOW_BATTERY, WITHDRAWN, CHARGING, REPAIRING, READY_FOR_SERVICE, RETIRED) y su zona.",
    lifespan=lifespan,
)
add_correlation_middleware(app, logger)

app.include_router(router)
