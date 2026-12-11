"""Tests de la API de analytics (FastAPI TestClient) con data marts en una carpeta local."""

import json

import pytest
from fastapi.testclient import TestClient


def write_mart(root, name, rows):
    folder = root / "curated" / f"domain={name}"
    folder.mkdir(parents=True, exist_ok=True)
    document = {"mart": name, "generated_at": "2026-12-11T12:00:00+00:00", "events_used": 10, "rows": rows}
    (folder / "latest.json").write_text(json.dumps(document), encoding="utf-8")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MARTS_DIR", str(tmp_path))
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    write_mart(
        tmp_path,
        "flota",
        [{"zone_id": "Z01", "vehicle_type": "SCOOTER", "status": "AVAILABLE", "vehicles": 4}],
    )
    write_mart(
        tmp_path,
        "demanda",
        [
            {
                "zone_id": "Z01",
                "vehicle_type": "SCOOTER",
                "available": 1,
                "demand_last_hour": 11,
                "status": "DEFICIT",
            }
        ],
    )
    from app.main import app

    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["service"] == "analytics"


def test_lista_de_data_marts(client):
    marts = {m["mart"]: m for m in client.get("/marts").json()}
    assert marts["flota"]["rows"] == 1
    assert marts["viajes"]["generated_at"] is None  # aún no generado


def test_data_mart_por_nombre(client):
    r = client.get("/marts/flota")
    assert r.status_code == 200
    assert r.json()["rows"][0]["vehicles"] == 4


def test_data_mart_no_disponible_da_404(client):
    assert client.get("/marts/viajes").status_code == 404
    assert client.get("/marts/inventado").status_code == 404


def test_kpis(client):
    assert client.get("/kpis/fleet").json()["by_status"]["AVAILABLE"] == 4
    deficit = client.get("/kpis/demand", params={"status": "DEFICIT"}).json()["zones"]
    assert deficit[0]["zone_id"] == "Z01"
    overview = client.get("/kpis/overview").json()
    assert overview["rides"]["total"] == 0
    assert overview["demand"]["deficit"][0]["demand_last_hour"] == 11
