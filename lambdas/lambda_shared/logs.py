"""Logs estructurados (una línea JSON por mensaje) para las Lambdas.

Mismo formato que los microservicios: así un `correlation_id` se puede
buscar a la vez en los logs de los servicios y en los de las Lambdas.
"""

import json
import logging
import sys
from datetime import datetime, timezone


def log(function: str, level: str, message: str, **fields) -> None:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "service": f"lambda.{function}",
        "message": message,
        **fields,
    }
    stream = sys.stderr if level in ("ERROR", "WARNING") else sys.stdout
    print(json.dumps(record, ensure_ascii=False, default=str), file=stream, flush=True)


logging.getLogger("botocore").setLevel(logging.WARNING)
