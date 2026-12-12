import io
import json
import sys
from pathlib import Path

# Importamos handler.py desde el directorio padre (lambdas/datamart_builder)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import handler  # noqa: E402


class FakeS3:
    """S3 falso: guarda en un diccionario en memoria."""

    def __init__(self, files=None, page_size=1000):
        self.objects = dict(files or {})
        self.page_size = page_size

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        """Simula la paginación de S3: devuelve como máximo self.page_size objetos por llamada."""
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = keys[start : start + self.page_size]
        response = {"Contents": [{"Key": k} for k in page]}
        if start + self.page_size < len(keys):
            response["IsTruncated"] = True
            response["NextContinuationToken"] = str(start + self.page_size)
        return response

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body, **kwargs):
        self.objects[Key] = Body


def purchased(vehicle_id, zone, minute=0):
    """Crea un evento VehiclePurchased de una bici."""
    return {
        "event_type": "VehiclePurchased",
        "timestamp": f"2026-12-12T10:{minute:02d}:00+00:00",
        "data": {"vehicle_id": vehicle_id, "vehicle_type": "BIKE", "initial_zone": zone},
    }


def trusted_files(events):
    """Convierte una lista de eventos en ficheros de trusted/."""
    return {f"trusted/event_type=X/evt-{i}.json": json.dumps(e).encode() for i, e in enumerate(events)}


def read_curated(s3, name):
    """Lee lo que el handler escribió en curated/ para un data mart."""
    return json.loads(s3.objects[f"curated/domain={name}/latest.json"])


def test_escribe_un_fichero_por_data_mart():
    s3 = FakeS3(trusted_files([purchased("B-1", "Z1")]))
    handler.handler({}, None, s3=s3)
    for name in ["viajes", "reservas", "usuarios", "usuarios_activos", "flota"]:
        assert f"curated/domain={name}/latest.json" in s3.objects


def test_flota_cuenta_las_bicis_de_trusted():
    s3 = FakeS3(trusted_files([purchased("B-1", "Z1", 0), purchased("B-2", "Z1", 1)]))
    handler.handler({}, None, s3=s3)
    assert read_curated(s3, "flota") == [
        {"zone_id": "Z1", "vehicle_type": "BIKE", "status": "AVAILABLE", "vehicles": 2}
    ]


def test_trusted_vacio_genera_tablas_vacias():
    s3 = FakeS3()
    summary = handler.handler({}, None, s3=s3)
    assert summary == {"viajes": 0, "reservas": 0, "usuarios": 0, "usuarios_activos": 0, "flota": 0}


def test_ignora_ficheros_que_no_son_json():
    files = trusted_files([purchased("B-1", "Z1")])
    files["trusted/basura.txt"] = b"esto no es json"
    s3 = FakeS3(files)
    handler.handler({}, None, s3=s3)
    assert read_curated(s3, "flota")[0]["vehicles"] == 1


def test_lee_todas_las_paginas_de_s3():
    eventos = [purchased(f"B-{i}", "Z1", i) for i in range(5)]
    s3 = FakeS3(trusted_files(eventos), page_size=2)  # 5 ficheros en páginas de 2 -> 3 vueltas
    handler.handler({}, None, s3=s3)
    assert read_curated(s3, "flota")[0]["vehicles"] == 5


def test_es_idempotente():
    s3 = FakeS3(trusted_files([purchased("B-1", "Z1")]))
    handler.handler({}, None, s3=s3)
    handler.handler({}, None, s3=s3)
    assert read_curated(s3, "flota")[0]["vehicles"] == 1
