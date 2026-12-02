"""Adaptador de salida: llama al microservicio reservations por HTTP.

Implementa ports.ReservationClient. Solo se usa si está definida la
variable de entorno RESERVATIONS_URL (ver main.py).

Contrato de reservations (ver docs/reservations.md):
    GET  {RESERVATIONS_URL}/reservations/{id}          -> la reserva (404 si no existe)
    POST {RESERVATIONS_URL}/reservations/{id}/fulfill  -> 200, o 409 si ya no está activa

Antes de consumir la reserva se comprueba que es de ese usuario y de ese
vehículo: con el id de una reserva ajena no se puede iniciar un viaje.

Tolerancia a fallos: timeout corto. Si reservations no responde se lanza
ReservationsServiceDown (503) y el viaje no empieza. Se reenvía el
X-Correlation-ID para seguir la petición en los logs de ambos servicios.
"""

import json
import urllib.error
import urllib.request

from urbanmove_common.logging_utils import CORRELATION_HEADER, get_correlation_id

from ..domain.model import ReservationNotValid, ReservationsServiceDown
from ..ports.ports import ReservationClient


class HttpReservationClient(ReservationClient):
    def __init__(self, base_url: str, timeout_seconds: float = 2.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout_seconds

    def _call(self, method: str, path: str) -> dict:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            method=method,
            headers={CORRELATION_HEADER: get_correlation_id()},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ReservationNotValid("La reserva no existe") from exc
            if exc.code == 409:
                detail = json.loads(exc.read() or b"{}").get("detail", "La reserva ya no está activa")
                raise ReservationNotValid(detail) from exc
            raise ReservationsServiceDown(f"reservations respondió {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise ReservationsServiceDown(str(exc)) from exc

    def fulfill(self, reservation_id: str, user_id: str, vehicle_id: str) -> None:
        reservation = self._call("GET", f"/reservations/{reservation_id}")
        if reservation.get("user_id") != user_id:
            raise ReservationNotValid("La reserva no pertenece a este usuario")
        if reservation.get("vehicle_id") != vehicle_id:
            raise ReservationNotValid("La reserva es de otro vehículo")
        self._call("POST", f"/reservations/{reservation_id}/fulfill")
