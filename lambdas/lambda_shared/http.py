"""Llamadas HTTP de las Lambdas a los microservicios.

Tolerancia a fallos:
- Timeout corto en cada intento: una Lambda nunca se queda colgada esperando.
- Reintentos con espera creciente (0,5 s, 1 s...) si el servicio no responde
  o devuelve 5xx. Un 4xx no se reintenta: repetir la misma petición no lo arregla.
- Se envía X-Correlation-ID para poder seguir el flujo en los logs.

Solo usa la librería estándar: no hace falta empaquetar dependencias.
"""

import json
import time
import urllib.error
import urllib.request


class HttpError(Exception):
    """El servicio respondió con un error 4xx (no se reintenta)."""

    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(f"HTTP {status}: {detail}")


class ServiceUnavailable(Exception):
    """El servicio no respondió o devolvió 5xx tras todos los reintentos."""


def call(
    method: str,
    url: str,
    body: dict | None = None,
    correlation_id: str | None = None,
    timeout: float = 3.0,
    retries: int = 2,
    backoff: float = 0.5,
    sleep=time.sleep,
) -> dict | list | None:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id

    last_error = ""
    for attempt in range(retries + 1):
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            if exc.code < 500:
                raise HttpError(exc.code, detail) from exc
            last_error = f"HTTP {exc.code}: {detail}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_error = str(exc)
        if attempt < retries:
            sleep(backoff * (2**attempt))
    raise ServiceUnavailable(f"{method} {url} falló tras {retries + 1} intentos: {last_error}")
