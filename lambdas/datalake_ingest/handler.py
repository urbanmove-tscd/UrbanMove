"""Lambda datalake_ingest.

Disparador: cola SQS urbanmove-datalake-ingest (suscrita al tópico SNS urbanmove-events).
Por cada evento:
  1. Lo guarda TAL CUAL en raw/       -> auditoría, nunca se pierde nada.
  2. Lo valida (campos obligatorios, tipos y event_type conocido).
  3. Si es válido, lo guarda en trusted/ añadiendo la hora de ingesta (ingested_at).
  4. Si no es válido, lo guarda en rejected/ junto con el motivo.

Particiones year=/month=/day= (PDF, sección 8.1).
El nombre del fichero es el event_id -> si llega el mismo evento dos veces,
se sobrescribe el mismo fichero: la operación es IDEMPOTENTE.

Tolerancia a fallos: si falla un mensaje (por ejemplo, S3 caído), solo ese
mensaje se devuelve en batchItemFailures. SQS reintenta únicamente ese y, tras
3 fallos, lo manda a la DLQ urbanmove-dlq. El resto del lote no se repite.
"""

import json
import os
from datetime import datetime, timezone

import boto3

BUCKET = os.getenv("BUCKET", "urbanmove-datalake")

REQUIRED_FIELDS = [
    "event_id",
    "event_type",
    "schema_version",
    "source",
    "timestamp",
    "correlation_id",
    "data",
]

# Catálogo de eventos (igual que shared/urbanmove_common/events.py).
EVENT_TYPES = {
    "UserRegistered",
    "VehiclePurchased",
    "VehicleReserved",
    "ReservationCancelled",
    "ReservationExpired",
    "RideStarted",
    "RideFinished",
    "VehicleBatteryLow",
    "VehicleWithdrawnForMaintenance",
    "VehicleReturnedToService",
    "DemandHotspotDetected",
    "RelocationOrderCreated",
    "RelocationOrderCompleted",
}

# Campos que tienen que ser texto con contenido
TEXT_FIELDS = [
    "event_id",
    "event_type",
    "source",
    "correlation_id",
    "timestamp",
]


def is_non_empty_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def log(level: str, msg: str, **fields) -> None:
    """Log estructurado en JSON (incluye correlation_id cuando lo hay)."""
    print(json.dumps({"level": level, "service": "datalake_ingest", "msg": msg, **fields}))


def get_s3_client():
    # En LocalStack, AWS_ENDPOINT_URL apunta a LocalStack; en AWS real no existe.
    return boto3.client("s3", endpoint_url=os.getenv("AWS_ENDPOINT_URL"))


def validate(event: dict) -> list[str]:
    """Devuelve la lista de errores. Lista vacía = evento válido."""
    errors = [f"falta el campo '{f}'" for f in REQUIRED_FIELDS if f not in event]
    if errors:
        return errors
    # Existir no es suficiente: los campos obligatorios deben ser strings no vacíos.

    errors = [
        f"el campo '{f}' debe ser un texto no vacío" for f in TEXT_FIELDS if not is_non_empty_str(event[f])
    ]

    if errors:
        return errors

    if event["event_type"] not in EVENT_TYPES:
        errors.append(f"event_type desconocido: '{event['event_type']}'")
    if not isinstance(event["data"], dict):
        errors.append("el campo 'data' debe ser un objeto JSON")

    # bool es subclase de int en Python, así que hay que comprobar que sea int pero no bool.

    if not isinstance(event["schema_version"], int) or isinstance(event["schema_version"], bool):
        errors.append("el campo 'schema_version' debe ser un entero")
    try:
        datetime.fromisoformat(event["timestamp"])
    except (TypeError, ValueError):
        errors.append("el campo 'timestamp' debe ser un string ISO 8601")
    return errors


def normalize(event: dict) -> dict:
    """Versión trusted: el evento validado + cuándo entró en el Data Lake."""
    return {**event, "ingested_at": datetime.now(timezone.utc).isoformat()}


def date_partition(timestamp: str) -> str:
    ts = datetime.fromisoformat(timestamp)
    return f"year={ts.year:04d}/month={ts.month:02d}/day={ts.day:02d}"


def raw_key(event, message_id: str) -> str:
    """raw/year=2026/month=12/day=10/source=rides/<event_id>.json"""
    unparseable = f"raw/unparseable/{message_id}.json"
    try:
        partition = date_partition(event["timestamp"])
        source = event["source"]
        name = event["event_id"]
    except (KeyError, TypeError, ValueError):
        return unparseable
    if not (is_non_empty_str(source) and is_non_empty_str(name)):
        # Si source o event_id no son strings no vacíos, no se puede construir la ruta.
        return unparseable
    return f"raw/{partition}/source={source}/{name}.json"


def trusted_key(event: dict) -> str:
    """trusted/event_type=RideFinished/year=2026/month=12/day=10/<event_id>.json"""
    partition = date_partition(event["timestamp"])
    return f"trusted/event_type={event['event_type']}/{partition}/{event['event_id']}.json"


def put_json(s3, key: str, body) -> None:
    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(body).encode("utf-8"),
        ContentType="application/json",
    )


def process_record(record: dict, s3) -> str:
    """Procesa un mensaje SQS. Devuelve 'trusted' o 'rejected'."""
    body = record["body"]
    message_id = record["messageId"]

    try:
        event = json.loads(body)
    except json.JSONDecodeError:
        s3.put_object(Bucket=BUCKET, Key=f"raw/unparseable/{message_id}.json", Body=body.encode("utf-8"))
        put_json(s3, f"rejected/{message_id}.json", {"errors": ["el cuerpo no es JSON"], "body": body})
        log("WARNING", "evento rechazado", message_id=message_id, errors=["el cuerpo no es JSON"])
        return "rejected"

    # 1. RAW: siempre, tal cual llegó
    s3.put_object(Bucket=BUCKET, Key=raw_key(event, message_id), Body=body.encode("utf-8"))

    # 2. Validar
    errors = validate(event) if isinstance(event, dict) else ["el evento no es un objeto JSON"]
    if errors:
        put_json(s3, f"rejected/{message_id}.json", {"errors": errors, "event": event})
        log("WARNING", "evento rechazado", message_id=message_id, errors=errors)
        return "rejected"

    # 3. TRUSTED: validado y con hora de ingesta
    put_json(s3, trusted_key(event), normalize(event))
    log(
        "INFO",
        "evento ingerido",
        event_id=event["event_id"],
        event_type=event["event_type"],
        correlation_id=event["correlation_id"],
    )
    return "trusted"


def handler(event, context, s3=None):
    """Punto de entrada. LocalStack/AWS la llama con un lote de mensajes SQS.

    Devuelve {"batchItemFailures": [...]} con los mensajes que han fallado,
    para que SQS reintente SOLO esos (ReportBatchItemFailures).
    """
    s3 = s3 or get_s3_client()
    counts = {"trusted": 0, "rejected": 0}
    failures = []

    for record in event.get("Records", []):
        try:
            counts[process_record(record, s3)] += 1
        except Exception as exc:  # noqa: BLE001
            log("ERROR", "fallo procesando mensaje", message_id=record.get("messageId"), error=str(exc))
            failures.append({"itemIdentifier": record["messageId"]})

    log("INFO", "lote procesado", **counts, failed=len(failures))
    return {"batchItemFailures": failures}
