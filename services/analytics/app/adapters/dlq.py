"""Adaptador de salida: cuántos eventos fallidos hay en la dead-letter queue.

Es el indicador de "eventos fallidos" del dashboard: los mensajes llegan a
`urbanmove-dlq` cuando un consumidor (servicio o Lambda) falla 3 veces.
"""

import os

from ..ports.ports import FailedEventsMonitor


class SqsDeadLetterMonitor(FailedEventsMonitor):
    def __init__(self, queue_name: str = "urbanmove-dlq", client=None):
        self.queue_name = queue_name
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "sqs",
                endpoint_url=os.getenv("AWS_ENDPOINT_URL") or None,
                config=Config(connect_timeout=2, read_timeout=3, retries={"max_attempts": 1}),
            )
        self.client = client

    def dead_letter_count(self) -> int | None:
        try:
            url = self.client.get_queue_url(QueueName=self.queue_name)["QueueUrl"]
            attrs = self.client.get_queue_attributes(
                QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages"]
            )["Attributes"]
            return int(attrs["ApproximateNumberOfMessages"])
        except Exception:  # noqa: BLE001 - el indicador se muestra como "desconocido"
            return None


class NoDeadLetterMonitor(FailedEventsMonitor):
    """Cuando no hay bus configurado (tests o ejecución sin LocalStack)."""

    def dead_letter_count(self) -> int | None:
        return None
