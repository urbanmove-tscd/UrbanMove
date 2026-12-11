"""Validación de eventos para la capa trusted.

Comprueba la envoltura común (docs/eventos.md, sección 1) y los campos
mínimos de `data` de cada tipo de evento (sección 2).
"""

from datetime import datetime

ENVELOPE_FIELDS = (
    "event_id",
    "event_type",
    "schema_version",
    "source",
    "timestamp",
    "correlation_id",
    "data",
)

# Campos mínimos de `data` por tipo de evento (docs/eventos.md)
REQUIRED_DATA = {
    "UserRegistered": ("user_id",),
    "VehiclePurchased": ("vehicle_id", "vehicle_type", "initial_zone"),
    "VehicleReserved": ("reservation_id", "user_id", "vehicle_id", "zone_id"),
    "ReservationCancelled": ("reservation_id", "user_id", "vehicle_id"),
    "ReservationExpired": ("reservation_id", "user_id", "vehicle_id"),
    "RideStarted": ("ride_id", "user_id", "vehicle_id", "origin_zone"),
    "RideFinished": ("ride_id", "user_id", "vehicle_id", "origin_zone", "destination_zone", "duration_min"),
    "VehicleBatteryLow": ("vehicle_id", "battery_level"),
    "VehicleWithdrawnForMaintenance": ("order_id", "vehicle_id"),
    "VehicleReturnedToService": ("order_id", "vehicle_id"),
    "DemandHotspotDetected": ("zone_id", "vehicle_type"),
    "RelocationOrderCreated": ("order_id", "from_zone", "to_zone", "vehicle_type", "quantity"),
    "RelocationOrderCompleted": ("order_id", "from_zone", "to_zone", "vehicle_ids"),
}


def validate(event) -> list[str]:
    """Devuelve la lista de problemas encontrados (vacía si el evento es válido)."""
    if not isinstance(event, dict):
        return ["el mensaje no es un objeto JSON"]

    errors = [f"falta '{field}'" for field in ENVELOPE_FIELDS if event.get(field) in (None, "")]
    if errors:
        return errors

    event_type = event["event_type"]
    if event_type not in REQUIRED_DATA:
        return [f"tipo de evento desconocido: {event_type}"]
    if not isinstance(event["data"], dict):
        return ["'data' debe ser un objeto"]
    try:
        int(event["schema_version"])
    except (TypeError, ValueError):
        errors.append("'schema_version' debe ser un número")

    try:
        datetime.fromisoformat(str(event["timestamp"]))
    except ValueError:
        errors.append("'timestamp' no es una fecha ISO-8601")

    errors += [f"falta data.{field}" for field in REQUIRED_DATA[event_type] if field not in event["data"]]
    return errors
