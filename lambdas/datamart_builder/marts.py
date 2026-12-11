"""Data marts de UrbanMove.

Funciones puras: reciben una lista de eventos (formato de docs/eventos.md)
y devuelven una tabla agregada (lista de diccionarios).
No saben nada de S3: eso lo hará handler.py.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone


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


# ---------- Demanda (la usa la recolocación) ----------

MIN_AVAILABLE = 3  # menos de 3 disponibles...
MIN_DEMAND = 10  # ...y más de 10 reservas o viajes en la última hora -> déficit
EXCESS_AVAILABLE = 6  # 6 o más disponibles y menos demanda que vehículos -> exceso


def _parse_ts(value: str) -> datetime:
    ts = datetime.fromisoformat(value)
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def demand_events(events: list[dict]) -> list[tuple[str, str, datetime]]:
    """Intentos de uso: (zona, tipo de vehículo, momento).

    Cuenta las reservas creadas y los viajes iniciados SIN reserva previa
    (un viaje que viene de una reserva ya se contó al reservar).
    """
    vehicle_types = {
        e["data"]["vehicle_id"]: e["data"]["vehicle_type"]
        for e in events
        if e["event_type"] == "VehiclePurchased"
    }
    result = []
    for event in events:
        data = event["data"]
        if event["event_type"] == "VehicleReserved":
            vtype = data.get("vehicle_type") or vehicle_types.get(data["vehicle_id"], "UNKNOWN")
            result.append((data["zone_id"], vtype, _parse_ts(event["timestamp"])))
        elif event["event_type"] == "RideStarted" and not data.get("reservation_id"):
            vtype = vehicle_types.get(data["vehicle_id"], "UNKNOWN")
            result.append((data["origin_zone"], vtype, _parse_ts(event["timestamp"])))
    return result


def build_demanda(
    events: list[dict],
    now: datetime | None = None,
    window_minutes: int = 60,
    min_available: int = MIN_AVAILABLE,
    min_demand: int = MIN_DEMAND,
    excess_available: int = EXCESS_AVAILABLE,
) -> list[dict]:
    """Por zona y tipo: disponibles ahora, demanda en la última hora y si hay déficit o exceso.

    Regla del enunciado (8.3): una zona está en DEFICIT si tiene menos de
    `min_available` vehículos disponibles y más de `min_demand` intentos de
    uso en la última hora. Está en EXCESS si tiene `excess_available` o más
    disponibles y menos demanda que vehículos disponibles.
    """
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(minutes=window_minutes)

    available = defaultdict(int)
    for vehicle in fleet_state(events).values():
        key = (vehicle["zone_id"], vehicle["vehicle_type"])
        available[key] += 1 if vehicle["status"] == "AVAILABLE" else 0

    demand = defaultdict(int)
    for zone, vtype, ts in demand_events(events):
        if since <= ts <= now:
            demand[(zone, vtype)] += 1

    rows = []
    for zone, vtype in sorted(set(available) | set(demand)):
        n_available = available.get((zone, vtype), 0)
        n_demand = demand.get((zone, vtype), 0)
        if n_available < min_available and n_demand > min_demand:
            status = "DEFICIT"
        elif n_available >= excess_available and n_demand < n_available:
            status = "EXCESS"
        else:
            status = "OK"
        rows.append(
            {
                "zone_id": zone,
                "vehicle_type": vtype,
                "available": n_available,
                "demand_last_hour": n_demand,
                "status": status,
            }
        )
    return rows


def build_demanda_por_hora(events: list[dict]) -> list[dict]:
    """Intentos de uso por zona, tipo de vehículo y franja horaria (0-23)."""
    counts = defaultdict(int)
    for zone, vtype, ts in demand_events(events):
        counts[(zone, vtype, ts.hour)] += 1
    return [
        {"zone_id": zone, "vehicle_type": vtype, "hour": hour, "demand": n}
        for (zone, vtype, hour), n in sorted(counts.items())
    ]


# ---------- Mantenimiento ----------


def build_mantenimiento(events: list[dict], now: datetime | None = None) -> list[dict]:
    """Por vehículo: retiradas por tipo, avisos de batería baja y minutos fuera de servicio."""
    now = now or datetime.now(timezone.utc)
    vehicles = defaultdict(
        lambda: {
            "withdrawals": 0,
            "charge": 0,
            "repair": 0,
            "review": 0,
            "battery_low_alerts": 0,
            "minutes_out_of_service": 0.0,
            "out_of_service": False,
        }
    )
    withdrawn_at: dict[str, datetime] = {}

    for event in sorted(events, key=lambda e: e["timestamp"]):
        event_type, data = event["event_type"], event["data"]
        if event_type == "VehicleBatteryLow":
            vehicles[data["vehicle_id"]]["battery_low_alerts"] += 1
        elif event_type == "VehicleWithdrawnForMaintenance":
            row = vehicles[data["vehicle_id"]]
            row["withdrawals"] += 1
            kind = str(data.get("type") or data.get("reason") or "REVIEW").lower()
            if kind in ("charge", "repair", "review"):
                row[kind] += 1
            row["out_of_service"] = True
            withdrawn_at[data["vehicle_id"]] = _parse_ts(event["timestamp"])
        elif event_type == "VehicleReturnedToService":
            row = vehicles[data["vehicle_id"]]
            start = withdrawn_at.pop(data["vehicle_id"], None)
            if start is not None:
                row["minutes_out_of_service"] += (_parse_ts(event["timestamp"]) - start).total_seconds() / 60
            row["out_of_service"] = False

    # Los que siguen retirados suman hasta ahora
    for vehicle_id, start in withdrawn_at.items():
        vehicles[vehicle_id]["minutes_out_of_service"] += (now - start).total_seconds() / 60

    rows = []
    for vehicle_id, acc in sorted(vehicles.items()):
        acc["minutes_out_of_service"] = round(acc["minutes_out_of_service"], 1)
        rows.append({"vehicle_id": vehicle_id, **acc})
    return rows


# ---------- Operaciones (recolocación) ----------


def build_operaciones(events: list[dict]) -> list[dict]:
    """Una fila por orden de recolocación: trayecto, cantidad, estado y retraso al completarla."""
    orders = {}
    for event in sorted(events, key=lambda e: e["timestamp"]):
        data = event["data"]
        if event["event_type"] == "RelocationOrderCreated":
            orders[data["order_id"]] = {
                "order_id": data["order_id"],
                "from_zone": data["from_zone"],
                "to_zone": data["to_zone"],
                "vehicle_type": data["vehicle_type"],
                "quantity": data["quantity"],
                "created_at": event["timestamp"],
                "status": "CREATED",
                "completed_at": None,
                "delay_min": None,
            }
        elif event["event_type"] == "RelocationOrderCompleted" and data["order_id"] in orders:
            order = orders[data["order_id"]]
            order["status"] = "COMPLETED"
            order["completed_at"] = event["timestamp"]
            delay = data.get("delay_min")
            if delay is None:
                delay = (_parse_ts(event["timestamp"]) - _parse_ts(order["created_at"])).total_seconds() / 60
            order["delay_min"] = round(float(delay), 1)
    return list(orders.values())


def build_all(events: list[dict], now: datetime | None = None) -> dict[str, list[dict]]:
    """Calcula todos los data marts a partir de la misma lista de eventos."""
    return {
        "viajes": build_viajes(events),
        "reservas": build_reservas(events),
        "usuarios": build_usuarios(events),
        "usuarios_activos": build_usuarios_activos(events),
        "flota": build_flota(events),
        "demanda": build_demanda(events, now),
        "demanda_por_hora": build_demanda_por_hora(events),
        "mantenimiento": build_mantenimiento(events, now),
        "operaciones": build_operaciones(events),
    }
