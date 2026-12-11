"""Acceso al Data Lake (bucket S3 `urbanmove-datalake`).

Capas:
- raw/      eventos tal como llegan, particionados por fecha y productor
            raw/year=2026/month=12/day=11/source=rides/<event_id>.json
- trusted/  eventos validados y normalizados, particionados por tipo y día
            trusted/event_type=RideFinished/date=2026-12-11/<event_id>.json
- curated/  data marts listos para consumir
            curated/domain=demanda/latest.json

S3Store habla con S3 (LocalStack en local). MemoryStore guarda en un
diccionario y se usa en los tests, así no hace falta S3 para probar la lógica.
"""

import json
import os


class MemoryStore:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put_json(self, key: str, obj) -> None:
        self.objects[key] = json.dumps(obj, ensure_ascii=False).encode()

    def put_text(self, key: str, text: str) -> None:
        self.objects[key] = text.encode()

    def get_json(self, key: str):
        if key not in self.objects:
            raise KeyError(key)
        return json.loads(self.objects[key])

    def list_keys(self, prefix: str) -> list[str]:
        return sorted(k for k in self.objects if k.startswith(prefix))


class S3Store:
    def __init__(self, bucket: str | None = None, client=None):
        self.bucket = bucket or os.getenv("DATALAKE_BUCKET", "urbanmove-datalake")
        if client is None:
            import boto3  # incluido en el runtime de Lambda; import tardío para los tests
            from botocore.config import Config

            # path-style: con LocalStack la URL es http://localstack:4566/<bucket>/<clave>
            client = boto3.client(
                "s3",
                endpoint_url=os.getenv("AWS_ENDPOINT_URL") or None,
                config=Config(s3={"addressing_style": "path"}),
            )
        self.client = client

    def put_json(self, key: str, obj) -> None:
        self.put_text(key, json.dumps(obj, ensure_ascii=False))

    def put_text(self, key: str, text: str) -> None:
        self.client.put_object(
            Bucket=self.bucket, Key=key, Body=text.encode(), ContentType="application/json"
        )

    def get_json(self, key: str):
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except self.client.exceptions.NoSuchKey as exc:
            raise KeyError(key) from exc
        return json.loads(response["Body"].read())

    def list_keys(self, prefix: str) -> list[str]:
        keys = []
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys.extend(obj["Key"] for obj in page.get("Contents", []))
        return sorted(keys)
