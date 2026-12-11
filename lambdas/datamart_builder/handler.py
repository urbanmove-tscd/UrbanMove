"""Lambda de CONSTRUCCIÓN DE DATA MARTS (ampliación).

Disparador: regla programada de EventBridge (cada minuto en local).

1. Lee todos los eventos de la capa TRUSTED del Data Lake.
2. Calcula los data marts con las funciones puras de marts.py.
3. Escribe cada data mart en la capa CURATED:
   curated/domain=<mart>/latest.json                 -> lo que lee analytics
   curated/domain=<mart>/date=2026-12-11/snapshot.json -> foto del día (antes/después)

Tolerancia a fallos: si la Lambda falla, los data marts anteriores siguen en
curated/ y analytics los sigue sirviendo (datos algo más antiguos, pero el
dashboard no se cae). La siguiente ejecución programada los recalcula, porque
el cálculo es determinista a partir de trusted/ (no hay estado intermedio que
se pueda corromper).
"""

import os
from datetime import datetime, timezone

from lambda_shared.datalake import S3Store
from lambda_shared.logs import log
from marts import build_all

FUNCTION = "datamart_builder"


def load_trusted_events(store) -> list[dict]:
    events = []
    for key in store.list_keys("trusted/"):
        if key.endswith(".json"):
            events.append(store.get_json(key))
    return events


def build_and_store(store, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(timezone.utc)
    events = load_trusted_events(store)
    marts = build_all(events, now)
    for name, rows in marts.items():
        document = {
            "mart": name,
            "generated_at": now.isoformat(),
            "events_used": len(events),
            "rows": rows,
        }
        store.put_json(f"curated/domain={name}/latest.json", document)
        store.put_json(f"curated/domain={name}/date={now:%Y-%m-%d}/snapshot.json", document)
    return {name: len(rows) for name, rows in marts.items()}


def handler(event, context, store=None):
    store = store or S3Store()
    started = datetime.now(timezone.utc)
    sizes = build_and_store(store)
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    log(FUNCTION, "INFO", "data marts actualizados", rows=sizes, seconds=round(elapsed, 2))
    return {"marts": sizes, "bucket": os.getenv("DATALAKE_BUCKET", "urbanmove-datalake")}
