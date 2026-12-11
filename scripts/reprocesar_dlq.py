"""Revisa y reprocesa los mensajes de la dead-letter queue `urbanmove-dlq`.

Uso:
    python scripts/reprocesar_dlq.py --list
    python scripts/reprocesar_dlq.py --to urbanmove-maintenance-detector

La DLQ es común a todas las colas. Al reprocesar se reenvía cada mensaje a la
cola indicada y se borra de la DLQ. Es seguro reenviar un mensaje a un
consumidor que ya lo procesó: todos los consumidores son idempotentes
(history y availability guardan el event_id, la ingesta escribe el fichero
<event_id>.json y maintenance responde 409 si la orden ya existe).
"""

import argparse
import json

from urbanmove_ops_tools import awslocal, queue_url

DLQ = "urbanmove-dlq"


def receive(url: str) -> list[dict]:
    response = awslocal(
        "sqs",
        "receive-message",
        "--queue-url",
        url,
        "--max-number-of-messages",
        "10",
        "--visibility-timeout",
        "30",
    )
    return (response or {}).get("Messages", [])


def describe(message: dict) -> str:
    try:
        event = json.loads(message["Body"])
        return f"{event.get('event_type')} event_id={event.get('event_id')} correlation_id={event.get('correlation_id')}"
    except ValueError:
        return f"(no es JSON) {message['Body'][:80]}"


def list_messages() -> None:
    messages = receive(queue_url(DLQ))
    print(f"{len(messages)} mensajes en {DLQ} (vuelven a la cola en 30 s):")
    for message in messages:
        print(f"  - {describe(message)}")


def redrive(target_queue: str) -> int:
    dlq, target = queue_url(DLQ), queue_url(target_queue)
    moved = 0
    while True:
        messages = receive(dlq)
        if not messages:
            break
        for message in messages:
            awslocal("sqs", "send-message", "--queue-url", target, "--message-body", message["Body"])
            awslocal(
                "sqs", "delete-message", "--queue-url", dlq, "--receipt-handle", message["ReceiptHandle"]
            )
            print(f"   reenviado a {target_queue}: {describe(message)}")
            moved += 1
    print(f"   {moved} mensajes reprocesados")
    return moved


def main():
    parser = argparse.ArgumentParser(description="Revisar o reprocesar la dead-letter queue")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true", help="ver los mensajes sin moverlos")
    group.add_argument("--to", help="cola a la que reenviar los mensajes")
    args = parser.parse_args()
    if args.list:
        list_messages()
    else:
        redrive(args.to)


if __name__ == "__main__":
    main()
