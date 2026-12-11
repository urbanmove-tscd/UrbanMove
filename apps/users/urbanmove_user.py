"""App de USUARIOS FINALES (cliente de línea de comandos).

Ejemplo del flujo completo (sección 11.1 del enunciado):

    python apps/users/urbanmove_user.py register --email ana@ulpgc.es --password secreto
    python apps/users/urbanmove_user.py login --email ana@ulpgc.es --password secreto
    python apps/users/urbanmove_user.py vehicles --zone Z01
    python apps/users/urbanmove_user.py reserve --vehicle S-0001
    python apps/users/urbanmove_user.py confirm R-xxxx
    python apps/users/urbanmove_user.py start --vehicle S-0001 --reservation R-xxxx
    python apps/users/urbanmove_user.py finish <ride_id> --zone Z03 --battery 64
    python apps/users/urbanmove_user.py history

Servicios que usa: identity, profiles, availability, reservations, rides, history.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from urbanmove_client import (  # noqa: E402
    current_user_id,
    load_session,
    request,
    run,
    save_session,
    show,
    table,
)


def cmd_register(args):
    user = request(
        "POST", "identity", "/users", {"email": args.email, "password": args.password, "role": "USER"}
    )
    print(f"Usuario creado: {user['user_id']} ({user['email']})")
    print("El perfil lo crea profiles al recibir el evento UserRegistered.")


def cmd_login(args):
    token = request("POST", "identity", "/login", {"email": args.email, "password": args.password})
    if isinstance(token, dict):
        token = token.get("access_token") or token.get("token")
    claims = request("POST", "identity", "/validate", token=token)
    save_session({"token": token, "user_id": claims["user_id"], "role": claims["role"], "email": args.email})
    print(f"Sesión iniciada como {args.email} (user_id={claims['user_id']}, rol={claims['role']})")


def cmd_whoami(args):
    session = load_session()
    if not session:
        print("Sin sesión")
        return
    show({k: v for k, v in session.items() if k != "token"})
    show(request("GET", "profiles", f"/profiles/{session['user_id']}"))


def cmd_vehicles(args):
    vehicles = request(
        "GET",
        "availability",
        "/availability",
        params={"zone_id": args.zone, "vehicle_type": args.type, "status": "AVAILABLE"},
    )
    table(vehicles, ["vehicle_id", "vehicle_type", "zone_id", "battery_level", "status"])


def cmd_reserve(args):
    vehicle = request("GET", "availability", f"/vehicles/{args.vehicle}")
    reservation = request(
        "POST",
        "reservations",
        "/reservations",
        {
            "user_id": current_user_id(args.user),
            "vehicle_id": args.vehicle,
            "vehicle_type": vehicle["vehicle_type"],
            "zone_id": vehicle["zone_id"],
        },
    )
    print(f"Reserva {reservation['reservation_id']} creada. Confírmala antes de {reservation['expires_at']}")


def cmd_confirm(args):
    r = request("POST", "reservations", f"/reservations/{args.reservation_id}/confirm")
    print(f"Reserva {r['reservation_id']} {r['status']}, válida hasta {r['expires_at']}")


def cmd_cancel(args):
    r = request("POST", "reservations", f"/reservations/{args.reservation_id}/cancel")
    print(f"Reserva {r['reservation_id']} {r['status']}")


def cmd_start(args):
    zone = args.zone or request("GET", "availability", f"/vehicles/{args.vehicle}")["zone_id"]
    ride = request(
        "POST",
        "rides",
        "/rides/start",
        params={
            "user_id": current_user_id(args.user),
            "vehicle_id": args.vehicle,
            "origin_zone": zone,
            "reservation_id": args.reservation,
        },
    )
    print(f"Viaje {ride['ride_id']} iniciado en {ride['origin_zone']}")


def cmd_finish(args):
    ride = request(
        "POST",
        "rides",
        f"/rides/{args.ride_id}/finish",
        params={"destination_zone": args.zone, "battery_level": args.battery},
    )
    print(
        f"Viaje terminado en {ride['destination_zone']}: {ride.get('duration_min')} min, {ride.get('cost')} €"
    )


def cmd_history(args):
    user_id = current_user_id(args.user)
    print("== Reservas")
    table(
        request("GET", "reservations", "/reservations", params={"user_id": user_id}),
        ["reservation_id", "vehicle_id", "zone_id", "status", "created_at"],
    )
    print("\n== Viajes")
    table(
        request("GET", "rides", "/rides", params={"user_id": user_id}),
        ["ride_id", "vehicle_id", "origin_zone", "destination_zone", "status", "duration_min", "cost"],
    )
    print("\n== Historial (servicio history)")
    table(request("GET", "history", f"/history/users/{user_id}"), ["timestamp", "event_type", "vehicle_id"])


def main():
    parser = argparse.ArgumentParser(description="UrbanMove - app de usuarios")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("register", help="Registrar un usuario")
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    p.set_defaults(fn=cmd_register)

    p = sub.add_parser("login", help="Iniciar sesión")
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    p.set_defaults(fn=cmd_login)

    sub.add_parser("whoami", help="Ver la sesión y el perfil").set_defaults(fn=cmd_whoami)

    p = sub.add_parser("vehicles", help="Vehículos disponibles por zona")
    p.add_argument("--zone")
    p.add_argument("--type", choices=["BIKE", "SCOOTER"])
    p.set_defaults(fn=cmd_vehicles)

    p = sub.add_parser("reserve", help="Reservar un vehículo")
    p.add_argument("--vehicle", required=True)
    p.add_argument("--user", help="user_id (por defecto el de la sesión)")
    p.set_defaults(fn=cmd_reserve)

    for name, fn, text in (("confirm", cmd_confirm, "Confirmar"), ("cancel", cmd_cancel, "Cancelar")):
        p = sub.add_parser(name, help=f"{text} una reserva")
        p.add_argument("reservation_id")
        p.set_defaults(fn=fn)

    p = sub.add_parser("start", help="Iniciar un viaje")
    p.add_argument("--vehicle", required=True)
    p.add_argument("--reservation", help="reservation_id si el vehículo está reservado")
    p.add_argument("--zone", help="zona de origen (por defecto la del vehículo)")
    p.add_argument("--user")
    p.set_defaults(fn=cmd_start)

    p = sub.add_parser("finish", help="Terminar un viaje")
    p.add_argument("ride_id")
    p.add_argument("--zone", required=True, help="zona de destino")
    p.add_argument("--battery", type=int, help="batería al terminar (simulada)")
    p.set_defaults(fn=cmd_finish)

    p = sub.add_parser("history", help="Historial de reservas y viajes")
    p.add_argument("--user")
    p.set_defaults(fn=cmd_history)

    args = parser.parse_args()
    run(lambda: args.fn(args))


if __name__ == "__main__":
    main()
