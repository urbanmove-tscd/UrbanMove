"""Data marts de UrbanMove.

Funciones puras: reciben una lista de eventos (formato de docs/eventos.md)
y devuelven una tabla agregada (lista de diccionarios).
No saben nada de S3: eso lo hará handler.py.
"""

from collections import defaultdict
from datetime import datetime


def build_viajes(events: list[dict]) -> list[dict]:
    """Viajes por zona de origen, zona de destino y hora: número y duración media."""
    # date -> (origin_zone, destination_zone, hour) -> {"rides": n, "total_min": m}
    groups = defaultdict(lambda: {"rides": 0, "total_min": 0.0})

    for event in events:
        if event["event_type"] != "RideFinished":
            continue

        data = event["data"]
        hour = datetime.fromisoformat(event["timestamp"]).hour
        key = (data["origin_zone"], data["destination_zone"], hour)
        groups[key]["rides"] += 1
        groups[key]["total_min"] += data["duration_min"]

    rows = []
    for (origin, destination, hour), acc in groups.items():
        rows.append(
            {
                "origin_zone": origin,
                "destination_zone": destination,
                "hour": hour,
                "rides": acc["rides"],
                "avg_duration_min": round(acc["total_min"] / acc["rides"], 2),
            }
        )
    return rows


RESERVATION_COUNTERS = {
    "VehicleReserved": "created",
    "ReservationCancelled": "cancelled",
    "ReservationExpired": "expired",
}


def build_reservas(events: list[dict]) -> list[dict]:
    """Reservas por zona: creadas, canceladas, caducadas y % que no se llegan a usar."""
    # zona -> {"created": n, "cancelled": n, "expired": n}
    groups = defaultdict(lambda: {"created": 0, "cancelled": 0, "expired": 0})

    for event in events:
        counter = RESERVATION_COUNTERS.get(event["event_type"])
        if counter is None:
            continue

        zone = event["data"]["zone_id"]
        groups[zone][counter] += 1

    rows = []
    for zone, acc in groups.items():
        unused = acc["cancelled"] + acc["expired"]
        unused_pct = round(unused / acc["created"] * 100, 1) if acc["created"] else 0.0
        rows.append({"zone_id": zone, **acc, "unused_pct": unused_pct})
    return rows


USER_COUNTERS = {
    "VehicleReserved": "reservations",
    "RideStarted": "rides",
    "ReservationCancelled": "cancellations",
}
ACTIVITY_EVENTS = {"VehicleReserved", "RideStarted"}


def build_usuarios(events: list[dict]) -> list[dict]:
    """Actividad por usuario: reservas, viajes, cancelaciones y última actividad."""
    groups = defaultdict(lambda: {"reservations": 0, "rides": 0, "cancellations": 0, "last_activity": ""})
    # user_id -> {"reservations": n, "rides": n, "cancellations": n, "last_activity": timestamp}

    for event in events:
        counter = USER_COUNTERS.get(event["event_type"])
        if counter is None:
            continue

        user = event["data"]["user_id"]
        groups[user][counter] += 1
        groups[user]["last_activity"] = max(groups[user]["last_activity"], event["timestamp"])

    rows = [{"user_id": user, **acc} for user, acc in groups.items()]
    return sorted(rows, key=lambda row: row["rides"], reverse=True)


def build_usuarios_activos(events: list[dict]) -> list[dict]:
    """Número de usuarios distintos activos cada día."""
    users_per_day = defaultdict(set)

    for event in events:
        if event["event_type"] not in ACTIVITY_EVENTS:
            continue
        day = event["timestamp"][:10]  # "2026-12-10T10:32:00+00:00" -> "2026-12-10"
        users_per_day[day].add(event["data"]["user_id"])

    return [{"date": day, "active_users": len(users)} for day, users in sorted(users_per_day.items())]


LOW_BATTERY_THRESHOLD = 20  # el mismo umbral que availability
MAINTENANCE_STATUS = {"CHARGE": "CHARGING", "REPAIR": "REPAIRING"}


def fleet_state(events: list[dict]) -> dict[str, dict]:
    """Reproduce los eventos en orden y devuelve el estado final de cada vehículo.

    vehicle_id -> {"vehicle_type": ..., "zone_id": ..., "status": ...}
    La usa build_flota y, más adelante, build_demanda.
    """
    vehicles = {}

    # Fase 1: los eventos se aplican en el orden en que ocurrieron
    for event in sorted(events, key=lambda e: e["timestamp"]):
        event_type = event["event_type"]
        data = event["data"]

        if event_type == "VehiclePurchased":
            vehicles[data["vehicle_id"]] = {
                "vehicle_type": data["vehicle_type"],
                "zone_id": data["initial_zone"],
                "status": "AVAILABLE",
            }
            continue

        if event_type == "RelocationOrderCompleted":
            for vehicle_id in data["vehicle_ids"]:
                if vehicle_id in vehicles:
                    vehicles[vehicle_id]["zone_id"] = data["to_zone"]
            continue

        # El resto de eventos afectan a un único vehículo
        vehicle = vehicles.get(data.get("vehicle_id"))
        if vehicle is None:
            continue  # evento de un vehículo que no conocemos (o que no es de flota)

        if event_type == "VehicleReserved":
            vehicle["status"] = "RESERVED"
        elif event_type in ("ReservationCancelled", "ReservationExpired"):
            if vehicle["status"] == "RESERVED":
                vehicle["status"] = "AVAILABLE"
        elif event_type == "RideStarted":
            vehicle["status"] = "IN_USE"
        elif event_type == "RideFinished":
            vehicle["zone_id"] = data["destination_zone"]
            battery = data.get("battery_level")
            low = battery is not None and battery < LOW_BATTERY_THRESHOLD
            vehicle["status"] = "LOW_BATTERY" if low else "AVAILABLE"
        elif event_type == "VehicleBatteryLow":
            vehicle["status"] = "LOW_BATTERY"
        elif event_type == "VehicleWithdrawnForMaintenance":
            vehicle["status"] = MAINTENANCE_STATUS.get(data.get("type"), "WITHDRAWN")
        elif event_type == "VehicleReturnedToService":
            vehicle["status"] = "AVAILABLE"

    return vehicles


def build_flota(events: list[dict]) -> list[dict]:
    """Número de vehículos por zona, tipo y estado (foto del estado actual)."""
    counts = defaultdict(int)
    for vehicle in fleet_state(events).values():
        key = (vehicle["zone_id"], vehicle["vehicle_type"], vehicle["status"])
        counts[key] += 1

    return [
        {"zone_id": zone, "vehicle_type": vtype, "status": status, "vehicles": n}
        for (zone, vtype, status), n in sorted(counts.items())
    ]


def build_all(events: list[dict]) -> dict[str, list[dict]]:
    """Calcula todos los data marts a partir de la misma lista de eventos."""
    return {
        "viajes": build_viajes(events),
        "reservas": build_reservas(events),
        "usuarios": build_usuarios(events),
        "usuarios_activos": build_usuarios_activos(events),
        "flota": build_flota(events),
        # "demanda": build_demanda(events),   ← cuando la hagáis
    }
