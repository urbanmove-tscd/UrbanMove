"""ESCENARIO DE FALLO 2: error al procesar una orden de mantenimiento -> DLQ -> reproceso.

Qué demuestra:
1. Un vehículo informa batería baja y se publica VehicleBatteryLow.
2. maintenance está caído: la Lambda maintenance_detector no puede crear la
   orden. Reintenta (3 intentos HTTP por invocación) y devuelve el mensaje
   como fallido (batchItemFailures).
3. SQS lo vuelve a entregar; tras 3 recepciones fallidas lo mueve a la
   dead-letter queue `urbanmove-dlq`. El evento NO se pierde, y el dashboard
   muestra "eventos fallidos" > 0.
4. Se arregla maintenance y se reprocesa la DLQ. La orden se crea. Si el
   mensaje se reprocesara dos veces, maintenance respondería 409 y no se
   duplicaría (idempotencia).

Uso (con el sistema levantado):  python scripts/fallos/fallo_mantenimiento_dlq.py
Tarda unos 2 minutos: SQS espera el VisibilityTimeout (30 s) entre reintentos.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reprocesar_dlq import redrive  # noqa: E402
from urbanmove_ops_tools import compose, logs, queue_depth, request, step, wait_until  # noqa: E402

DLQ = "urbanmove-dlq"
QUEUE = "urbanmove-maintenance-detector"


def main():
    step("Estado inicial")
    print(f"   {DLQ}: {queue_depth(DLQ)}")
    vehicle = request("GET", "availability", "/availability", params={"status": "AVAILABLE"})[-1]
    vid = vehicle["vehicle_id"]

    step("1. Paramos maintenance (simula una caída)")
    compose("stop", "maintenance")

    step(f"2. {vid} informa batería al 8% -> VehicleBatteryLow")
    request("POST", "availability", f"/vehicles/{vid}/battery", params={"battery_level": 8})

    step("3. La Lambda falla y SQS reintenta; tras 3 intentos el mensaje va a la DLQ")
    moved = wait_until(
        lambda: queue_depth(DLQ)["visibles"] > 0, 240, every=10, message="esperando reintentos"
    )
    print(f"   {DLQ}: {queue_depth(DLQ)}")
    for line in logs("localstack", "maintenance_detector")[-4:]:
        print(f"   [lambda] {line[:200]}")
    if not moved:
        print("   El mensaje no llegó a la DLQ a tiempo. Revisa: docker compose logs localstack")
        compose("start", "maintenance")
        return

    step("4. Arreglamos maintenance y reprocesamos la DLQ")
    compose("start", "maintenance")
    wait_until(_maintenance_up, 60, message="maintenance arrancando")
    redrive(QUEUE)

    step("5. La orden se crea al reprocesar")
    created = wait_until(
        lambda: request("GET", "maintenance", "/orders", params={"vehicle_id": vid}),
        90,
        every=5,
        message="Lambda reprocesando",
    )
    for order in request("GET", "maintenance", "/orders", params={"vehicle_id": vid}):
        print(f"   orden {order['order_id']} {order['type']} {order['status']}: {order['reason']}")
    print(f"   {DLQ}: {queue_depth(DLQ)}")
    print("\nResultado:", "OK, el evento se recuperó desde la DLQ" if created else "la orden aún no aparece")


def _maintenance_up() -> bool:
    try:
        return request("GET", "maintenance", "/health")["status"] == "ok"
    except Exception:  # noqa: BLE001
        return False


if __name__ == "__main__":
    main()
