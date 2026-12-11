"""Genera datos y recorre los flujos obligatorios de la demostración (sección 11).

Requisito: el sistema levantado con
    docker compose -f infra/docker-compose.yml up --build -d

Uso:
    python scripts/demo_flujos.py              # todo, en orden
    python scripts/demo_flujos.py seed         # solo crea la flota
    python scripts/demo_flujos.py usuario      # flujo de usuario (11.1)
    python scripts/demo_flujos.py mantenimiento  # batería baja -> orden (11.2, pasos 1-2)
    python scripts/demo_flujos.py demanda      # demanda en Z01 -> recolocación (11.3)

Mientras se ejecuta, abre el dashboard (http://localhost:8080) para ver los
indicadores antes y después (flujo 11.4).
"""

import sys
import time
import uuid

from urbanmove_ops_tools import ApiError, request, step, wait_until

FLEET = [("Z01", "SCOOTER", 2), ("Z02", "SCOOTER", 8), ("Z03", "BIKE", 4), ("Z04", "BIKE", 2)]


def available(zone: str, vtype: str | None = None) -> list[dict]:
    return request(
        "GET",
        "availability",
        "/availability",
        params={"zone_id": zone, "vehicle_type": vtype, "status": "AVAILABLE"},
    )


def seed():
    step("Creando la flota (inventory publica VehiclePurchased -> availability)")
    for zone, vtype, n in FLEET:
        for _ in range(n):
            v = request(
                "POST",
                "inventory",
                "/vehicles",
                {
                    "vehicle_type": vtype,
                    "model": f"demo-{vtype.lower()}",
                    "purchase_date": "2026-12-01",
                    "initial_zone": zone,
                },
            )
            print(f"   {v['vehicle_id']} {vtype} en {zone}")
    total = sum(n for *_, n in FLEET)
    ok = wait_until(
        lambda: sum(len(available(z)) for z, *_ in FLEET) >= total,
        60,
        message="availability procesando eventos",
    )
    print("   flota disponible" if ok else "   availability aún no ha procesado todos los eventos")


def new_user(prefix: str) -> str:
    email = f"{prefix}-{uuid.uuid4().hex[:6]}@demo.urbanmove"
    return request("POST", "identity", "/users", {"email": email, "password": "demo1234", "role": "USER"})[
        "user_id"
    ]


def flujo_usuario():
    step("Flujo de usuario: registro, reserva, viaje y fin en otra zona")
    user = new_user("usuario")
    print(f"   usuario {user}")
    vehicle = available("Z03", "BIKE")[0]
    r = request(
        "POST",
        "reservations",
        "/reservations",
        {"user_id": user, "vehicle_id": vehicle["vehicle_id"], "vehicle_type": "BIKE", "zone_id": "Z03"},
    )
    request("POST", "reservations", f"/reservations/{r['reservation_id']}/confirm")
    print(f"   reserva {r['reservation_id']} confirmada sobre {vehicle['vehicle_id']}")
    wait_until(
        lambda: request("GET", "availability", f"/vehicles/{vehicle['vehicle_id']}")["status"] == "RESERVED",
        30,
        message="availability marca el vehículo RESERVED",
    )
    ride = request(
        "POST",
        "rides",
        "/rides/start",
        params={
            "user_id": user,
            "vehicle_id": vehicle["vehicle_id"],
            "origin_zone": "Z03",
            "reservation_id": r["reservation_id"],
        },
    )
    time.sleep(2)
    done = request(
        "POST",
        "rides",
        f"/rides/{ride['ride_id']}/finish",
        params={"destination_zone": "Z04", "battery_level": 72},
    )
    print(f"   viaje {done['ride_id']}: Z03 -> Z04, {done['duration_min']} min, {done['cost']} €")
    print(f"   historial: python apps/users/urbanmove_user.py history --user {user}")


def flujo_mantenimiento():
    step("Flujo de mantenimiento: telemetría de batería baja -> Lambda -> orden")
    vehicle = available("Z02", "SCOOTER")[-1]
    request("POST", "availability", f"/vehicles/{vehicle['vehicle_id']}/battery", params={"battery_level": 9})
    print(f"   {vehicle['vehicle_id']} informa batería al 9% (publica VehicleBatteryLow)")
    found = wait_until(
        lambda: request("GET", "maintenance", "/orders", params={"vehicle_id": vehicle["vehicle_id"]}),
        60,
        message="la Lambda maintenance_detector crea la orden",
    )
    orders = request("GET", "maintenance", "/orders", params={"vehicle_id": vehicle["vehicle_id"]})
    if found:
        print(f"   orden {orders[0]['order_id']} creada. Continúa con la app de mantenimiento:")
        print(f"     python apps/maintenance/urbanmove_ops.py assign {orders[0]['order_id']}")
        print(f"     python apps/maintenance/urbanmove_ops.py withdraw {orders[0]['order_id']}")
        print(f"     python apps/maintenance/urbanmove_ops.py complete {orders[0]['order_id']}")


def flujo_demanda():
    step("Flujo de analítica: más de 10 intentos de uso en Z01, que solo tiene 2 patinetes")
    vehicle = available("Z01", "SCOOTER")[0]
    for i in range(12):
        user = new_user(f"demanda{i}")
        try:
            r = request(
                "POST",
                "reservations",
                "/reservations",
                {
                    "user_id": user,
                    "vehicle_id": vehicle["vehicle_id"],
                    "vehicle_type": "SCOOTER",
                    "zone_id": "Z01",
                },
            )
            request("POST", "reservations", f"/reservations/{r['reservation_id']}/cancel")
        except ApiError as exc:
            print(f"   intento {i + 1}: {exc.detail}")
            time.sleep(1)
            continue
        print(f"   intento {i + 1}: reserva y cancelación en Z01")
        # availability libera el vehículo al recibir ReservationCancelled (asíncrono)
        wait_until(
            lambda: (
                request("GET", "availability", f"/vehicles/{vehicle['vehicle_id']}")["status"] == "AVAILABLE"
            ),
            20,
            every=1,
            message="availability libera el vehículo",
        )

    step("Esperando a datamart_builder y relocation_planner (se ejecutan cada minuto)")
    ok = wait_until(
        lambda: any(
            o["to_zone"] == "Z01" for o in request("GET", "relocation", "/orders", params={"status": "OPEN"})
        ),
        180,
        every=10,
        message="recalculando data marts y evaluando la regla de recolocación",
    )
    if ok:
        order = next(
            o
            for o in request("GET", "relocation", "/orders", params={"status": "OPEN"})
            if o["to_zone"] == "Z01"
        )
        print(
            f"   orden {order['order_id']}: {order['quantity']} {order['vehicle_type']} de {order['from_zone']} a Z01"
        )
        print(f"   motivo: {order['reason']}")
        print("   Complétala con: python apps/maintenance/urbanmove_ops.py relocation-assign/start/complete")
    else:
        print("   Aún no hay orden. Mira: curl http://localhost:8010/kpis/demand")


STEPS = {
    "seed": seed,
    "usuario": flujo_usuario,
    "mantenimiento": flujo_mantenimiento,
    "demanda": flujo_demanda,
}


def main():
    chosen = sys.argv[1:] or list(STEPS)
    try:
        for name in chosen:
            STEPS[name]()
    except ApiError as exc:
        print(f"Error: {exc.detail} (HTTP {exc.status})")
        sys.exit(1)
    print("\nListo. Dashboard: http://localhost:8080")


if __name__ == "__main__":
    main()
