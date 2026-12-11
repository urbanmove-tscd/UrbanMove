"""Adaptadores de salida: lectura de los data marts.

- S3MartRepository:    lee s3://<bucket>/curated/domain=<mart>/latest.json (LocalStack en local).
- LocalMartRepository: lee <carpeta>/curated/domain=<mart>/latest.json. Sirve para
  tests y para probar analytics sin LocalStack (variable MARTS_DIR).
"""

import json
import os
from pathlib import Path

from ..ports.ports import MartRepository


def mart_key(name: str) -> str:
    return f"curated/domain={name}/latest.json"


class S3MartRepository(MartRepository):
    def __init__(self, bucket: str | None = None, client=None):
        self.bucket = bucket or os.getenv("DATALAKE_BUCKET", "urbanmove-datalake")
        if client is None:
            import boto3
            from botocore.config import Config

            # Timeout corto: si S3 tarda, analytics sirve la caché en vez de colgarse
            client = boto3.client(
                "s3",
                endpoint_url=os.getenv("AWS_ENDPOINT_URL") or None,
                config=Config(
                    connect_timeout=2,
                    read_timeout=3,
                    retries={"max_attempts": 2},
                    s3={"addressing_style": "path"},
                ),
            )
        self.client = client

    def ping(self) -> None:
        self.client.head_bucket(Bucket=self.bucket)

    def load(self, name: str) -> dict | None:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=mart_key(name))
        except self.client.exceptions.NoSuchKey:
            return None
        return json.loads(response["Body"].read())


class LocalMartRepository(MartRepository):
    def __init__(self, root: str):
        self.root = Path(root)

    def ping(self) -> None:
        return None

    def load(self, name: str) -> dict | None:
        path = self.root / mart_key(name)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
