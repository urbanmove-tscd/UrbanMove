# Lambdas

Una carpeta por función. Se despliegan en LocalStack con `infra/localstack/deploy-lambdas.sh`, que se ejecuta automáticamente al arrancar `docker compose`. Detalle completo: [docs/lambdas.md](../docs/lambdas.md).

| Lambda | Disparador | Qué hace |
|---|---|---|
| `datalake_ingest` (obligatoria) | Cola `urbanmove-datalake-ingest` | Guarda cada evento en `raw/` y, si es válido, en `trusted/`. Los inválidos van a `quarantine/`. |
| `reservation_expiration` (obligatoria) | EventBridge, cada minuto | Llama a `reservations` (`POST /reservations/expire-overdue`), que expira las reservas vencidas y publica `ReservationExpired`. |
| `maintenance_detector` (obligatoria) | Cola `urbanmove-maintenance-detector` | Con `VehicleBatteryLow` o un `RideFinished` con batería baja, crea una orden de recarga en `maintenance`. |
| `datamart_builder` (ampliación) | EventBridge, cada minuto | Lee `trusted/` y escribe los 9 data marts en `curated/`. |
| `relocation_planner` (ampliación) | EventBridge, cada minuto | Lee el data mart de demanda, publica `DemandHotspotDetected` y crea órdenes en `relocation`. |

`lambda_shared/` es código común (HTTP con timeout y reintentos, acceso a S3, logs JSON) que `package.py` copia dentro del .zip de cada Lambda.

## Tests

Cada Lambda se prueba por separado (lo mismo que hace el CI):

```bash
cd lambdas/datalake_ingest && PYTHONPATH=.:.. python -m pytest -q
```

En Windows (PowerShell): `$env:PYTHONPATH=".;.."; python -m pytest -q`

## Empaquetar

```bash
python lambdas/package.py            # deja los .zip en lambdas/dist/
```
