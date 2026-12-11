# Estados de los vehículos y transiciones

El estado operativo de cada bicicleta o patinete lo guarda **availability**. Es el **único servicio que valida las transiciones**: la tabla `ALLOWED_TRANSITIONS` de `services/availability/app/domain/model.py` define qué cambios están permitidos. Los demás servicios no cambian el estado directamente: publican eventos y availability los aplica.

El estado *administrativo* (activo o dado de baja como activo de la empresa) es otra cosa y lo guarda **inventory**. Ver [propiedad-de-datos.md](propiedad-de-datos.md).

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE: VehiclePurchased
    AVAILABLE --> RESERVED: VehicleReserved
    RESERVED --> AVAILABLE: ReservationCancelled / ReservationExpired
    AVAILABLE --> IN_USE: RideStarted (sin reserva)
    RESERVED --> IN_USE: RideStarted (con reserva)
    IN_USE --> AVAILABLE: RideFinished (batería ≥ 20 %)
    IN_USE --> LOW_BATTERY: RideFinished (batería < 20 %)
    AVAILABLE --> LOW_BATTERY: telemetría < 20 % (publica VehicleBatteryLow)
    AVAILABLE --> WITHDRAWN: VehicleWithdrawnForMaintenance
    LOW_BATTERY --> WITHDRAWN: VehicleWithdrawnForMaintenance
    WITHDRAWN --> CHARGING: orden de tipo CHARGE
    WITHDRAWN --> REPAIRING: orden de tipo REPAIR
    CHARGING --> REPAIRING
    CHARGING --> READY_FOR_SERVICE: VehicleReturnedToService
    REPAIRING --> READY_FOR_SERVICE: VehicleReturnedToService
    WITHDRAWN --> READY_FOR_SERVICE: VehicleReturnedToService (REVIEW)
    READY_FOR_SERVICE --> AVAILABLE: VehicleReturnedToService
    REPAIRING --> RETIRED: baja definitiva
    WITHDRAWN --> RETIRED
    AVAILABLE --> RETIRED
    RETIRED --> [*]
```

## Tabla de transiciones

| Desde | Hacia | Evento que la provoca | Productor del evento | Quién la valida |
|---|---|---|---|---|
| (nuevo) | AVAILABLE | `VehiclePurchased` | inventory | availability |
| AVAILABLE | RESERVED | `VehicleReserved` | reservations | availability (y reservations evita la doble reserva con un índice único) |
| RESERVED | AVAILABLE | `ReservationCancelled`, `ReservationExpired` | reservations (expiración disparada por la Lambda `reservation_expiration`) | availability. Si el vehículo ya no está RESERVED (p. ej. ya está IN_USE), el evento se ignora |
| AVAILABLE / RESERVED | IN_USE | `RideStarted` | rides | rides comprueba antes con availability. Si está RESERVED exige la reserva del mismo usuario |
| IN_USE | AVAILABLE | `RideFinished` con batería ≥ umbral | rides | availability (también cambia la zona a la de destino) |
| IN_USE | LOW_BATTERY | `RideFinished` con batería < umbral | rides | availability |
| AVAILABLE | LOW_BATTERY | telemetría `POST /vehicles/{id}/battery` | availability (publica `VehicleBatteryLow`) | availability |
| AVAILABLE / LOW_BATTERY / RESERVED | WITHDRAWN | `VehicleWithdrawnForMaintenance` | maintenance | availability |
| WITHDRAWN | CHARGING / REPAIRING | mismo evento, según el tipo de orden (CHARGE / REPAIR) | maintenance | availability |
| CHARGING / REPAIRING / WITHDRAWN | READY_FOR_SERVICE | `VehicleReturnedToService` | maintenance | availability |
| READY_FOR_SERVICE | AVAILABLE | `VehicleReturnedToService` (mismo evento, segundo paso) | maintenance | availability |
| AVAILABLE / WITHDRAWN / REPAIRING | RETIRED | `POST /vehicles/{id}/transition?status=RETIRED` | operaciones | availability. Estado final: no sale de él |
| (cualquiera) | misma, otra zona | `RelocationOrderCompleted` | relocation | availability (solo cambia la zona) |

Una transición no permitida (por ejemplo, de RETIRED a AVAILABLE) se rechaza con **409**.

## Estados de las órdenes

| Entidad | Estados | Servicio |
|---|---|---|
| Reserva | PENDING → CONFIRMED → FULFILLED; PENDING/CONFIRMED → CANCELLED / EXPIRED | reservations ([reservations.md](reservations.md)) |
| Viaje | IN_PROGRESS → FINISHED | rides |
| Orden de mantenimiento | OPEN → ASSIGNED → IN_PROGRESS (retirado) → COMPLETED (en servicio) | maintenance |
| Orden de recolocación | OPEN → ASSIGNED → IN_PROGRESS → COMPLETED | relocation |
