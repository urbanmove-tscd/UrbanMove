import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # para importar handler.py

import handler  # noqa: E402


class FakeS3:
    """S3 falso: guarda en un diccionario en memoria."""

    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, **kwargs):
        self.objects[Key] = Body


class BrokenS3:
    def put_object(self, **kwargs):
        raise ConnectionError("S3 caído")


def make_event(**overrides):
    event = {
        "event_id": "evt-1",
        "event_type": "RideFinished",
        "schema_version": 1,
        "source": "rides",
        "timestamp": "2026-12-10T12:00:00+00:00",
        "correlation_id": "corr-1",
        "data": {"ride_id": "r-1"},
    }
    event.update(overrides)
    return event


def sqs_batch(*bodies):
    return {"Records": [{"messageId": f"msg-{i}", "body": b} for i, b in enumerate(bodies)]}


def keys_with(prefix, s3):
    return [k for k in s3.objects if k.startswith(prefix)]


def test_evento_valido_va_a_raw_y_trusted():
    s3 = FakeS3()
    result = handler.handler(sqs_batch(json.dumps(make_event())), None, s3=s3)

    assert result == {"batchItemFailures": []}
    assert "raw/year=2026/month=12/day=10/source=rides/evt-1.json" in s3.objects
    assert "trusted/event_type=RideFinished/year=2026/month=12/day=10/evt-1.json" in s3.objects


def test_trusted_lleva_hora_de_ingesta_y_raw_no():
    s3 = FakeS3()
    handler.handler(sqs_batch(json.dumps(make_event())), None, s3=s3)

    raw = json.loads(s3.objects[keys_with("raw/", s3)[0]])
    trusted = json.loads(s3.objects[keys_with("trusted/", s3)[0]])
    assert "ingested_at" not in raw
    assert "ingested_at" in trusted


def test_evento_sin_campos_va_a_rejected():
    s3 = FakeS3()
    bad = make_event()
    del bad["correlation_id"]
    handler.handler(sqs_batch(json.dumps(bad)), None, s3=s3)

    assert keys_with("raw/", s3)
    assert "rejected/msg-0.json" in s3.objects
    assert not keys_with("trusted/", s3)


def test_event_type_inventado_va_a_rejected():
    s3 = FakeS3()
    handler.handler(sqs_batch(json.dumps(make_event(event_type="Inventado"))), None, s3=s3)

    assert "rejected/msg-0.json" in s3.objects
    assert not keys_with("trusted/", s3)


def test_cuerpo_que_no_es_json():
    s3 = FakeS3()
    handler.handler(sqs_batch("esto no es json"), None, s3=s3)

    assert "raw/unparseable/msg-0.json" in s3.objects
    assert "rejected/msg-0.json" in s3.objects


def test_evento_duplicado_no_duplica_ficheros():
    s3 = FakeS3()
    body = json.dumps(make_event())
    handler.handler(sqs_batch(body, body), None, s3=s3)

    assert len(keys_with("trusted/", s3)) == 1  # idempotencia


def test_si_s3_falla_se_devuelve_solo_ese_mensaje():
    result = handler.handler(sqs_batch(json.dumps(make_event())), None, s3=BrokenS3())

    # SQS reintentará solo msg-0 y, tras 3 fallos, irá a la DLQ
    assert result == {"batchItemFailures": [{"itemIdentifier": "msg-0"}]}


class S3QueFallaConEvt2(FakeS3):
    """S3 que falla solo al guardar el evento evt-2."""

    def put_object(self, Bucket, Key, Body, **kwargs):
        if "evt-2" in Key:
            raise ConnectionError("fallo puntual")
        super().put_object(Bucket, Key, Body, **kwargs)


def test_un_fallo_no_afecta_al_resto_del_lote():
    s3 = S3QueFallaConEvt2()
    lote = sqs_batch(json.dumps(make_event()), json.dumps(make_event(event_id="evt-2")))

    result = handler.handler(lote, None, s3=s3)

    assert result == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}  # solo se reintenta evt-2
    assert any("evt-1" in k for k in keys_with("trusted/", s3))  # evt-1 sí se guardó


@pytest.mark.parametrize("field", ["event_id", "event_type", "source", "correlation_id", "timestamp"])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_campo_de_texto_vacio_va_a_rejected(field, value):
    s3 = FakeS3()
    handler.handler(sqs_batch(json.dumps(make_event(**{field: value}))), None, s3=s3)

    assert "rejected/msg-0.json" in s3.objects
    assert not keys_with("trusted/", s3)


def test_event_id_no_crea_none_json():
    s3 = FakeS3()
    handler.handler(sqs_batch(json.dumps(make_event(event_id=None))), None, s3=s3)

    assert not any("None.json" in k for k in s3.objects)
    assert "raw/unparseable/msg-0.json" in s3.objects  # raw se crea igualmente


def test_schema_version_booleano_va_a_rejected():
    s3 = FakeS3()
    handler.handler(sqs_batch(json.dumps(make_event(schema_version=True))), None, s3=s3)

    assert "rejected/msg-0.json" in s3.objects
    assert not keys_with("trusted/", s3)
