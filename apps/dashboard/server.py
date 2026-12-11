"""DASHBOARD OPERATIVO de UrbanMove.

Servidor web sin dependencias (librería estándar). Sirve index.html y una
única ruta de datos, GET /api/summary, que reúne en paralelo:

| Indicador                                        | Fuente                                  |
|--------------------------------------------------|-----------------------------------------|
| Flota por estado y zona, reservas, viajes,       | analytics /kpis/overview (data marts    |
| demanda (déficit/exceso), mantenimiento,          | de la capa curated del Data Lake)       |
| recolocaciones completadas y su retraso          |                                         |
| Órdenes de mantenimiento y recolocación en vivo  | maintenance /orders, relocation /orders |
| Salud de los servicios y latencia                | /health de los 10 microservicios        |
| Eventos fallidos                                 | analytics /kpis/system (mensajes en DLQ)|

Si un servicio no responde, su bloque sale vacío y su salud en rojo, pero el
resto del dashboard sigue funcionando (cada llamada tiene timeout propio).

Arranque:
- Con docker compose: ya incluido, http://localhost:8080
- Suelto:  python apps/dashboard/server.py   (usa localhost:8001..8010)
"""

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORTS = {
    "identity": 8001,
    "profiles": 8002,
    "inventory": 8003,
    "availability": 8004,
    "reservations": 8005,
    "rides": 8006,
    "history": 8007,
    "maintenance": 8008,
    "relocation": 8009,
    "analytics": 8010,
}
HERE = Path(__file__).resolve().parent


def service_url(name: str) -> str:
    override = os.getenv(f"{name.upper()}_URL")
    if override:
        return override.rstrip("/")
    if os.getenv("SERVICES_HOST_MODE") == "compose":
        return f"http://{name}:8000"  # dentro de la red de docker compose
    return f"http://{os.getenv('URBANMOVE_HOST', 'localhost')}:{PORTS[name]}"


def fetch(name: str, path: str, correlation_id: str, timeout: float = 3.0):
    started = time.perf_counter()
    request = urllib.request.Request(service_url(name) + path, headers={"X-Correlation-ID": correlation_id})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read() or b"null")
        return {"ok": True, "data": body, "ms": round((time.perf_counter() - started) * 1000)}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "error": f"HTTP {exc.code}", "ms": round((time.perf_counter() - started) * 1000)}
    except Exception as exc:  # noqa: BLE001 - un servicio caído no tumba el dashboard
        return {"ok": False, "error": type(exc).__name__, "ms": None}


def count_by_status(orders) -> dict:
    counts = {"OPEN": 0, "ASSIGNED": 0, "IN_PROGRESS": 0, "COMPLETED": 0}
    for order in orders or []:
        counts[order["status"]] = counts.get(order["status"], 0) + 1
    return counts


def summary() -> dict:
    correlation_id = f"dashboard-{uuid.uuid4()}"
    calls = {f"health:{name}": (name, "/health") for name in PORTS}
    calls["overview"] = ("analytics", "/kpis/overview")
    calls["maintenance_orders"] = ("maintenance", "/orders")
    calls["relocation_orders"] = ("relocation", "/orders")

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = {key: pool.submit(fetch, name, path, correlation_id) for key, (name, path) in calls.items()}
        results = {key: future.result() for key, future in futures.items()}

    maintenance_orders = results["maintenance_orders"].get("data") or []
    relocation_orders = results["relocation_orders"].get("data") or []
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "correlation_id": correlation_id,
        "health": [
            {
                "service": name,
                "ok": results[f"health:{name}"]["ok"],
                "ms": results[f"health:{name}"]["ms"],
                "error": results[f"health:{name}"].get("error"),
            }
            for name in PORTS
        ],
        "analytics": results["overview"].get("data"),
        "analytics_error": results["overview"].get("error"),
        "maintenance_orders": {
            "by_status": count_by_status(maintenance_orders),
            "open": [o for o in maintenance_orders if o["status"] != "COMPLETED"][:10],
            "available": results["maintenance_orders"]["ok"],
        },
        "relocation_orders": {
            "by_status": count_by_status(relocation_orders),
            "open": [o for o in relocation_orders if o["status"] != "COMPLETED"][:10],
            "available": results["relocation_orders"]["ok"],
        },
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body: bytes, content_type: str):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/summary"):
            self._send(
                200, json.dumps(summary(), ensure_ascii=False).encode(), "application/json; charset=utf-8"
            )
        elif self.path in ("/", "/index.html"):
            self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")


def main():
    port = int(os.getenv("DASHBOARD_PORT", "8080"))
    print(f"Dashboard en http://localhost:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
