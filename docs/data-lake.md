# Data Lake y data marts

La capa analítica está **separada de los microservicios operacionales**. Ningún microservicio usa el Data Lake como base de datos transaccional. El Data Lake recoge copias de los eventos para análisis, auditoría y construcción de data marts. Las reservas y los viajes nunca esperan a la analítica.

## Capas (bucket S3 `urbanmove-datalake`)

| Capa | Ruta | Contenido | Quién escribe |
|---|---|---|---|
| raw | `raw/year=2026/month=12/day=11/source=rides/<event_id>.json` | El mensaje tal como llegó del bus, incluso si es inválido | Lambda `datalake_ingest` |
| trusted | `trusted/event_type=RideFinished/date=2026-12-11/<event_id>.json` | Eventos validados y normalizados (UTC, esquema conocido, `ingested_at`) | Lambda `datalake_ingest` |
| quarantine | `quarantine/<event_id>.json` | Eventos rechazados con el motivo, para revisarlos | Lambda `datalake_ingest` |
| curated | `curated/domain=<mart>/latest.json` y `.../date=AAAA-MM-DD/snapshot.json` | Data marts listos para consumir | Lambda `datamart_builder` |

**Particionado.** En raw, por fecha y microservicio productor; en trusted, por tipo de evento y día; en curated, por dominio. Así una consulta sobre un tipo de evento o un día concreto solo lee su carpeta, y el lago crece por volumen y tiempo sin reorganizar nada.

**Ver el contenido:**

```bash
docker compose -f infra/docker-compose.yml exec localstack awslocal s3 ls s3://urbanmove-datalake/trusted/ --recursive
docker compose -f infra/docker-compose.yml exec localstack awslocal s3 cp s3://urbanmove-datalake/curated/domain=demanda/latest.json -
```

## Recorrido de un evento

```mermaid
sequenceDiagram
    participant R as reservations
    participant SNS as SNS urbanmove-events
    participant Q as SQS datalake-ingest
    participant I as Lambda datalake_ingest
    participant S3 as S3 urbanmove-datalake
    participant B as Lambda datamart_builder
    participant A as analytics
    R->>SNS: VehicleReserved (event_id, correlation_id)
    SNS->>Q: copia del evento
    Q->>I: lote de mensajes
    I->>S3: raw/.../source=reservations/<event_id>.json
    I->>S3: trusted/event_type=VehicleReserved/date=.../<event_id>.json
    Note over B: cada minuto (EventBridge)
    B->>S3: lee trusted/
    B->>S3: escribe curated/domain=reservas, demanda...
    A->>S3: lee curated/ (con caché de 15 s)
```

## Data marts

Se construyen **9 data marts** (el enunciado pide 4) a partir de los eventos de `trusted/`. El código está en `lambdas/datamart_builder/marts.py`: funciones puras, probadas en `tests/test_marts.py`.

| Data mart | Dominio / servicio | Preguntas que responde | Columnas | Lo usa |
|---|---|---|---|---|
| `usuarios` | profiles, reservations, rides | ¿Qué usuarios tienen más viajes o cancelaciones? | user_id, reservations, rides, cancellations, last_activity | dashboard |
| `usuarios_activos` | identity / rides | ¿Cuántos usuarios activos hay por día? | date, active_users | dashboard |
| `reservas` | reservations | ¿Cuántas reservas caducan? ¿En qué zonas se reservan recursos que luego no se usan? | zone_id, created, cancelled, expired, unused_pct | dashboard |
| `viajes` | rides | ¿Orígenes y destinos más frecuentes? ¿Duración media? | origin_zone, destination_zone, hour, rides, avg_duration_min | dashboard |
| `flota` | availability | ¿Cuántos recursos hay disponibles, en uso, en carga o en reparación por zona? | zone_id, vehicle_type, status, vehicles | dashboard |
| `mantenimiento` | maintenance | ¿Qué recursos requieren recarga o reparación? ¿Cuánto tiempo pasan fuera de servicio? | vehicle_id, withdrawals, charge, repair, review, battery_low_alerts, minutes_out_of_service, out_of_service | dashboard, app de mantenimiento |
| `operaciones` | relocation | ¿Qué órdenes de recolocación se crean? ¿Cuántas se completan y con qué retraso? | order_id, from_zone, to_zone, vehicle_type, quantity, status, created_at, completed_at, delay_min | dashboard |
| `demanda` | availability + reservations + rides | ¿Qué zonas tienen déficit o exceso según tipo de vehículo? | zone_id, vehicle_type, available, demand_last_hour, status (DEFICIT/EXCESS/OK) | **Lambda relocation_planner**, dashboard |
| `demanda_por_hora` | reservations + rides | ¿Cómo se reparte la demanda por franja horaria y tipo? | zone_id, vehicle_type, hour, demand | dashboard |

**Cómo se mide la demanda.** Se cuenta un intento de uso por cada reserva creada y por cada viaje iniciado **sin** reserva. Un viaje que sale de una reserva no se cuenta otra vez.

## Decisión operacional: la recolocación

El data mart **`demanda`** es el que decide la recolocación (regla del enunciado, 8.3):

- **DEFICIT:** menos de 3 disponibles y más de 10 intentos de uso en la última hora.
- **EXCESS:** 6 o más disponibles y menos demanda que vehículos disponibles.

La Lambda `relocation_planner` lee este data mart cada minuto y, para cada zona en déficit, crea una orden desde la zona del mismo tipo de vehículo con más sobrantes. Ver [lambdas.md](lambdas.md).

## Ejemplos de consultas (analytics, puerto 8010)

| Consulta | Qué devuelve |
|---|---|
| `GET /marts` | Data marts disponibles, número de filas y cuándo se generaron |
| `GET /marts/demanda` | Filas del data mart de demanda |
| `GET /kpis/demand?status=DEFICIT` | Zonas con déficit ahora mismo |
| `GET /kpis/demand?zone=Z01&vehicle_type=SCOOTER` | Disponibilidad, demanda y franjas horarias de una zona |
| `GET /kpis/fleet` | Vehículos por estado, por tipo y por zona |
| `GET /kpis/reservations` | Reservas creadas, canceladas, caducadas y % sin usar |
| `GET /kpis/rides` | Viajes por hora, duración media y rutas más frecuentes |
| `GET /kpis/maintenance` | Vehículos fuera de servicio y tiempo medio de reparación/recarga |
| `GET /kpis/operations` | Recolocaciones creadas, completadas y retraso medio |
| `GET /kpis/system` | Antigüedad de los data marts y mensajes en la DLQ |
| `GET /kpis/overview` | Todo lo anterior en una llamada (lo usa el dashboard) |

Ejemplo de respuesta de `GET /kpis/demand?status=DEFICIT`:

```json
{
  "zones": [{"zone_id": "Z01", "vehicle_type": "SCOOTER", "available": 2, "demand_last_hour": 12, "status": "DEFICIT"}],
  "deficit": [{"zone_id": "Z01", "vehicle_type": "SCOOTER", "available": 2, "demand_last_hour": 12, "status": "DEFICIT"}],
  "excess": [],
  "by_hour": [{"zone_id": "Z01", "vehicle_type": "SCOOTER", "hour": 17, "demand": 12}]
}
```
