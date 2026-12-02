"""Carga datos de prueba en UrbanMove (con docker compose ya levantado).

Uso (desde la raíz del repo):  python infra/seed.py

No toca ninguna base de datos directamente: llama a las APIs, igual que un
cliente real. Los eventos hacen el resto:
- inventory POST /vehicles -> VehiclePurchased -> availability crea el vehículo (AVAILABLE, 100 %)
- identity  POST /users    -> UserRegistered   -> profiles crea el perfil

Solo usa la librería estándar de Python (no hay que instalar nada).
"""

import json
import time
import urllib.error
import urllib.request

INVENTORY = "http://localhost:8003"
IDENTITY = "http://localhost:8001"
AVAILABILITY = "http://localhost:8004"

VEHICLES = [
    {
        "vehicle_type": "SCOOTER",
        "model": "Xiaomi Pro 2",
        "purchase_date": "2026-01-10",
        "initial_zone": "Z01",
    },
    {
        "vehicle_type": "SCOOTER",
        "model": "Xiaomi Pro 2",
        "purchase_date": "2026-01-10",
        "initial_zone": "Z01",
    },
    {"vehicle_type": "BIKE", "model": "Cowboy 4", "purchase_date": "2026-02-01", "initial_zone": "Z01"},
    {"vehicle_type": "BIKE", "model": "Cowboy 4", "purchase_date": "2026-02-01", "initial_zone": "Z02"},
    {"vehicle_type": "SCOOTER", "model": "Segway Max", "purchase_date": "2026-03-15", "initial_zone": "Z02"},
]

USERS = [
    {"email": "usuario@urbanmove.com", "password": "usuario123", "role": "USER"},
    {"email": "admin@urbanmove.com", "password": "admin123", "role": "ADMIN"},
    {"email": "tecnico@urbanmove.com", "password": "tecnico123", "role": "MAINTENANCE"},
]


def call(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or "null")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def main():
    print("== Vehículos (inventory) ==")
    for v in VEHICLES:
        status, resp = call("POST", f"{INVENTORY}/vehicles", v)
        if status == 201:
            print(f"  OK  {resp['vehicle_id']}  {v['vehicle_type']:<7} zona {v['initial_zone']}")
        else:
            print(f"  ERROR {status}: {resp}")

    print("== Usuarios (identity) ==")
    for u in USERS:
        status, resp = call("POST", f"{IDENTITY}/users", u)
        if status == 201:
            print(f"  OK  {resp['user_id']}  {u['email']} ({u['role']})")
        else:
            print(f"  {u['email']}: {status} (si ya existía, no pasa nada) {resp}")

    # Los eventos viajan por SNS/SQS: damos unos segundos a availability
    print("Esperando a que availability procese los eventos...")
    time.sleep(5)
    status, resp = call("GET", f"{AVAILABILITY}/availability")
    if status == 200:
        print(f"availability tiene {len(resp)} vehículos:")
        for v in resp:
            print(
                f"  {v['vehicle_id']}  {v['vehicle_type']:<7} {v['zone_id']}  {v['status']}  {v['battery_level']}%"
            )
    else:
        print(f"No se pudo consultar availability: {status} {resp}")


if __name__ == "__main__":
    main()
