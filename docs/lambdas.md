# Funciones Lambda

Cinco Lambdas en Python 3.12, desplegadas en LocalStack: las tres obligatorias del enunciado (4.3) y dos ampliaciones. Todas están conectadas a eventos reales del sistema, mediante una cola SQS o una regla programada de EventBridge.

```mermaid
flowchart LR
    SVC[Microservicios] -- publican --> SNS((SNS urbanmove-events))
    SNS --> Q1[[SQS datalake-ingest]] --> L1[datalake_ingest]
    SNS --> Q2[[SQS maintenance-detector]] --> L2[maintenance_detector]
    L1 --> RAW[(S3 raw/)] & TR[(S3 trusted/)]
    L2 -- POST /orders --> MNT[maintenance]
    EB{{EventBridge cada minuto}} --> L3[reservation_expiration] -- POST /reservations/expire-overdue --> RES[reservations]
    EB --> L4[datamart_builder]
    TR --> L4 --> CUR[(S3 curated/)]
    EB --> L5[relocation_planner]
    CUR --> L5 -- POST /orders --> REL[relocation]
    L5 -- DemandHotspotDetected --> SNS
    Q1 & Q2 -. 3 fallos .-> DLQ[[SQS urbanmove-dlq]]
```

| Lambda | Obligatoria | Disparador | Entrada | Salida |
|---|---|---|---|---|
| `datalake_ingest` | sí (ingesta analítica) | SQS `urbanmove-datalake-ingest` | todos los eventos | `raw/`, `trusted/`, `quarantine/` |
| `reservation_expiration` | sí (expiración) | EventBridge `rate(1 minute)` | — | `POST reservations/reservations/expire-overdue` |
| `maintenance_detector` | sí (detección de mantenimiento) | SQS `urbanmove-maintenance-detector` | `VehicleBatteryLow`, `RideFinished` | `POST maintenance/orders` |
| `datamart_builder` | ampliación | EventBridge `rate(1 minute)` | `trusted/` | `curated/domain=<mart>/` |
| `relocation_planner` | ampliación | EventBridge `rate(1 minute)` | `curated/domain=demanda/` | evento `DemandHotspotDetected` + `POST relocation/orders` |

## Detalle

### datalake_ingest

1. Guarda el mensaje tal cual en `raw/year=AAAA/month=MM/day=DD/source=<servicio>/<event_id>.json`.
2. Lo valida (`validation.py`): la envoltura completa (`event_id`, `event_type`, `schema_version`, `source`, `timestamp`, `correlation_id`, `data`), un tipo de evento conocido y los campos mínimos de `data` de [eventos.md](eventos.md).
3. Si es válido, lo normaliza (timestamp en UTC, `schema_version` entero, `ingested_at`) y lo guarda en `trusted/event_type=<tipo>/date=AAAA-MM-DD/<event_id>.json`.
4. Si no es válido, lo guarda en `quarantine/<id>.json` con la lista de errores y **no lo reintenta**: un evento mal formado seguirá mal formado.

Si falla S3, ese mensaje se devuelve en `batchItemFailures`; SQS lo reintenta y, tras 3 fallos, lo manda a la DLQ. Como el nombre del fichero es el `event_id`, reprocesar un evento sobrescribe el mismo fichero (idempotente).

### reservation_expiration

Cada minuto llama a `POST /reservations/expire-overdue`. La lógica está en reservations porque es el dueño de sus datos; la Lambda solo decide **cuándo** se revisa. reservations pasa a EXPIRED las reservas vencidas y publica `ReservationExpired`; availability lo escucha y libera el vehículo. Es idempotente: una segunda ejecución no encuentra nada que expirar. Si reservations está caído, la invocación falla y la del minuto siguiente lo reintenta. Además, reservations expira por sí mismo una reserva vencida si alguien intenta confirmarla o usarla (degradación funcional).

### maintenance_detector

- `VehicleBatteryLow` → orden `CHARGE`.
- `RideFinished` con `battery_level` < `LOW_BATTERY_THRESHOLD` (20) → orden `CHARGE`.
- El resto de eventos se ignoran.

Si maintenance responde **409** (el vehículo ya tiene una orden abierta), se da por bueno: un evento duplicado no crea dos órdenes. Si no responde, el mensaje vuelve a la cola y, tras 3 intentos, va a la DLQ. El escenario de fallo 2 ([fallos.md](fallos.md)) demuestra exactamente esto.

*Limitación:* el criterio de "demasiados usos desde la última revisión" no está implementado, porque ningún servicio lleva ese contador. Se podría añadir a availability o calcularlo con el data mart `mantenimiento`.

### datamart_builder

Lee todos los eventos de `trusted/`, calcula los data marts con las funciones puras de `marts.py` y los escribe en `curated/domain=<mart>/latest.json`, que es lo que lee analytics. Además deja una foto del día en `curated/domain=<mart>/date=AAAA-MM-DD/snapshot.json`, que sirve para comparar antes y después. El detalle de cada data mart está en [data-lake.md](data-lake.md).

### relocation_planner

Aplica la regla del enunciado sobre el data mart `demanda` (código en `planner.py`). Si una zona tiene **menos de 3 vehículos disponibles y más de 10 intentos de uso en la última hora**:

1. Publica `DemandHotspotDetected` en el bus (lo recogen history y el Data Lake).
2. Busca la zona con más vehículos sobrantes del mismo tipo. Sobrantes = disponibles − max(3, demanda propia), así la zona de origen nunca se queda por debajo de lo que ella misma necesita.
3. Crea la orden en relocation. Si ya hay una abierta para ese trayecto, relocation responde 409 y no se duplica.

## Despliegue

`infra/localstack/deploy-lambdas.sh` se ejecuta al arrancar LocalStack, después de `init-aws.sh`. Hace lo siguiente:

1. Empaqueta cada Lambda con `lambdas/package.py`: su código más `lambda_shared/`. No hay dependencias externas; boto3 ya viene en el runtime.
2. Crea la función, o actualiza el código si ya existe.
3. La conecta a su cola con `ReportBatchItemFailures`, o crea su regla de EventBridge.

Las Lambdas se ejecutan en contenedores dentro de la red `urbanmove` (`LAMBDA_DOCKER_NETWORK`), por eso llegan a los servicios por su nombre (`http://reservations:8000`).

Redesplegar tras cambiar el código:

```bash
docker compose -f infra/docker-compose.yml exec localstack bash /etc/localstack/init/ready.d/02-deploy-lambdas.sh
```

Invocar una Lambda a mano y ver sus logs:

```bash
docker compose -f infra/docker-compose.yml exec localstack awslocal lambda invoke --function-name urbanmove-datamart-builder /tmp/out.json
docker compose -f infra/docker-compose.yml exec localstack cat /tmp/out.json
docker compose -f infra/docker-compose.yml logs localstack | grep lambda.
```

El CI (job **Lambdas**) ejecuta los tests de cada Lambda y publica los .zip como artefactos del pipeline.
