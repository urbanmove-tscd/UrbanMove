# Diagramas de secuencia

Flechas continuas: llamadas síncronas (HTTP). Flechas discontinuas: eventos asíncronos (SNS → SQS). Todas las llamadas y eventos llevan el mismo `correlation_id`, que permite seguir el flujo completo en los logs.

## 1. Reserva de un vehículo

```mermaid
sequenceDiagram
    actor U as Usuario
    participant App as App usuarios
    participant R as reservations
    participant A as availability
    participant SNS as SNS urbanmove-events
    participant H as history

    U->>App: Reservar vehículo B-123
    App->>R: POST /reservations
    R->>A: GET /vehicles/B-123
    A-->>R: 200 status=AVAILABLE
    R->>R: INSERT reserva PENDING (índice único)
    alt ya hay una reserva activa del vehículo o del usuario
        R-->>App: 409 Conflict
    else reserva creada
        R-)SNS: VehicleReserved
        R-->>App: 201 reserva PENDING (expira en 5 min)
        SNS--)A: VehicleReserved (cola urbanmove-availability)
        A->>A: B-123: AVAILABLE → RESERVED
        SNS--)H: VehicleReserved (cola urbanmove-history)
    end
    U->>App: Confirmar
    App->>R: POST /reservations/{id}/confirm
    R-->>App: 200 CONFIRMED (se guarda 15 min más)
```

Si availability no responde en 2 s, reservations devuelve **503** y no crea la reserva.

## 2. Inicio de viaje

```mermaid
sequenceDiagram
    actor U as Usuario
    participant App as App usuarios
    participant RI as rides
    participant A as availability
    participant R as reservations
    participant SNS as SNS urbanmove-events
    participant H as history

    U->>App: Iniciar viaje con la reserva
    App->>RI: POST /rides/start (vehicle_id, reservation_id)
    RI->>A: GET /vehicles/B-123
    A-->>RI: 200 status=RESERVED
    RI->>R: GET /reservations/{id}
    R-->>RI: 200 (comprueba usuario y vehículo)
    RI->>R: POST /reservations/{id}/fulfill
    R-->>RI: 200 FULFILLED
    RI->>RI: INSERT viaje IN_PROGRESS
    RI-)SNS: RideStarted
    RI-->>App: 201 viaje iniciado
    SNS--)A: RideStarted
    A->>A: B-123: RESERVED → IN_USE
    SNS--)H: RideStarted
```

La reserva se marca como usada **antes** de guardar el viaje: así no puede caducar a mitad del viaje ni usarse dos veces.

## 3. Retirada por mantenimiento

```mermaid
sequenceDiagram
    participant A as availability
    participant SNS as SNS urbanmove-events
    participant L as λ maintenance_detector
    participant M as maintenance
    actor T as Técnico
    participant AppM as App mantenimiento
    participant H as history

    A-)SNS: VehicleBatteryLow (B-123, 12 %)
    Note over L: Lambda pendiente de implementar
    SNS--)L: cola urbanmove-maintenance-detector
    L->>M: POST /orders (CHARGE)
    M-->>L: 201 orden OPEN
    Note over L,M: Si la orden ya existe, el índice único<br/>evita duplicarla (idempotencia)

    T->>AppM: Ver órdenes abiertas
    AppM->>M: GET /orders?status=OPEN
    AppM->>M: POST /orders/{id}/assign
    M-->>AppM: ASSIGNED
    AppM->>M: POST /orders/{id}/withdraw
    M-->>AppM: IN_PROGRESS
    M-)SNS: VehicleWithdrawnForMaintenance (type=CHARGE)
    SNS--)A: VehicleWithdrawnForMaintenance
    A->>A: B-123: → WITHDRAWN → CHARGING
    SNS--)H: VehicleWithdrawnForMaintenance

    T->>AppM: Recarga terminada
    AppM->>M: POST /orders/{id}/complete
    M-->>AppM: COMPLETED
    M-)SNS: VehicleReturnedToService
    SNS--)A: VehicleReturnedToService
    A->>A: B-123: → READY_FOR_SERVICE → AVAILABLE
    SNS--)H: VehicleReturnedToService
```

## 4. Recolocación

```mermaid
sequenceDiagram
    participant DL as Data Lake / data mart demanda
    participant D as Detección de déficit
    participant RL as relocation
    participant SNS as SNS urbanmove-events
    actor T as Técnico
    participant AppM as App mantenimiento
    participant A as availability
    participant H as history

    D->>DL: Leer demanda por zona (última hora)
    Note over D: Zona Z02: menos de 3 disponibles<br/>y más de 10 reservas en la última hora
    D->>RL: POST /orders (Z01 → Z02, BIKE, 3)
    RL-->>D: 201 orden OPEN
    RL-)SNS: RelocationOrderCreated
    SNS--)H: RelocationOrderCreated

    T->>AppM: Ver órdenes de recolocación
    AppM->>RL: GET /orders
    AppM->>RL: POST /orders/{id}/assign
    AppM->>RL: POST /orders/{id}/start
    Note over T: Mueve las bicis físicamente
    AppM->>RL: POST /orders/{id}/complete (vehicle_ids)
    RL-->>AppM: COMPLETED
    RL-)SNS: RelocationOrderCompleted
    SNS--)A: RelocationOrderCompleted
    A->>A: Cada vehículo pasa a zona Z02
    SNS--)H: RelocationOrderCompleted
```

La parte de **detección de déficit** (data mart de demanda y componente que crea la orden) está pendiente de implementar.