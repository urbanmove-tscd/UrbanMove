"""Lambda de RECOLOCACIÓN (ampliación).

Disparador: regla programada de EventBridge (cada minuto en local).

1. Lee el data mart de demanda: curated/domain=demanda/latest.json
2. Aplica la regla de planner.py para encontrar zonas con déficit y la
   zona de la que sacar vehículos.
3. Por cada zona con déficit publica `DemandHotspotDetected` en el bus.
4. Por cada recolocación propuesta crea la orden en el microservicio
   relocation (`POST {RELOCATION_URL}/orders`), que publica
   `RelocationOrderCreated`. La app de mantenimiento la ve y la completa.

Tolerancia a fallos:
- Idempotente: si ya hay una orden abierta para el mismo trayecto y tipo
  de vehículo, relocation responde 409 y no se duplica.
- Si relocation está caído, se registra el error y la próxima ejecución
  vuelve a intentarlo con los datos de demanda actualizados.
- La analítica nunca bloquea las reservas ni los viajes: esta Lambda solo
  lee curated/ y escribe órdenes nuevas.
"""

import json
import os
import uuid
from datetime import datetime, timezone

from lambda_shared.datalake import S3Store
from lambda_shared.http import HttpError, call
from lambda_shared.logs import log
from planner import plan_relocations

FUNCTION = "relocation_planner"


def publish_hotspot(sns, topic_arn: str, hotspot: dict, correlation_id: str) -> None:
    event = {
        "event_id": str(uuid.uuid4()),
        "event_type": "DemandHotspotDetected",
        "schema_version": 1,
        "source": "relocation_planner",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "correlation_id": correlation_id,
        "data": {
            "zone_id": hotspot["zone_id"],
            "vehicle_type": hotspot["vehicle_type"],
            "available": hotspot["available"],
            "demand_last_hour": hotspot["demand_last_hour"],
        },
    }
    sns.publish(
        TopicArn=topic_arn,
        Message=json.dumps(event),
        MessageAttributes={"event_type": {"DataType": "String", "StringValue": "DemandHotspotDetected"}},
    )


def run(store, relocation_url: str, sns=None, topic_arn: str | None = None, http_call=call) -> dict:
    correlation_id = f"lambda-relocation-{uuid.uuid4()}"
    try:
        demand = store.get_json("curated/domain=demanda/latest.json")
    except KeyError:
        log(FUNCTION, "WARNING", "todavía no existe el data mart de demanda")
        return {"hotspots": 0, "created": [], "skipped": 0}

    min_available = int(os.getenv("MIN_AVAILABLE", "3"))
    hotspots, orders = plan_relocations(demand["rows"], min_available)

    if sns is not None and topic_arn:
        for hotspot in hotspots:
            publish_hotspot(sns, topic_arn, hotspot, correlation_id)

    created, skipped = [], 0
    for order in orders:
        try:
            result = http_call(
                "POST", f"{relocation_url.rstrip('/')}/orders", body=order, correlation_id=correlation_id
            )
            created.append(result["order_id"])
        except HttpError as exc:
            if exc.status != 409:
                raise
            skipped += 1  # ya había una orden abierta para ese trayecto
    log(
        FUNCTION,
        "INFO",
        "recolocación evaluada",
        correlation_id=correlation_id,
        hotspots=[h["zone_id"] for h in hotspots],
        created=created,
        already_open=skipped,
        demand_generated_at=demand.get("generated_at"),
    )
    return {"hotspots": len(hotspots), "created": created, "skipped": skipped}


def handler(event, context, store=None, sns=None, http_call=call):
    store = store or S3Store()
    topic_arn = os.getenv("EVENTS_TOPIC_ARN")
    if sns is None and topic_arn:
        import boto3

        sns = boto3.client("sns", endpoint_url=os.getenv("AWS_ENDPOINT_URL") or None)
    return run(store, os.getenv("RELOCATION_URL", "http://relocation:8000"), sns, topic_arn, http_call)
