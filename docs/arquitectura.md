# Arquitectura de UrbanMove

## Vista de contexto

```mermaid
flowchart LR
    U([Usuario final]) -- app de usuarios --> SYS
    M([Personal de mantenimiento]) -- app de mantenimiento --> SYS
    O([Operaciones]) -- dashboard --> SYS
    V([Vehículos: telemetría simulada]) -- batería --> SYS
    SYS[[Sistema UrbanMove]]
    SYS -. eventos .-> DL[(Data Lake)]
```

- **Actores:** usuarios finales, personal de mantenimiento y operaciones.
- **Sistemas externos simulados:** la telemetría de los vehículos (`POST /vehicles/{id}/battery`) y AWS (LocalStack).
- **Límites:** todo lo que hay dentro de docker compose. No hay pagos reales ni GPS real: el coste de un viaje es preliminar y las zonas son identificadores (Z01, Z02...).

## Vista de contenedores

Todo se levanta con un único `docker compose up`:

- **10 microservicios FastAPI** (puertos 8001–8010). Cada uno tiene su propia base de datos SQLite en un volumen, salvo analytics, que lee la capa curated del Data Lake.
- **LocalStack:** el tópico SNS `urbanmove-events`, una cola SQS por consumidor, la DLQ `urbanmove-dlq`, el bucket S3 `urbanmove-datalake`, EventBridge y las 5 Lambdas.
- **Dashboard** (puerto 8080) y las apps CLI de usuarios y mantenimiento (`apps/`).

```mermaid
flowchart TB
    subgraph Clientes
        AU[App usuarios CLI]
        AM[App mantenimiento CLI]
        DB[Dashboard :8080]
    end
    subgraph Microservicios
        ID[identity]
        PR[profiles]
        INV[inventory]
        AV[availability]
        RES[reservations]
        RI[rides]
        HI[history]
        MA[maintenance]
        RL[relocation]
        AN[analytics]
    end
    subgraph LocalStack
        SNS((SNS urbanmove-events))
        QH[[SQS history]]
        QA[[SQS availability]]
        QP[[SQS profiles]]
        QI[[SQS datalake-ingest]]
        QM[[SQS maintenance-detector]]
        DLQ[[SQS urbanmove-dlq]]
        EB{{EventBridge 1 min}}
        L1[λ datalake_ingest]
        L2[λ maintenance_detector]
        L3[λ reservation_expiration]
        L4[λ datamart_builder]
        L5[λ relocation_planner]
        S3[(S3 raw / trusted / curated)]
    end
    AU --> ID & PR & AV & RES & RI & HI
    AM --> INV & AV & MA & RL & HI
    DB --> AN & MA & RL
    RES -- HTTP --> AV
    RI -- HTTP --> AV & RES
    ID & INV & AV & RES & RI & MA & RL -- publican --> SNS
    SNS --> QH --> HI
    SNS --> QA --> AV
    SNS --> QP --> PR
    SNS --> QI --> L1 --> S3
    SNS --> QM --> L2 --> MA
    QH & QA & QP & QI & QM -. 3 fallos .-> DLQ
    EB --> L3 --> RES
    EB --> L4
    S3 --> L4 --> S3
    EB --> L5
    S3 --> L5 --> RL
    S3 --> AN
```

Detalle de cada pieza: [lambdas.md](lambdas.md), [data-lake.md](data-lake.md), [eventos.md](eventos.md), [estados.md](estados.md).

## Estructura interna de los microservicios (arquitectura hexagonal)

Todos los microservicios siguen la misma estructura:

- `domain/`: modelo y reglas de negocio (estados, validaciones). No depende de nada externo.
- `ports/`: interfaces que el dominio necesita (repositorio, publicador de eventos, otros servicios).
- `adapters/`: implementaciones concretas de esos puertos (SQLite, SNS, llamadas HTTP a otros servicios).
- `service.py`: casos de uso; usa el dominio y los puertos.
- `api.py` / `main.py`: endpoints FastAPI y arranque del servicio.

![Estructura hexagonal](img/hexagonal.png)

![Capas de un microservicio](img/hexagonal2.png)

