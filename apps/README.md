# Aplicaciones cliente

Tres interfaces separadas, cada una con su responsabilidad. Ninguna necesita instalar dependencias: solo Python 3.10+.

| Carpeta | Interfaz | Servicios que usa |
|---|---|---|
| `users/` | App de usuarios finales (CLI) | identity, profiles, availability, reservations, rides, history |
| `maintenance/` | App de mantenimiento y operaciones (CLI) | inventory, availability, maintenance, relocation, history, analytics |
| `dashboard/` | Dashboard operativo (web) | analytics (data marts), maintenance y relocation (órdenes), `/health` de los 10 servicios |

`urbanmove_client.py` es el cliente HTTP que comparten las dos CLI. Por defecto apunta a los puertos de `infra/docker-compose.yml` en `localhost`. Para cambiarlos, usa `URBANMOVE_HOST` o `<SERVICIO>_URL`. Cada comando envía un `X-Correlation-ID` nuevo y lo muestra si algo falla, para buscar ese flujo en los logs.

## App de usuarios

```bash
python apps/users/urbanmove_user.py register --email ana@ulpgc.es --password secreto
python apps/users/urbanmove_user.py login --email ana@ulpgc.es --password secreto   # guarda la sesión en ~/.urbanmove/
python apps/users/urbanmove_user.py vehicles --zone Z01
python apps/users/urbanmove_user.py reserve --vehicle <vehicle_id>
python apps/users/urbanmove_user.py confirm <reservation_id>
python apps/users/urbanmove_user.py start --vehicle <vehicle_id> --reservation <reservation_id>
python apps/users/urbanmove_user.py finish <ride_id> --zone Z03 --battery 64
python apps/users/urbanmove_user.py history
```

## App de mantenimiento y operaciones

```bash
python apps/maintenance/urbanmove_ops.py vehicle-add --type SCOOTER --model Xiaomi-4 --zone Z01
python apps/maintenance/urbanmove_ops.py battery --vehicle <vehicle_id> --level 12   # telemetría simulada
python apps/maintenance/urbanmove_ops.py alerts                                      # batería baja + órdenes abiertas
python apps/maintenance/urbanmove_ops.py assign <order_id>
python apps/maintenance/urbanmove_ops.py withdraw <order_id>                         # retira el vehículo
python apps/maintenance/urbanmove_ops.py complete <order_id>                         # vuelve a servicio
python apps/maintenance/urbanmove_ops.py relocations --status OPEN
python apps/maintenance/urbanmove_ops.py relocation-assign <order_id>
python apps/maintenance/urbanmove_ops.py relocation-start <order_id>
python apps/maintenance/urbanmove_ops.py relocation-complete <order_id> --vehicles S-1,S-2
python apps/maintenance/urbanmove_ops.py vehicle-history <vehicle_id>
```

## Dashboard operativo

Con `docker compose up` ya arranca en **http://localhost:8080**. Para lanzarlo fuera de Docker: `python apps/dashboard/server.py`.

Se actualiza cada 10 segundos. De dónde sale cada indicador:

| Indicador | Fuente |
|---|---|
| Recursos por estado (disponibles, reservados, en uso, en carga, en reparación, retirados...) | data mart `flota` vía analytics |
| Zonas con déficit o exceso | data mart `demanda` vía analytics |
| Viajes y demanda por franja horaria, rutas más frecuentes | data marts `viajes` y `demanda_por_hora` |
| Reservas por zona, % sin usar | data mart `reservas` |
| Órdenes de mantenimiento y recolocación abiertas, en curso y completadas | maintenance `/orders` y relocation `/orders` (en vivo) |
| Tiempo fuera de servicio, retraso de las recolocaciones | data marts `mantenimiento` y `operaciones` |
| Servicios activos y latencia | `/health` de cada microservicio |
| Eventos fallidos | mensajes en la DLQ (`analytics /kpis/system`) |
| Antigüedad de los data marts | `generated_at` de la capa curated |

Si un servicio cae, su casilla de salud se pone en rojo y su bloque queda vacío, pero el resto del dashboard sigue funcionando.
