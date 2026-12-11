# Tolerancia a fallos

## Mecanismos implementados

El enunciado (7.1) pide al menos cuatro mecanismos. Están implementados los ocho:

| Mecanismo | Dónde está en el código |
|---|---|
| **Reintentos controlados** | `shared/urbanmove_common/events.py` (3 intentos al publicar con espera creciente) · `lambdas/lambda_shared/http.py` (reintentos con backoff ante 5xx o caída; un 4xx no se reintenta) · SQS vuelve a entregar los mensajes que fallan |
| **Colas para desacoplar** | SNS `urbanmove-events` con una cola SQS por consumidor (`infra/localstack/init-aws.sh`). Si un consumidor cae, sus mensajes esperan en su cola y los demás siguen |
| **Dead-letter queue** | `urbanmove-dlq`: tras 3 recepciones fallidas el mensaje se aparta. `scripts/reprocesar_dlq.py` lo revisa y reprocesa. El dashboard muestra cuántos hay |
| **Idempotencia** | history y availability guardan el `event_id` procesado · la ingesta escribe `<event_id>.json` · reservations: cancelar o expirar dos veces no publica dos eventos · maintenance y relocation responden 409 si la orden ya está abierta, y las Lambdas lo dan por bueno |
| **Timeouts y errores explícitos** | Timeout de 2 s en las llamadas reservations→availability, rides→availability y rides→reservations (503 claro si no responden) · 3 s en las Lambdas · timeouts de boto3 en analytics |
| **Degradación funcional** | Si la Lambda de expiración falla, reservations expira la reserva al intentar confirmarla · si S3 no responde, analytics sirve la última copia en caché (`stale: true`) · si un servicio cae, el dashboard sigue mostrando el resto |
| **Health checks y reinicio automático** | `GET /health` en todos los servicios (comprueba su base de datos), `HEALTHCHECK` en cada Dockerfile, `restart: unless-stopped` en docker-compose |
| **Persistencia antes del procesamiento secundario** | Todos los servicios guardan en su base de datos **antes** de publicar el evento · outbox local si el bus no está disponible · la ingesta guarda en `raw/` antes de validar |

## Escenario 1: caída del servicio de historial

**Script:** `python scripts/fallos/fallo_history.py`

| Paso | Qué pasa | Por qué no se propaga el fallo |
|---|---|---|
| 1 | `docker compose stop history` | — |
| 2 | Un usuario reserva y cancela | reservations no llama a history: solo publica el evento en SNS |
| 3 | Los eventos se acumulan en la cola `urbanmove-history` (el script muestra cuántos mensajes hay) | La cola guarda los mensajes, con DLQ como red de seguridad |
| 4 | `docker compose start history` | Su consumidor lee los mensajes pendientes |
| 5 | El historial del usuario muestra la reserva y la cancelación | Idempotencia por `event_id`: si alguno se entrega dos veces, no se duplica |
| 6 | El script busca el `correlation_id` de la petición en los logs de reservations y de history | Logs JSON con `correlation_id` en todos los servicios |

**Resultado esperado:** las operaciones del usuario no se ven afectadas, ningún evento se pierde y el historial se completa al volver el servicio.

## Escenario 2: error al procesar una orden de mantenimiento (DLQ y reproceso)

**Script:** `python scripts/fallos/fallo_mantenimiento_dlq.py` (tarda unos 2 minutos)

| Paso | Qué pasa |
|---|---|
| 1 | `docker compose stop maintenance` |
| 2 | Un vehículo informa batería al 8 %: availability lo pasa a LOW_BATTERY y publica `VehicleBatteryLow` |
| 3 | La Lambda `maintenance_detector` intenta crear la orden 3 veces (timeout y backoff) y devuelve el mensaje como fallido (`batchItemFailures`) |
| 4 | SQS lo reentrega al cumplirse el `VisibilityTimeout` (30 s). Tras 3 recepciones, lo mueve a `urbanmove-dlq`. El dashboard muestra "Eventos fallidos en la DLQ: 1" |
| 5 | Se arranca maintenance y se ejecuta `scripts/reprocesar_dlq.py --to urbanmove-maintenance-detector` |
| 6 | La Lambda procesa el mensaje y la orden aparece en `GET /orders`. Si se reprocesara dos veces, maintenance respondería 409 y la Lambda no la duplicaría |

**Resultado esperado:** el evento crítico no se pierde aunque el servicio que lo necesita esté caído varios minutos, y se puede reprocesar sin efectos duplicados.

## Otros fallos que el diseño contempla

| Fallo | Comportamiento |
|---|---|
| Falla la Lambda de data marts | Los data marts anteriores siguen en `curated/` y analytics los sirve. La siguiente ejecución los recalcula desde `trusted/` (el cálculo es determinista) |
| S3 no responde a analytics | Se sirve la caché marcada como `stale`; el dashboard no se cae |
| availability no responde al reservar o iniciar un viaje | 503 inmediato (timeout de 2 s); no se reserva a ciegas |
| Evento mal formado | La ingesta lo deja en `raw/` y `quarantine/` con el motivo, y no bloquea la cola |
| Un contenedor se cae | Docker lo reinicia (`restart: unless-stopped`); los mensajes esperan en su cola mientras tanto |
