import json

from handler import run
from lambda_shared.datalake import MemoryStore
from lambda_shared.http import HttpError
from planner import plan_relocations


def row(zone, available, demand, status, vtype="SCOOTER"):
    return {
        "zone_id": zone,
        "vehicle_type": vtype,
        "available": available,
        "demand_last_hour": demand,
        "status": status,
    }


def test_mueve_desde_la_zona_con_mas_sobrantes():
    rows = [row("Z01", 1, 15, "DEFICIT"), row("Z02", 8, 1, "EXCESS"), row("Z03", 5, 4, "OK")]
    hotspots, orders = plan_relocations(rows, min_available=3)
    assert [h["zone_id"] for h in hotspots] == ["Z01"]
    assert orders == [
        {
            "from_zone": "Z02",
            "to_zone": "Z01",
            "vehicle_type": "SCOOTER",
            "quantity": 2,
            "reason": "Déficit en Z01: 1 disponibles y 15 intentos de uso en la última hora",
        }
    ]


def test_no_mezcla_tipos_de_vehiculo():
    rows = [row("Z01", 0, 12, "DEFICIT", "BIKE"), row("Z02", 9, 0, "EXCESS", "SCOOTER")]
    hotspots, orders = plan_relocations(rows)
    assert len(hotspots) == 1
    assert orders == []


def test_no_deja_al_origen_por_debajo_de_su_demanda():
    # Z02 tiene 6 pero su propia demanda es 5: solo le sobra 1
    rows = [row("Z01", 0, 20, "DEFICIT"), row("Z02", 6, 5, "OK")]
    _, orders = plan_relocations(rows)
    assert orders[0]["quantity"] == 1


def test_el_mismo_origen_no_se_reparte_dos_veces():
    rows = [row("Z01", 0, 20, "DEFICIT"), row("Z04", 0, 12, "DEFICIT"), row("Z02", 7, 0, "EXCESS")]
    _, orders = plan_relocations(rows)  # a Z02 le sobran 4
    assert [(o["to_zone"], o["quantity"]) for o in orders] == [("Z01", 3), ("Z04", 1)]


class FakeSNS:
    def __init__(self):
        self.messages = []

    def publish(self, TopicArn, Message, MessageAttributes):
        self.messages.append(json.loads(Message))


def test_run_publica_hotspot_y_crea_orden():
    store = MemoryStore()
    store.put_json(
        "curated/domain=demanda/latest.json",
        {"generated_at": "x", "rows": [row("Z01", 1, 15, "DEFICIT"), row("Z02", 8, 1, "EXCESS")]},
    )
    created = []

    def fake_call(method, url, body=None, correlation_id=None):
        created.append((url, body))
        return {"order_id": "RL-1"}

    sns = FakeSNS()
    result = run(store, "http://relocation:8000", sns, "arn:topic", fake_call)

    assert result == {"hotspots": 1, "created": ["RL-1"], "skipped": 0}
    assert created[0][0] == "http://relocation:8000/orders"
    assert sns.messages[0]["event_type"] == "DemandHotspotDetected"
    assert sns.messages[0]["data"]["zone_id"] == "Z01"


def test_orden_ya_abierta_no_se_duplica():
    store = MemoryStore()
    store.put_json(
        "curated/domain=demanda/latest.json",
        {"rows": [row("Z01", 1, 15, "DEFICIT"), row("Z02", 8, 1, "EXCESS")]},
    )

    def conflict(*args, **kwargs):
        raise HttpError(409, "ya hay una orden abierta")

    assert run(store, "http://relocation:8000", http_call=conflict) == {
        "hotspots": 1,
        "created": [],
        "skipped": 1,
    }


def test_sin_data_mart_de_demanda_no_hace_nada():
    assert run(MemoryStore(), "http://relocation:8000") == {"hotspots": 0, "created": [], "skipped": 0}
