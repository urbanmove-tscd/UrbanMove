"""Lambda de EXPIRACIÓN DE RESERVAS (obligatoria).

Disparador: regla programada de EventBridge cada minuto.

Llama a `POST {RESERVATIONS_URL}/reservations/expire-overdue`. El servicio
reservations pasa a EXPIRED todas las reservas cuyo plazo venció y publica
un `ReservationExpired` por cada una; availability lo escucha y deja el
vehículo otra vez AVAILABLE.

Por qué la lógica está en reservations y no aquí: reservations es el dueño
de sus datos (ningún otro componente toca su base de datos). La Lambda solo
decide CUÁNDO se revisa.

Tolerancia a fallos:
- Timeout y reintentos en la llamada HTTP (lambda_shared/http.py).
- La operación es idempotente: si la Lambda se ejecuta dos veces, la
  segunda no encuentra nada que expirar y no publica eventos duplicados.
- Si reservations está caído, la Lambda falla y la próxima ejecución (un
  minuto después) lo vuelve a intentar. Además, reservations expira por sí
  mismo una reserva vencida si alguien intenta confirmarla o usarla.
"""

import os
import uuid

from lambda_shared.http import call
from lambda_shared.logs import log

FUNCTION = "reservation_expiration"


def expire_overdue(reservations_url: str, correlation_id: str, http_call=call) -> list[str]:
    expired = http_call(
        "POST",
        f"{reservations_url.rstrip('/')}/reservations/expire-overdue",
        correlation_id=correlation_id,
    )
    return [r["reservation_id"] for r in expired or []]


def handler(event, context, http_call=call):
    correlation_id = f"lambda-expiration-{uuid.uuid4()}"
    url = os.getenv("RESERVATIONS_URL", "http://reservations:8000")
    try:
        expired = expire_overdue(url, correlation_id, http_call)
    except Exception as exc:
        log(
            FUNCTION,
            "ERROR",
            "no se pudieron expirar reservas",
            correlation_id=correlation_id,
            error=str(exc),
        )
        raise  # la invocación queda como fallida y la siguiente lo reintenta
    log(
        FUNCTION,
        "INFO",
        "reservas expiradas",
        correlation_id=correlation_id,
        count=len(expired),
        reservation_ids=expired,
    )
    return {"expired": expired}
