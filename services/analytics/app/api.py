"""Adaptador de entrada: endpoints REST de analytics.

Solo traduce HTTP <-> dominio. La lógica está en service.py.

- GET /health
- GET /marts                    -> data marts disponibles y cuándo se generaron
- GET /marts/{name}             -> filas de un data mart
- GET /kpis/overview            -> todos los indicadores (lo usa el dashboard)
- GET /kpis/fleet | /kpis/demand?zone=&vehicle_type=&status= | /kpis/reservations
  /kpis/rides | /kpis/maintenance | /kpis/operations | /kpis/users | /kpis/system

Códigos: 404 data mart desconocido o aún no generado; 503 Data Lake no accesible.
"""

from fastapi import APIRouter, HTTPException, Request

from .domain.model import Mart, MartNotFound, StorageUnavailable
from .service import AnalyticsService

SERVICE_NAME = "analytics"

router = APIRouter()


def _service(request: Request) -> AnalyticsService:
    return request.app.state.analytics_service


def _safe(fn):
    try:
        return fn()
    except MartNotFound as exc:
        raise HTTPException(status_code=404, detail=f"Data mart no disponible: {exc}") from exc
    except StorageUnavailable as exc:
        raise HTTPException(status_code=503, detail="Data Lake no accesible, inténtalo más tarde") from exc


@router.get("/health")
def health(request: Request):
    try:
        _service(request).check_health()
        return {"status": "ok", "service": SERVICE_NAME}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"datalake error: {exc}") from exc


@router.get("/marts")
def list_marts(request: Request):
    return _safe(_service(request).list_marts)


@router.get("/marts/{name}", response_model=Mart)
def get_mart(name: str, request: Request):
    return _safe(lambda: _service(request).get_mart(name))


@router.get("/kpis/overview")
def overview(request: Request):
    return _safe(_service(request).overview)


@router.get("/kpis/fleet")
def fleet(request: Request):
    return _safe(_service(request).fleet)


@router.get("/kpis/demand")
def demand(
    request: Request, zone: str | None = None, vehicle_type: str | None = None, status: str | None = None
):
    return _safe(lambda: _service(request).demand(zone, vehicle_type, status))


@router.get("/kpis/reservations")
def reservations(request: Request):
    return _safe(_service(request).reservations)


@router.get("/kpis/rides")
def rides(request: Request):
    return _safe(_service(request).rides)


@router.get("/kpis/maintenance")
def maintenance(request: Request):
    return _safe(_service(request).maintenance)


@router.get("/kpis/operations")
def operations(request: Request):
    return _safe(_service(request).operations)


@router.get("/kpis/users")
def users(request: Request):
    return _safe(_service(request).users)


@router.get("/kpis/system")
def system(request: Request):
    return _safe(_service(request).system)
