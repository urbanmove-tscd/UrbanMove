"""Cliente HTTP mínimo que comparten las apps de usuarios y de mantenimiento.

Solo usa la librería estándar: las apps se ejecutan con `python` sin instalar nada.

Direcciones de los servicios:
- Por defecto, los puertos que publica infra/docker-compose.yml en localhost.
- Se puede cambiar el host con URBANMOVE_HOST o un servicio concreto con
  <SERVICIO>_URL (por ejemplo RESERVATIONS_URL=http://otra-maquina:8005).

Cada comando envía un X-Correlation-ID nuevo y lo muestra si hay error, para
poder buscar ese flujo en los logs de todos los servicios.
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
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

SESSION_FILE = Path.home() / ".urbanmove" / "session.json"
CORRELATION_ID = f"cli-{uuid.uuid4()}"


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(f"HTTP {status}: {detail}")


def base_url(service: str) -> str:
    override = os.getenv(f"{service.upper()}_URL")
    if override:
        return override.rstrip("/")
    host = os.getenv("URBANMOVE_HOST", "localhost")
    return f"http://{host}:{PORTS[service]}"


def request(method: str, service: str, path: str, body=None, params=None, token: str | None = None):
    url = base_url(service) + path
    if params:
        clean = {k: v for k, v in params.items() if v is not None}
        if clean:
            url += "?" + urllib.parse.urlencode(clean)
    headers = {"Content-Type": "application/json", "X-Correlation-ID": CORRELATION_ID}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        text = exc.read().decode(errors="replace")
        try:
            detail = json.loads(text).get("detail", text)
        except ValueError:
            detail = text
        raise ApiError(exc.code, str(detail) or f"{exc.reason} en {method} {url}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ApiError(503, f"{service} no responde en {base_url(service)} ({exc})") from exc


# ---------- sesión ----------


def save_session(data: dict) -> None:
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    SESSION_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_session() -> dict:
    if not SESSION_FILE.exists():
        return {}
    return json.loads(SESSION_FILE.read_text(encoding="utf-8"))


def current_user_id(explicit: str | None = None) -> str:
    user_id = explicit or load_session().get("user_id")
    if not user_id:
        fail("No hay sesión. Usa 'login' primero o pasa --user.")
    return user_id


# ---------- salida ----------


def table(rows: list[dict], columns: list[str]) -> None:
    if not rows:
        print("(sin resultados)")
        return
    widths = {c: max(len(c), *(len(str(r.get(c, ""))) for r in rows)) for c in columns}
    print("  ".join(c.upper().ljust(widths[c]) for c in columns))
    print("  ".join("-" * widths[c] for c in columns))
    for r in rows:
        print("  ".join(str(r.get(c, "")).ljust(widths[c]) for c in columns))


def show(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def fail(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def run(command) -> None:
    """Ejecuta un comando y convierte los errores HTTP en mensajes legibles."""
    try:
        command()
    except ApiError as exc:
        fail(f"{exc.detail} (HTTP {exc.status}, correlation_id={CORRELATION_ID})")
