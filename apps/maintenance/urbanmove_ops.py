"""App de MANTENIMIENTO Y OPERACIONES (cliente de línea de comandos).

Flujo de mantenimiento (sección 11.2 del enunciado):

    python apps/maintenance/urbanmove_ops.py battery --vehicle S-0001 --level 12   # telemetría simulada
    python apps/maintenance/urbanmove_ops.py alerts          # la Lambda ya creó la orden
    python apps/maintenance/urbanmove_ops.py assign M-xxxx
    python apps/maintenance/urbanmove_ops.py withdraw M-xxxx # retira el vehículo (VehicleWithdrawnForMaintenance)
    python apps/maintenance/urbanmove_ops.py complete M-xxxx # vuelve a servicio (VehicleReturnedToService)

Flujo de recolocación (sección 11.3):

    python apps/maintenance/urbanmove_ops.py relocations --status OPEN
    python apps/maintenance/urbanmove_ops.py relocation-assign RL-xxxx
    python apps/maintenance/urbanmove_ops.py relocation-start RL-xxxx
    python apps/maintenance/urbanmove_ops.py relocation-complete RL-xxxx --vehicles S-0003,S-0004

Servicios que usa: inventory, availability, maintenance, relocation, history.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from urbanmove_client import request, run, show, table  # noqa: E402

ORDER_COLUMNS = ["order_id", "vehicle_id", "type", "status", "reason", "created_at"]
RELOCATION_COLUMNS = ["order_id", "from_zone", "to_zone", "vehicle_type", "quantity", "status", "reason"]
VEHICLE_COLUMNS = ["vehicle_id", "vehicle_type", "zone_id", "status", "battery_level", "updated_at"]


# ---------- recursos ----------


def cmd_alerts(args):
    print("== Vehículos con batería baja")
    table(request("GET", "availability", "/availability", params={"status": "LOW_BATTERY"}), VEHICLE_COLUMNS)
    print("\n== Órdenes de mantenimiento abiertas")
    table(request("GET", "maintenance", "/orders", params={"status": "OPEN"}), ORDER_COLUMNS)


def cmd_vehicles(args):
    vehicles = request(
        "GET", "availability", "/availability", params={"zone_id": args.zone, "status": args.status}
    )
    table(vehicles, VEHICLE_COLUMNS)


def cmd_vehicle_add(args):
    vehicle = request(
        "POST",
        "inventory",
        "/vehicles",
        {
            "vehicle_type": args.type,
            "model": args.model,
            "purchase_date": args.date or date.today().isoformat(),
            "initial_zone": args.zone,
        },
    )
    print(f"Vehículo {vehicle['vehicle_id']} registrado en {args.zone} (publica VehiclePurchased)")


def cmd_battery(args):
    vehicle = request(
        "POST", "availability", f"/vehicles/{args.vehicle}/battery", params={"battery_level": args.level}
    )
    print(f"{vehicle['vehicle_id']}: batería {vehicle['battery_level']}%, estado {vehicle['status']}")


def cmd_vehicle_history(args):
    table(
        request("GET", "history", f"/history/vehicles/{args.vehicle_id}"),
        ["timestamp", "event_type", "user_id", "correlation_id"],
    )


# ---------- órdenes de mantenimiento ----------


def cmd_orders(args):
    table(request("GET", "maintenance", "/orders", params={"status": args.status}), ORDER_COLUMNS)


def cmd_order_create(args):
    order = request(
        "POST",
        "maintenance",
        "/orders",
        {"vehicle_id": args.vehicle, "type": args.type, "reason": args.reason},
    )
    print(f"Orden {order['order_id']} creada ({order['type']})")


def order_action(action: str):
    def command(args):
        order = request("POST", "maintenance", f"/orders/{args.order_id}/{action}")
        print(f"Orden {order['order_id']}: {order['status']}")

    return command


# ---------- recolocación ----------


def cmd_relocations(args):
    table(request("GET", "relocation", "/orders", params={"status": args.status}), RELOCATION_COLUMNS)


def relocation_action(action: str):
    def command(args):
        order = request("POST", "relocation", f"/orders/{args.order_id}/{action}")
        print(f"Recolocación {order['order_id']}: {order['status']}")

    return command


def cmd_relocation_complete(args):
    vehicle_ids = [v.strip() for v in args.vehicles.split(",") if v.strip()]
    order = request("POST", "relocation", f"/orders/{args.order_id}/complete", {"vehicle_ids": vehicle_ids})
    print(
        f"Recolocación {order['order_id']}: {order['status']} ({len(vehicle_ids)} vehículos movidos a {order['to_zone']})"
    )


def cmd_kpis(args):
    show(request("GET", "analytics", "/kpis/maintenance"))


def main():
    parser = argparse.ArgumentParser(description="UrbanMove - app de mantenimiento y operaciones")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("alerts", help="Batería baja y órdenes abiertas").set_defaults(fn=cmd_alerts)

    p = sub.add_parser("vehicles", help="Vehículos por zona y estado")
    p.add_argument("--zone")
    p.add_argument("--status")
    p.set_defaults(fn=cmd_vehicles)

    p = sub.add_parser("vehicle-add", help="Registrar la compra de un vehículo")
    p.add_argument("--type", required=True, choices=["BIKE", "SCOOTER"])
    p.add_argument("--model", required=True)
    p.add_argument("--zone", required=True)
    p.add_argument("--date", help="fecha de compra AAAA-MM-DD (por defecto hoy)")
    p.set_defaults(fn=cmd_vehicle_add)

    p = sub.add_parser("battery", help="Simular telemetría de batería")
    p.add_argument("--vehicle", required=True)
    p.add_argument("--level", required=True, type=int)
    p.set_defaults(fn=cmd_battery)

    p = sub.add_parser("vehicle-history", help="Historial de un vehículo")
    p.add_argument("vehicle_id")
    p.set_defaults(fn=cmd_vehicle_history)

    p = sub.add_parser("orders", help="Órdenes de mantenimiento")
    p.add_argument("--status", choices=["OPEN", "ASSIGNED", "IN_PROGRESS", "COMPLETED"])
    p.set_defaults(fn=cmd_orders)

    p = sub.add_parser("order-create", help="Registrar una tarea de recarga, reparación o revisión")
    p.add_argument("--vehicle", required=True)
    p.add_argument("--type", required=True, choices=["CHARGE", "REPAIR", "REVIEW"])
    p.add_argument("--reason", required=True)
    p.set_defaults(fn=cmd_order_create)

    for name, action, text in (
        ("assign", "assign", "Asignar una orden"),
        ("withdraw", "withdraw", "Retirar el vehículo de la vía pública"),
        ("complete", "complete", "Completar la orden y volver a poner el vehículo en servicio"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("order_id")
        p.set_defaults(fn=order_action(action))

    p = sub.add_parser("relocations", help="Órdenes de recolocación generadas por el sistema")
    p.add_argument("--status", choices=["OPEN", "ASSIGNED", "IN_PROGRESS", "COMPLETED"])
    p.set_defaults(fn=cmd_relocations)

    for name, action in (("relocation-assign", "assign"), ("relocation-start", "start")):
        p = sub.add_parser(name, help=f"Marcar una recolocación como {action}")
        p.add_argument("order_id")
        p.set_defaults(fn=relocation_action(action))

    p = sub.add_parser("relocation-complete", help="Completar una recolocación")
    p.add_argument("order_id")
    p.add_argument("--vehicles", required=True, help="ids separados por comas")
    p.set_defaults(fn=cmd_relocation_complete)

    sub.add_parser("kpis", help="Indicadores de mantenimiento (analytics)").set_defaults(fn=cmd_kpis)

    args = parser.parse_args()
    run(lambda: args.fn(args))


if __name__ == "__main__":
    main()
