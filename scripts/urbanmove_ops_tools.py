"""Utilidades comunes de los scripts de demo y de fallos.

- Ejecutar `awslocal` dentro del contenedor de LocalStack (no hace falta
  instalar la CLI de AWS en el ordenador).
- Parar y arrancar contenedores con docker compose.
- Consultar cuántos mensajes hay en una cola SQS.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ["docker", "compose", "-f", str(ROOT / "infra" / "docker-compose.yml")]

sys.path.insert(0, str(ROOT / "apps"))
from urbanmove_client import ApiError, request  # noqa: E402, F401


def compose(*args: str, check: bool = True) -> str:
    result = subprocess.run([*COMPOSE, *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)} falló:\n{result.stderr}")
    return result.stdout


def awslocal(*args: str):
    out = compose("exec", "-T", "localstack", "awslocal", *args, "--output", "json")
    return json.loads(out) if out.strip() else None


def queue_url(name: str) -> str:
    return awslocal("sqs", "get-queue-url", "--queue-name", name)["QueueUrl"]


def queue_depth(name: str) -> dict:
    attrs = awslocal(
        "sqs",
        "get-queue-attributes",
        "--queue-url",
        queue_url(name),
        "--attribute-names",
        "ApproximateNumberOfMessages",
        "ApproximateNumberOfMessagesNotVisible",
    )["Attributes"]
    return {
        "visibles": int(attrs["ApproximateNumberOfMessages"]),
        "en_proceso": int(attrs["ApproximateNumberOfMessagesNotVisible"]),
    }


def wait_until(check, timeout: float, every: float = 3, message: str = "esperando") -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if check():
            return True
        print(f"   ... {message}", flush=True)
        time.sleep(every)
    return False


def step(text: str) -> None:
    print(f"\n=== {text}", flush=True)


def logs(service: str, contains: str, tail: int = 200) -> list[str]:
    out = compose("logs", "--no-color", "--tail", str(tail), service, check=False)
    return [line for line in out.splitlines() if contains in line]
