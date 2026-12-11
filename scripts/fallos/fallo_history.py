"""ESCENARIO DE FALLO 1: caída del servicio de historial.

Qué demuestra:
1. Con history caído, el usuario sigue reservando con normalidad: reservations
   no llama a history, solo publica un evento.
2. Los eventos para history no se pierden: esperan en su cola SQS.
3. Al volver history, su consumidor procesa los pendientes. Como es
   idempotente (event_id), no se duplica nada.
4. El correlation_id permite seguir la reserva en los logs de reservations y de history.

Uso (con el sistema levantado):  python scripts/fallos/fallo_history.py
"""

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import urbanmove_client  # noqa: E402
from urbanmove_ops_tools import compose, logs, queue_depth, request, step, wait_until  # noqa: E402

QUEUE = "urbanmove-history"


def main():
    step("Estado inicial de la cola de history")
    print(f"   {QUEUE}: {queue_depth(QUEUE)}")

    step("1. Paramos history (simula una caída)")
    compose("stop", "history")
    print("   history parado")

    step("2. Un usuario reserva y cancela mientras history está caído")
    user = request(
        "POST",
        "identity",
        "/users",
        {"email": f"fallo-{uuid.uuid4().hex[:6]}@demo.urbanmove", "password": "demo1234", "role": "USER"},
    )["user_id"]
    vehicle = request("GET", "availability", "/availability", params={"status": "AVAILABLE"})[0]
    reservation = request(
        "POST",
        "reservations",
        "/reservations",
        {
            "user_id": user,
            "vehicle_id": vehicle["vehicle_id"],
            "vehicle_type": vehicle["vehicle_type"],
            "zone_id": vehicle["zone_id"],
        },
    )
    request("POST", "reservations", f"/reservations/{reservation['reservation_id']}/cancel")
    print(
        f"   reserva {reservation['reservation_id']} creada y cancelada: las operaciones NO se ven afectadas"
    )
    print(f"   correlation_id de este flujo: {urbanmove_client.CORRELATION_ID}")

    step("3. Los eventos esperan en la cola de history")
    wait_until(lambda: queue_depth(QUEUE)["visibles"] >= 2, 30, message="eventos llegando a la cola")
    print(f"   {QUEUE}: {queue_depth(QUEUE)}")

    step("4. Arrancamos history otra vez")
    compose("start", "history")
    recovered = wait_until(
        lambda: _history_has(user, 2), 90, every=5, message="history procesando los eventos pendientes"
    )
    print(f"   {QUEUE}: {queue_depth(QUEUE)}")
    entries = request("GET", "history", f"/history/users/{user}")
    for entry in entries:
        print(
            f"   historial: {entry['timestamp']}  {entry['event_type']}  correlation_id={entry['correlation_id']}"
        )

    step("5. Diagnóstico con el correlation_id")
    for service in ("reservations", "history"):
        for line in logs(service, urbanmove_client.CORRELATION_ID)[-3:]:
            print(f"   [{service}] {line[:200]}")

    print(
        "\nResultado:",
        "OK, no se perdió ningún evento" if recovered else "history no procesó a tiempo, revisa sus logs",
    )


def _history_has(user: str, n: int) -> bool:
    try:
        return len(request("GET", "history", f"/history/users/{user}")) >= n
    except Exception:  # noqa: BLE001 - history aún arrancando
        return False


if __name__ == "__main__":
    main()
