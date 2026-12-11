import json

from handler import handler
from lambda_shared.datalake import MemoryStore


def make_event(event_type="RideFinished", **data):
    return {
        "event_id": "ev-1",
        "event_type": event_type,
        "schema_version": 1,
        "source": "rides",
        "timestamp": "2026-12-11T10:15:00.123456+00:00",
        "correlation_id": "corr-1",
        "data": data
        or {
            "ride_id": "R1",
            "user_id": "U1",
            "vehicle_id": "S-1",
            "origin_zone": "Z01",
            "destination_zone": "Z02",
            "duration_min": 12.5,
        },
    }


def sqs(*bodies):
    return {"Records": [{"messageId": f"m{i}", "body": body} for i, body in enumerate(bodies)]}


def test_evento_valido_va_a_raw_y_trusted_particionado():
    store = MemoryStore()
    result = handler(sqs(json.dumps(make_event())), None, store=store)

    assert result == {"batchItemFailures": []}
    assert store.list_keys("raw/") == ["raw/year=2026/month=12/day=11/source=rides/ev-1.json"]
    assert store.list_keys("trusted/") == ["trusted/event_type=RideFinished/date=2026-12-11/ev-1.json"]
    trusted = store.get_json("trusted/event_type=RideFinished/date=2026-12-11/ev-1.json")
    assert trusted["correlation_id"] == "corr-1"
    assert "ingested_at" in trusted


def test_reprocesar_el_mismo_evento_no_duplica():
    store = MemoryStore()
    body = json.dumps(make_event())
    handler(sqs(body), None, store=store)
    handler(sqs(body), None, store=store)
    assert len(store.list_keys("trusted/")) == 1
    assert len(store.list_keys("raw/")) == 1


def test_evento_sin_campos_va_a_cuarentena_y_no_se_reintenta():
    store = MemoryStore()
    bad = make_event("RideFinished", ride_id="R1")  # faltan campos de data
    result = handler(sqs(json.dumps(bad)), None, store=store)

    assert result == {"batchItemFailures": []}
    assert store.list_keys("trusted/") == []
    assert len(store.list_keys("raw/")) == 1  # raw guarda todo
    quarantine = store.get_json("quarantine/ev-1.json")
    assert any("destination_zone" in e for e in quarantine["errors"])


def test_json_invalido_se_guarda_en_raw_y_cuarentena():
    store = MemoryStore()
    handler(sqs("esto no es json"), None, store=store)
    assert store.list_keys("raw/")[0].endswith("source=unknown/m0.json")
    assert store.list_keys("quarantine/") == ["quarantine/m0.json"]


def test_tipo_desconocido_va_a_cuarentena():
    store = MemoryStore()
    handler(sqs(json.dumps(make_event("EventoInventado", x=1))), None, store=store)
    assert store.list_keys("trusted/") == []
    assert "desconocido" in store.get_json("quarantine/ev-1.json")["errors"][0]


class BrokenStore(MemoryStore):
    def put_text(self, key, text):
        raise ConnectionError("S3 caído")


def test_si_falla_s3_el_mensaje_se_reintenta():
    result = handler(sqs(json.dumps(make_event())), None, store=BrokenStore())
    assert result == {"batchItemFailures": [{"itemIdentifier": "m0"}]}
