"""Tests de la lógica de analytics con data marts de ejemplo (sin S3 ni FastAPI)."""

import pytest

from app.adapters.dlq import NoDeadLetterMonitor
from app.adapters.marts import LocalMartRepository
from app.domain.model import MartNotFound, StorageUnavailable
from app.service import AnalyticsService

SAMPLE = {
    "flota": [
        {"zone_id": "Z01", "vehicle_type": "SCOOTER", "status": "AVAILABLE", "vehicles": 2},
        {"zone_id": "Z01", "vehicle_type": "BIKE", "status": "IN_USE", "vehicles": 1},
        {"zone_id": "Z02", "vehicle_type": "SCOOTER", "status": "CHARGING", "vehicles": 3},
    ],
    "demanda": [
        {
            "zone_id": "Z01",
            "vehicle_type": "SCOOTER",
            "available": 2,
            "demand_last_hour": 12,
            "status": "DEFICIT",
        },
        {
            "zone_id": "Z02",
            "vehicle_type": "SCOOTER",
            "available": 8,
            "demand_last_hour": 1,
            "status": "EXCESS",
        },
    ],
    "reservas": [
        {"zone_id": "Z01", "created": 10, "cancelled": 2, "expired": 3, "unused_pct": 50.0},
        {"zone_id": "Z02", "created": 10, "cancelled": 0, "expired": 0, "unused_pct": 0.0},
    ],
    "viajes": [
        {"origin_zone": "Z01", "destination_zone": "Z02", "hour": 9, "rides": 3, "avg_duration_min": 10},
        {"origin_zone": "Z02", "destination_zone": "Z01", "hour": 18, "rides": 1, "avg_duration_min": 20},
    ],
    "mantenimiento": [
        {
            "vehicle_id": "S-1",
            "withdrawals": 2,
            "charge": 1,
            "repair": 1,
            "review": 0,
            "battery_low_alerts": 1,
            "minutes_out_of_service": 90.0,
            "out_of_service": True,
        }
    ],
    "operaciones": [
        {"order_id": "RL1", "status": "COMPLETED", "delay_min": 30.0},
        {"order_id": "RL2", "status": "CREATED", "delay_min": None},
    ],
}


class FakeRepo:
    def __init__(self, marts):
        self.marts = marts
        self.loads = 0
        self.down = False

    def ping(self):
        if self.down:
            raise ConnectionError("S3 caído")

    def load(self, name):
        self.loads += 1
        if self.down:
            raise ConnectionError("S3 caído")
        if name not in self.marts:
            return None
        return {
            "mart": name,
            "generated_at": "2026-12-11T12:00:00+00:00",
            "events_used": 50,
            "rows": self.marts[name],
        }


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def ctx():
    repo, clock = FakeRepo(SAMPLE), Clock()
    return AnalyticsService(repo, NoDeadLetterMonitor(), cache_seconds=15, clock=clock), repo, clock


def test_flota_por_estado_incluye_todos_los_estados(ctx):
    service, _, _ = ctx
    fleet = service.fleet()
    assert fleet["total"] == 6
    assert fleet["by_status"]["AVAILABLE"] == 2
    assert fleet["by_status"]["CHARGING"] == 3
    assert fleet["by_status"]["RETIRED"] == 0
    assert fleet["by_zone"]["Z01"] == {"AVAILABLE": 2, "IN_USE": 1}


def test_demanda_separa_deficit_y_exceso(ctx):
    service, _, _ = ctx
    demand = service.demand()
    assert [r["zone_id"] for r in demand["deficit"]] == ["Z01"]
    assert [r["zone_id"] for r in demand["excess"]] == ["Z02"]
    assert service.demand(zone="Z02")["deficit"] == []


def test_reservas_y_viajes(ctx):
    service, _, _ = ctx
    assert service.reservations()["unused_pct"] == 25.0
    rides = service.rides()
    assert rides["total"] == 4
    assert rides["avg_duration_min"] == 12.5
    assert rides["top_routes"][0] == {"origin_zone": "Z01", "destination_zone": "Z02", "rides": 3}


def test_mantenimiento_y_operaciones(ctx):
    service, _, _ = ctx
    maintenance = service.maintenance()
    assert maintenance["vehicles_out_of_service"] == 1
    assert maintenance["avg_minutes_out_of_service"] == 45.0
    operations = service.operations()
    assert (operations["created"], operations["completed"], operations["avg_delay_min"]) == (2, 1, 30.0)


def test_data_mart_no_generado_da_indicadores_a_cero():
    service = AnalyticsService(FakeRepo({}), NoDeadLetterMonitor())
    assert service.fleet()["total"] == 0
    assert service.operations()["created"] == 0
    with pytest.raises(MartNotFound):
        service.get_mart("flota")


def test_data_mart_desconocido(ctx):
    service, _, _ = ctx
    with pytest.raises(MartNotFound):
        service.get_mart("inventado")


def test_cache_evita_leer_s3_en_cada_peticion(ctx):
    service, repo, clock = ctx
    service.fleet()
    service.fleet()
    assert repo.loads == 1
    clock.t = 20  # caduca la caché
    service.fleet()
    assert repo.loads == 2


def test_si_s3_cae_se_sirve_la_ultima_copia(ctx):
    service, repo, clock = ctx
    service.get_mart("flota")
    repo.down = True
    clock.t = 60
    mart = service.get_mart("flota")
    assert mart.stale is True
    assert len(mart.rows) == 3


def test_si_s3_cae_sin_cache_es_un_error():
    repo = FakeRepo(SAMPLE)
    repo.down = True
    with pytest.raises(StorageUnavailable):
        AnalyticsService(repo, NoDeadLetterMonitor()).get_mart("flota")


def test_overview_y_system(ctx):
    service, _, _ = ctx
    overview = service.overview()
    assert set(overview) == {
        "fleet",
        "demand",
        "reservations",
        "rides",
        "maintenance",
        "operations",
        "users",
        "system",
    }
    assert overview["system"]["dead_letter_messages"] is None
    assert overview["system"]["marts_age_seconds"] is not None


def test_repositorio_local(tmp_path):
    folder = tmp_path / "curated" / "domain=flota"
    folder.mkdir(parents=True)
    (folder / "latest.json").write_text('{"mart": "flota", "rows": []}', encoding="utf-8")
    repo = LocalMartRepository(str(tmp_path))
    assert repo.load("flota") == {"mart": "flota", "rows": []}
    assert repo.load("demanda") is None
