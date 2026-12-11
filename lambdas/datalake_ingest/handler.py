"""Lambda de INGESTA ANALÍTICA (obligatoria).

Disparador: cola SQS `urbanmove-datalake-ingest` (suscrita al tópico SNS
`urbanmove-events`, así recibe una copia de TODOS los eventos del sistema).

Para cada mensaje:
1. Lo guarda tal cual en la capa RAW, particionado por fecha y productor:
   raw/year=2026/month=12/day=11/source=rides/<event_id>.json
2. Lo valida (envoltura completa, tipo conocido, campos mínimos de `data`).
   - Válido   -> se normaliza y se guarda en TRUSTED, particionado por tipo y día:
                 trusted/event_type=RideFinished/date=2026-12-11/<event_id>.json
   - Inválido -> se guarda en quarantine/ con el motivo, para revisarlo.
     No se reintenta: un evento mal formado seguiría mal formado.

Tolerancia a fallos:
- Idempotente: el nombre del fichero es el event_id, así que procesar dos
  veces el mismo evento sobrescribe el mismo fichero con el mismo contenido.
- Si falla S3, el mensaje se devuelve en `batchItemFailures`: SQS lo
  reintenta y, tras 3 fallos, lo manda a la DLQ `urbanmove-dlq`.
- Escala en paralelo: Lambda procesa varios lotes de la cola a la vez.
"""

import json
from datetime import datetime, timezone

from lambda_shared.datalake import S3Store
from lambda_shared.logs import log
from validation import validate

FUNCTION = "datalake_ingest"


def parse_timestamp(value) -> datetime:
    try:
        ts = datetime.fromisoformat(str(value))
    except ValueError:
        return datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def raw_key(event: dict | None, message_id: str) -> str:
    event = event if isinstance(event, dict) else {}
    ts = parse_timestamp(event.get("timestamp"))
    source = str(event.get("source") or "unknown")
    name = str(event.get("event_id") or message_id)
    return f"raw/year={ts:%Y}/month={ts:%m}/day={ts:%d}/source={source}/{name}.json"


def trusted_key(event: dict) -> str:
    ts = parse_timestamp(event["timestamp"])
    return f"trusted/event_type={event['event_type']}/date={ts:%Y-%m-%d}/{event['event_id']}.json"


def normalize(event: dict) -> dict:
    """Formato homogéneo para la capa trusted: timestamp en UTC y fecha de ingesta."""
    return {
        **event,
        "timestamp": parse_timestamp(event["timestamp"]).isoformat(),
        "schema_version": int(event["schema_version"]),
        "ingested_at": datetime.now(timezone.utc).isoformat(),
    }


def process_record(record: dict, store) -> str:
    """Procesa un mensaje SQS. Devuelve 'trusted' o 'quarantine'. Lanza si falla S3."""
    body = record.get("body", "")
    message_id = record.get("messageId", "sin-id")
    try:
        event = json.loads(body)
    except (TypeError, ValueError):
        event = None

    # 1. Capa raw: siempre, tal como llegó
    store.put_text(raw_key(event, message_id), body)

    # 2. Validación
    errors = validate(event)
    if errors:
        name = (event or {}).get("event_id") if isinstance(event, dict) else None
        store.put_json(
            f"quarantine/{name or message_id}.json",
            {"errors": errors, "body": body, "message_id": message_id},
        )
        log(FUNCTION, "WARNING", "evento en cuarentena", message_id=message_id, errors=errors)
        return "quarantine"

    # 3. Capa trusted
    store.put_json(trusted_key(event), normalize(event))
    log(
        FUNCTION,
        "INFO",
        "evento ingerido",
        event_id=event["event_id"],
        event_type=event["event_type"],
        correlation_id=event["correlation_id"],
    )
    return "trusted"


def handler(event, context, store=None):
    store = store or S3Store()
    failures = []
    for record in event.get("Records", []):
        try:
            process_record(record, store)
        except Exception as exc:  # noqa: BLE001 - se reintenta ese mensaje, no el lote entero
            log(
                FUNCTION,
                "ERROR",
                "fallo al guardar en el Data Lake",
                message_id=record.get("messageId"),
                error=str(exc),
            )
            failures.append({"itemIdentifier": record.get("messageId")})
    return {"batchItemFailures": failures}
