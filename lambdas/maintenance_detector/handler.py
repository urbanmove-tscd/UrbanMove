"""Lambda de DETECCIÓN DE MANTENIMIENTO (obligatoria).

Disparador: cola SQS `urbanmove-maintenance-detector` (recibe todos los eventos).

Decide si un evento requiere una orden de mantenimiento:
- `VehicleBatteryLow`                          -> orden de recarga (CHARGE)
- `RideFinished` con battery_level < umbral    -> orden de recarga (CHARGE)
El resto de eventos se ignoran.

Y la crea con `POST {MAINTENANCE_URL}/orders`.

Tolerancia a fallos:
- Idempotente: si el vehículo ya tiene una orden abierta, maintenance
  responde 409 y se da por hecho (no se crea una segunda orden aunque el
  evento llegue duplicado o se reprocese).
- Si maintenance no responde (caído, timeout, 5xx), el mensaje se devuelve
  en `batchItemFailures`: SQS lo reintenta y, tras 3 fallos, lo manda a la
  DLQ `urbanmove-dlq`, de donde se puede reprocesar (scripts/fallos/).
"""

import json
import os

from lambda_shared.http import HttpError, call
from lambda_shared.logs import log

FUNCTION = "maintenance_detector"


def decide(event: dict, threshold: int) -> dict | None:
    """Devuelve la orden a crear ({vehicle_id, type, reason}) o None."""
    event_type = event.get("event_type")
    data = event.get("data") or {}

    if event_type == "VehicleBatteryLow":
        return {
            "vehicle_id": data["vehicle_id"],
            "type": "CHARGE",
            "reason": f"Batería baja ({data.get('battery_level')}%) detectada por telemetría",
        }
    if event_type == "RideFinished":
        battery = data.get("battery_level")
        if battery is not None and battery < threshold:
            return {
                "vehicle_id": data["vehicle_id"],
                "type": "CHARGE",
                "reason": f"Batería al {battery}% al terminar el viaje {data.get('ride_id')}",
            }
    return None


def process_record(record: dict, maintenance_url: str, threshold: int, http_call=call) -> str:
    """Devuelve 'ignored', 'created' o 'already_open'. Lanza si hay que reintentar."""
    event = json.loads(record["body"])
    order = decide(event, threshold)
    if order is None:
        return "ignored"

    correlation_id = event.get("correlation_id")
    try:
        created = http_call(
            "POST", f"{maintenance_url.rstrip('/')}/orders", body=order, correlation_id=correlation_id
        )
    except HttpError as exc:
        if exc.status == 409:
            log(
                FUNCTION,
                "INFO",
                "ya había una orden abierta",
                vehicle_id=order["vehicle_id"],
                correlation_id=correlation_id,
            )
            return "already_open"
        raise
    log(
        FUNCTION,
        "INFO",
        "orden de mantenimiento creada",
        order_id=(created or {}).get("order_id"),
        vehicle_id=order["vehicle_id"],
        correlation_id=correlation_id,
    )
    return "created"


def handler(event, context, http_call=call):
    url = os.getenv("MAINTENANCE_URL", "http://maintenance:8000")
    threshold = int(os.getenv("LOW_BATTERY_THRESHOLD", "20"))
    failures = []
    for record in event.get("Records", []):
        try:
            process_record(record, url, threshold, http_call)
        except Exception as exc:  # noqa: BLE001 - se reintenta solo ese mensaje
            log(
                FUNCTION,
                "ERROR",
                "no se pudo procesar el evento",
                message_id=record.get("messageId"),
                error=str(exc),
            )
            failures.append({"itemIdentifier": record.get("messageId")})
    return {"batchItemFailures": failures}
