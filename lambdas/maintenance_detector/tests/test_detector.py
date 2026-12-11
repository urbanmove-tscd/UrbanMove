import json

from handler import decide, handler
from lambda_shared.http import HttpError, ServiceUnavailable


def sqs(*events):
    return {
        "Records": [
            {"messageId": f"m{i}", "body": e if isinstance(e, str) else json.dumps(e)}
            for i, e in enumerate(events)
        ]
    }


def event(event_type, **data):
    return {"event_type": event_type, "correlation_id": "corr-1", "data": data}


class FakeMaintenance:
    def __init__(self, error=None):
        self.error = error
        self.orders = []

    def __call__(self, method, url, body=None, correlation_id=None):
        if self.error:
            raise self.error
        self.orders.append((url, body, correlation_id))
        return {"order_id": f"M-{len(self.orders)}"}


def test_bateria_baja_crea_orden_de_recarga():
    fake = FakeMaintenance()
    result = handler(
        sqs(event("VehicleBatteryLow", vehicle_id="S-1", battery_level=12)), None, http_call=fake
    )
    assert result == {"batchItemFailures": []}
    url, body, correlation_id = fake.orders[0]
    assert url == "http://maintenance:8000/orders"
    assert body["vehicle_id"] == "S-1" and body["type"] == "CHARGE"
    assert correlation_id == "corr-1"


def test_viaje_terminado_con_poca_bateria():
    order = decide(event("RideFinished", ride_id="T1", vehicle_id="S-2", battery_level=15), threshold=20)
    assert order["type"] == "CHARGE"
    assert (
        decide(event("RideFinished", ride_id="T1", vehicle_id="S-2", battery_level=80), threshold=20) is None
    )
    assert (
        decide(event("RideFinished", ride_id="T1", vehicle_id="S-2", battery_level=None), threshold=20)
        is None
    )


def test_otros_eventos_se_ignoran():
    fake = FakeMaintenance()
    handler(sqs(event("VehicleReserved", vehicle_id="S-1")), None, http_call=fake)
    assert fake.orders == []


def test_orden_ya_abierta_no_es_un_error():
    fake = FakeMaintenance(error=HttpError(409, "El vehículo ya tiene una orden abierta"))
    result = handler(sqs(event("VehicleBatteryLow", vehicle_id="S-1", battery_level=5)), None, http_call=fake)
    assert result == {"batchItemFailures": []}


def test_maintenance_caido_devuelve_el_mensaje_para_reintentar():
    fake = FakeMaintenance(error=ServiceUnavailable("connection refused"))
    result = handler(
        sqs(
            event("VehicleReserved", vehicle_id="S-9"),
            event("VehicleBatteryLow", vehicle_id="S-1", battery_level=5),
        ),
        None,
        http_call=fake,
    )
    # solo falla el que necesitaba a maintenance; el otro no se reintenta
    assert result == {"batchItemFailures": [{"itemIdentifier": "m1"}]}


def test_mensaje_corrupto_se_reintenta_y_acaba_en_dlq():
    result = handler(sqs("{no es json"), None, http_call=FakeMaintenance())
    assert result == {"batchItemFailures": [{"itemIdentifier": "m0"}]}
