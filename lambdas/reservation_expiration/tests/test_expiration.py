import pytest
from handler import handler
from lambda_shared.http import ServiceUnavailable


def test_llama_a_reservations_y_devuelve_las_expiradas(monkeypatch):
    monkeypatch.setenv("RESERVATIONS_URL", "http://reservations:8000/")
    calls = []

    def fake_call(method, url, **kwargs):
        calls.append((method, url, kwargs["correlation_id"]))
        return [{"reservation_id": "R-1"}, {"reservation_id": "R-2"}]

    result = handler({}, None, http_call=fake_call)

    assert result == {"expired": ["R-1", "R-2"]}
    assert calls[0][:2] == ("POST", "http://reservations:8000/reservations/expire-overdue")
    assert calls[0][2].startswith("lambda-expiration-")


def test_sin_reservas_vencidas():
    assert handler({}, None, http_call=lambda *a, **k: []) == {"expired": []}


def test_si_reservations_esta_caido_la_invocacion_falla():
    def down(*args, **kwargs):
        raise ServiceUnavailable("timeout")

    with pytest.raises(ServiceUnavailable):
        handler({}, None, http_call=down)
