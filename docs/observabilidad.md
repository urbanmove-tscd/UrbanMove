# Observabilidad

## Logs estructurados con identificador de correlación

Todos los microservicios escriben una línea JSON por mensaje (`shared/urbanmove_common/logging_utils.py`), igual que las Lambdas (`lambdas/lambda_shared/logs.py`):

```json
{"timestamp": "2026-12-11T17:02:11+00:00", "level": "INFO", "service": "reservations", "message": "event published", "correlation_id": "cli-6f1c...", "event_id": "...", "event_type": "VehicleReserved"}
```

**Cómo viaja el `correlation_id`:**

1. La app de usuarios, la de mantenimiento o el dashboard lo genera y lo envía en la cabecera `X-Correlation-ID`.
2. Cada servicio lo lee con un middleware, lo pone en sus logs y lo reenvía en las llamadas a otros servicios.
3. Va dentro de cada evento publicado (`correlation_id` en la envoltura).
4. Los consumidores, las Lambdas, history y el Data Lake lo conservan.

**Diagnosticar un flujo completo:**

```bash
docker compose -f infra/docker-compose.yml logs --no-color | grep <correlation_id>
```

Las apps muestran el `correlation_id` cuando algo falla. En history, cada entrada del historial lo guarda (`GET /history/users/{id}`).

## Métricas

| Métrica | Dónde se ve |
|---|---|
| Recursos por estado y zona | dashboard, `GET analytics/kpis/fleet` |
| Reservas (creadas, canceladas, caducadas, % sin usar) | dashboard, `GET analytics/kpis/reservations` |
| Viajes (por hora, duración media, rutas) | dashboard, `GET analytics/kpis/rides` |
| Órdenes de mantenimiento y recolocación por estado | dashboard (en vivo desde los servicios) |
| Salud y latencia de cada servicio | dashboard (`/health` de los 10) |
| Eventos fallidos | dashboard, `GET analytics/kpis/system` (mensajes en la DLQ) |
| Frescura de los data marts | dashboard, `GET analytics/kpis/system` |

## Evidencia de eventos enviados y consumidos

- **Enviados:** cada servicio escribe `event published` con `event_id` y `event_type`.
- **Consumidos:** history guarda cada evento (`GET /history/vehicles/{id}`) y la ingesta lo deja en `raw/` y `trusted/` del Data Lake.
- **Profundidad de las colas:** `docker compose exec localstack awslocal sqs get-queue-attributes --queue-url http://localhost:4566/000000000000/urbanmove-history --attribute-names All`

## Capturas para el PDF

Con `python scripts/demo_flujos.py` en marcha, conviene capturar:

1. El dashboard antes y después de la demo (flujo 11.4).
2. `GET /kpis/demand?status=DEFICIT` y la orden de recolocación creada.
3. Un `grep` del `correlation_id` en los logs de varios servicios.
4. `awslocal s3 ls s3://urbanmove-datalake --recursive` mostrando raw, trusted y curated.
5. La salida de los dos scripts de `scripts/fallos/`.
6. GitHub Actions: los jobs Lint, Tests, Lambdas y Docker build en verde, más los artefactos publicados.
