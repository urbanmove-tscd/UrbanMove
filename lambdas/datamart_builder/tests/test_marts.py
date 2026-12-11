from datetime import datetime, timedelta, timezone

from handler import build_and_store
from lambda_shared.datalake import MemoryStore
from marts import (
    build_all,
    build_demanda,
    build_mantenimiento,
    build_operaciones,
    build_reservas,
    build_viajes,
)

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
_counter = 0


def ev(event_type, minutes_ago=0, **data):
    global _counter
    _counter += 1
    return {
        "event_id": f"e{_counter}",
        "event_type": event_type,
        "source": "test",
        "timestamp": (NOW - timedelta(minutes=minutes_ago)).isoformat(),
        "data": data,
    }


def buy(vehicle_id, zone, vtype="SCOOTER", minutes_ago=600):
    return ev(
        "VehiclePurchased",
        minutes_ago,
        vehicle_id=vehicle_id,
        vehicle_type=vtype,
        initial_zone=zone,
        model="X",
    )


def reserve(vehicle_id, zone, minutes_ago, user="U1", vtype="SCOOTER"):
    return ev(
        "VehicleReserved",
        minutes_ago,
        reservation_id=f"R-{vehicle_id}-{minutes_ago}",
        user_id=user,
        vehicle_id=vehicle_id,
        vehicle_type=vtype,
        zone_id=zone,
    )


def test_demanda_detecta_deficit_y_exceso():
    events = [buy("S-1", "Z01"), buy("S-2", "Z01")]  # Z01: 2 patinetes
    events += [buy(f"S-1{i}", "Z02") for i in range(8)]  # Z02: 8 patinetes
    # 11 reservas en Z01 en la última hora sobre un vehículo (se cancelan para dejarlo libre)
    for i in range(11):
        events.append(reserve("S-1", "Z01", minutes_ago=50 - i))
        events.append(
            ev(
                "ReservationCancelled",
                49 - i,
                reservation_id="x",
                user_id="U1",
                vehicle_id="S-1",
                zone_id="Z01",
            )
        )
    # Reservas antiguas (hace 2 horas) no cuentan
    events.append(reserve("S-10", "Z02", minutes_ago=120))

    rows = {(r["zone_id"], r["vehicle_type"]): r for r in build_demanda(events, NOW)}

    assert rows[("Z01", "SCOOTER")] == {
        "zone_id": "Z01",
        "vehicle_type": "SCOOTER",
        "available": 2,
        "demand_last_hour": 11,
        "status": "DEFICIT",
    }
    assert rows[("Z02", "SCOOTER")]["status"] == "EXCESS"
    assert rows[("Z02", "SCOOTER")]["demand_last_hour"] == 0


def test_viaje_con_reserva_no_cuenta_doble():
    events = [buy("S-1", "Z01"), reserve("S-1", "Z01", 10)]
    events.append(
        ev(
            "RideStarted",
            9,
            ride_id="T1",
            user_id="U1",
            vehicle_id="S-1",
            reservation_id="R",
            origin_zone="Z01",
        )
    )
    events.append(
        ev(
            "RideStarted",
            5,
            ride_id="T2",
            user_id="U2",
            vehicle_id="S-1",
            reservation_id=None,
            origin_zone="Z01",
        )
    )
    row = build_demanda(events, NOW)[0]
    assert row["demand_last_hour"] == 2  # la reserva + el viaje sin reserva


def test_mantenimiento_tiempo_fuera_de_servicio():
    events = [
        ev("VehicleBatteryLow", 100, vehicle_id="S-1", battery_level=10),
        ev("VehicleWithdrawnForMaintenance", 90, order_id="M1", vehicle_id="S-1", type="CHARGE"),
        ev("VehicleReturnedToService", 60, order_id="M1", vehicle_id="S-1"),
        ev("VehicleWithdrawnForMaintenance", 30, order_id="M2", vehicle_id="S-2", type="REPAIR"),
    ]
    rows = {r["vehicle_id"]: r for r in build_mantenimiento(events, NOW)}
    assert rows["S-1"]["charge"] == 1
    assert rows["S-1"]["battery_low_alerts"] == 1
    assert rows["S-1"]["minutes_out_of_service"] == 30.0
    assert rows["S-1"]["out_of_service"] is False
    assert rows["S-2"]["out_of_service"] is True
    assert rows["S-2"]["minutes_out_of_service"] == 30.0  # sigue retirado: cuenta hasta ahora


def test_operaciones_retraso_de_ordenes():
    events = [
        ev(
            "RelocationOrderCreated",
            60,
            order_id="RL1",
            from_zone="Z02",
            to_zone="Z01",
            vehicle_type="SCOOTER",
            quantity=2,
        ),
        ev(
            "RelocationOrderCompleted",
            15,
            order_id="RL1",
            from_zone="Z02",
            to_zone="Z01",
            vehicle_ids=["S-1"],
        ),
        ev(
            "RelocationOrderCreated",
            5,
            order_id="RL2",
            from_zone="Z03",
            to_zone="Z01",
            vehicle_type="BIKE",
            quantity=1,
        ),
    ]
    rows = {r["order_id"]: r for r in build_operaciones(events)}
    assert rows["RL1"]["status"] == "COMPLETED"
    assert rows["RL1"]["delay_min"] == 45.0
    assert rows["RL2"]["status"] == "CREATED"


def test_reservas_y_viajes():
    events = [
        reserve("S-1", "Z01", 30),
        ev("ReservationExpired", 20, reservation_id="R", user_id="U1", vehicle_id="S-1", zone_id="Z01"),
        ev(
            "RideFinished",
            10,
            ride_id="T1",
            user_id="U1",
            vehicle_id="S-1",
            origin_zone="Z01",
            destination_zone="Z02",
            duration_min=12,
        ),
    ]
    assert build_reservas(events) == [
        {"zone_id": "Z01", "created": 1, "cancelled": 0, "expired": 1, "unused_pct": 100.0}
    ]
    assert build_viajes(events)[0]["avg_duration_min"] == 12


def test_build_all_tiene_los_data_marts():
    marts = build_all([buy("S-1", "Z01")], NOW)
    assert {"viajes", "reservas", "usuarios", "flota", "demanda", "mantenimiento", "operaciones"} <= set(
        marts
    )


def test_handler_lee_trusted_y_escribe_curated():
    store = MemoryStore()
    for e in [buy("S-1", "Z01"), buy("S-2", "Z01")]:
        store.put_json(f"trusted/event_type=VehiclePurchased/date=2026-12-11/{e['event_id']}.json", e)

    sizes = build_and_store(store, NOW)

    assert sizes["flota"] == 1
    flota = store.get_json("curated/domain=flota/latest.json")
    assert flota["events_used"] == 2
    assert flota["rows"] == [
        {"zone_id": "Z01", "vehicle_type": "SCOOTER", "status": "AVAILABLE", "vehicles": 2}
    ]
    assert store.get_json("curated/domain=flota/date=2026-12-11/snapshot.json") == flota
