"""Lambda datamart_builder.
Disparador: regla programada en EventBridge (cada pocos minutos).
Por cada ejecución:
    1. Lee todos los eventos de s3://urbanmove-datalake/trusted/
    2. CALCULA los data marts con marts.build_all() (lógica pura, no se sabe nada de S3)
    3. ESCRIBE cada tabla en curated/domain=<nombre>/latest.json
Recalcula todo desde cero cada vez: si una ejecución falla, la siguiente deja los data marts bien (es idempotente).
"""

import json
import os

import boto3
import marts

BUCKET = os.getenv("BUCKET", "urbanmove-datalake")
TRUSTED_PREFIX = "trusted/"
CURATED_PREFIX = "curated/"


def log(level: str, msg: str, **fields) -> None:
    """Log estructurado en JSON."""
    print(json.dumps({"level": level, "service": "datamart_builder", "msg": msg, **fields}))


def get_s3_client():
    # En localStack, AWS_ENDPOINT_URL apunta a LocalStack; en AWS real no existe.
    return boto3.client("s3", endpoint_url=os.getenv("AWS_ENDPOINT_URL"))


def list_keys(s3, prefix: str) -> list[str]:
    """Devuelve todos los nombres de ficheros que empiezan por prefix.
    S3 devuelve como máximo 1000 ficheros por llamada: si hay más,
    responde IsTruncated=True y un token para pedir la página siguiente.
    """
    keys = []
    token = None
    while True:
        kwargs = {"Bucket": BUCKET, "Prefix": prefix}
        if token:
            kwargs["ContinuationToken"] = token
        response = s3.list_objects_v2(**kwargs)
        keys += [obj["Key"] for obj in response.get("Contents", [])]
        if not response.get("IsTruncated"):
            return keys
        token = response.get("NextContinuationToken")


def read_events(s3) -> list[dict]:
    """Adaptador de entrada:Lee todos los eventos de trusted/ y devuelve una lista de diccionarios."""
    events = []
    for key in list_keys(s3, TRUSTED_PREFIX):
        if not key.endswith(".json"):
            continue
        body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
        events.append(json.loads(body))
    return events


def write_table(s3, tables: dict[str, list[dict]]) -> None:
    """Adaptador de salida: escribe cada data mart en curated/domain=<nombre>/."""
    for name, rows in tables.items():
        s3.put_object(
            Bucket=BUCKET,
            Key=f"{CURATED_PREFIX}domain={name}/latest.json",
            Body=json.dumps(rows).encode("utf-8"),
            ContentType="application/json",
        )


def handler(event, context, s3=None):
    """Punto de entrada. El 'jefe' de cocina': no calcula nada, solo coordina."""
    s3 = s3 or get_s3_client()

    events = read_events(s3)
    tables = marts.build_all(events)
    write_table(s3, tables)

    summary = {name: len(rows) for name, rows in tables.items()}
    log("INFO", "data marts generados", events=len(events), summary=summary)
    return summary
