# Propiedad de datos

Cada microservicio es el **único dueño** de sus tablas. Ningún servicio lee ni escribe en la base de datos de otro: si necesita esos datos, llama a su API (síncrono) o escucha sus eventos (asíncrono).

| Servicio | Tabla (SQLite) | Qué guarda | Cómo lo usan los demás |
|---|---|---|---|
| identity | `users` | Credenciales y rol: `user_id`, `email`, `password_hash`, `role` (USER / MAINTENANCE / ADMIN) | Evento `UserRegistered`; `POST /validate` para validar tokens |
| profiles | `profiles` | Datos personales y preferencias: nombre, teléfono, tipo de vehículo preferido, baja lógica (`active`) | API `/profiles` |
| inventory | `vehicles` | El vehículo como **activo**: tipo, modelo, fecha de compra, zona inicial, estado administrativo (ACTIVE / RETIRED) | Evento `VehiclePurchased` |
| availability | `vehicles` | El vehículo como **recurso operativo**: estado (AVAILABLE, RESERVED, IN_USE…), zona actual, batería | API `GET /vehicles/{id}` (la usan reservations y rides); eventos `VehicleBatteryLow` |
| availability | `processed_events` | `event_id` ya procesados (idempotencia) | Solo uso interno |
| reservations | `reservations` | Reservas: usuario, vehículo, zona, estado (PENDING… EXPIRED), `expires_at` | API `/reservations`; eventos `VehicleReserved`, `ReservationCancelled`, `ReservationExpired` |
| rides | `rides` | Viajes: origen, destino, duración, coste, batería al terminar | API `/rides`; eventos `RideStarted`, `RideFinished` |
| history | `history` | Copia de todos los eventos relevantes, indexada por usuario y vehículo (`event_id` como clave → idempotente) | API `/history/users/{id}`, `/history/vehicles/{id}` |
| maintenance | `maintenance_orders` | Órdenes de mantenimiento: vehículo, tipo (CHARGE / REPAIR / REVIEW), estado | API `/orders`; eventos `VehicleWithdrawnForMaintenance`, `VehicleReturnedToService` |
| relocation | `relocation_orders` | Órdenes de recolocación: zona origen y destino, tipo, cantidad, vehículos movidos, estado | API `/orders`; eventos `RelocationOrderCreated`, `RelocationOrderCompleted` |
| analytics | (sin SQLite) `curated/` del Data Lake, solo lectura | Lee los 9 data marts y calcula indicadores; caché en memoria de 15 s | API `/marts` y `/kpis/*` para el dashboard |

**Fuera de los microservicios:** el Data Lake (`s3://urbanmove-datalake`) no es de ningún microservicio y ningún servicio lo usa como base de datos transaccional.

| Capa | La escribe | La lee |
|---|---|---|
| `raw/`, `trusted/`, `quarantine/` | Lambda `datalake_ingest` | Lambda `datamart_builder` (trusted) |
| `curated/` | Lambda `datamart_builder` | analytics, Lambda `relocation_planner` |

Ver [data-lake.md](data-lake.md).

## ¿Por qué hay dos tablas `vehicles`?

No es una duplicación: cada servicio guarda una **parte distinta** del vehículo.

- **inventory** responde a "¿qué vehículos tiene la empresa?" (datos de compra, casi no cambian).
- **availability** responde a "¿qué se puede usar ahora mismo y dónde está?" (cambia en cada reserva o viaje).

availability crea su fila al recibir `VehiclePurchased`. Así una consulta de disponibilidad, que es muy frecuente, no depende de que inventory esté levantado.

## Reglas de integridad en cada base de datos

| Servicio | Índice | Para qué |
|---|---|---|
| reservations | `one_active_reservation_per_vehicle` (único) | Un vehículo no puede tener dos reservas activas, aunque lleguen dos peticiones a la vez |
| reservations | `one_active_reservation_per_user` (único) | Un usuario no puede tener dos reservas activas |
| maintenance | `one_open_order_per_vehicle` (único) | No se crean dos órdenes abiertas para el mismo vehículo (idempotencia ante eventos repetidos) |
| relocation | `one_open_order_per_route` (único) | No se crean dos órdenes abiertas para el mismo trayecto y tipo de vehículo |