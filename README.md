# UrbanMove

Sistema distribuido de movilidad urbana (bicicletas y patinetes eléctricos). Proyecto de grupo de **Tecnologías de Servicios para Ciencia de Datos** (Grado en Ciencia e Ingeniería de Datos, ULPGC).

## Tecnologías

| Pieza | Tecnología |
|---|---|
| Microservicios | Python 3.12 + FastAPI (OpenAPI automático en `/docs`) |
| Base de datos | SQLite, una por microservicio (cada servicio es dueño de sus datos) |
| Bus de eventos | SNS + SQS (con dead-letter queue) en LocalStack |
| Data Lake | S3 en LocalStack: `raw/`, `trusted/`, `curated/` |
| Lambdas | Python en LocalStack, disparadas por SQS y EventBridge |
| Despliegue local | Docker Compose |
| Aplicaciones cliente | CLI de usuarios, CLI de mantenimiento y dashboard web (Python estándar, sin dependencias) |
| CI | GitHub Actions: ruff, pytest de servicios y Lambdas, empaquetado de Lambdas y docker build |

## Estructura del repositorio

```
services/      un directorio por microservicio (app/, tests/, Dockerfile)
shared/        código común: formato de eventos y logs con correlation id
lambdas/       funciones serverless (una carpeta por Lambda + lambda_shared/)
apps/          app de usuarios, app de mantenimiento y dashboard
infra/         docker-compose.yml, scripts de LocalStack (infraestructura y Lambdas) y seed
scripts/       demo de los flujos, escenarios de fallo y reproceso de la DLQ
docs/          arquitectura, contratos de APIs y eventos, ADRs, evidencias
```
Cada microservicio sigue una arquitectura hexagonal: ver [docs/arquitectura.md](docs/arquitectura.md).

## Microservicios

| Servicio | Puerto local | Estado |
|---|---|---|
| identity | 8001 | **implementado** |
| profiles | 8002 | **implementado** |
| inventory | 8003 | **implementado** (plantilla de referencia) |
| availability | 8004 | **implementado** |
| reservations | 8005 | **implementado** (ver `docs/reservations.md`) |
| rides | 8006 | **implementado** |
| history | 8007 | **implementado** |
| maintenance | 8008 | **implementado** |
| relocation | 8009 | **implementado** |
| analytics | 8010 | **implementado** (data marts e indicadores) |

Documentación interactiva de cada API: `http://localhost:<puerto>/docs`

## Lambdas, Data Lake y apps

| Pieza | Dónde | Documentación |
|---|---|---|
| 5 Lambdas: ingesta, expiración de reservas, detección de mantenimiento, data marts y recolocación | `lambdas/` | [docs/lambdas.md](docs/lambdas.md) |
| Data Lake (`raw/`, `trusted/`, `curated/`) y 9 data marts | S3 `urbanmove-datalake` | [docs/data-lake.md](docs/data-lake.md) |
| App de usuarios, app de mantenimiento y dashboard | `apps/` | [apps/README.md](apps/README.md) |

## Cómo levantarlo en local

Requisitos: Docker Desktop y Python 3.10+ (solo para las apps y los scripts; no hace falta instalar paquetes).

```bash
# 1. Secreto de identity (una sola vez)
python -c "import secrets; print('JWT_SECRET=' + secrets.token_urlsafe(48))" > infra/.env

# 2. Todo el sistema: LocalStack + infraestructura + Lambdas + 10 microservicios + dashboard
docker compose -f infra/docker-compose.yml up --build -d

# 3. Recorrer los flujos de la demostración con datos de prueba
python scripts/demo_flujos.py
```

- Dashboard: **http://localhost:8080**
- Swagger de cada servicio: `http://localhost:<puerto>/docs`
- Escenarios de fallo: `python scripts/fallos/fallo_history.py` y `python scripts/fallos/fallo_mantenimiento_dlq.py` (ver [docs/fallos.md](docs/fallos.md))

Al arrancar, LocalStack ejecuta `init-aws.sh` (crea el tópico SNS, las colas SQS, la DLQ y el bucket) y después `deploy-lambdas.sh` (empaqueta y despliega las 5 Lambdas con sus disparadores).

## Documentación

| Tema | Documento |
|---|---|
| Arquitectura: contexto, contenedores y estructura hexagonal | [docs/arquitectura.md](docs/arquitectura.md) |
| Vista de componentes (reservations, rides) | [docs/componentes.md](docs/componentes.md) |
| Diagramas de secuencia | [docs/secuencia.md](docs/secuencia.md) |
| Estados y transiciones | [docs/estados.md](docs/estados.md) |
| Propiedad de datos | [docs/propiedad-de-datos.md](docs/propiedad-de-datos.md) |
| Contratos de APIs (OpenAPI) | [docs/api/](docs/api/README.md) |
| Contratos de eventos | [docs/eventos.md](docs/eventos.md) |
| Lambdas | [docs/lambdas.md](docs/lambdas.md) |
| Data Lake y data marts | [docs/data-lake.md](docs/data-lake.md) |
| Tolerancia a fallos y escenarios probados | [docs/fallos.md](docs/fallos.md) |
| Escalabilidad y cuellos de botella | [docs/escalabilidad.md](docs/escalabilidad.md) |
| Observabilidad | [docs/observabilidad.md](docs/observabilidad.md) |
| Decisiones (ADR) | [ADR-001](docs/adr/ADR-001-bus-de-eventos-sns-sqs.md), [ADR-002](docs/adr/ADR-002-data-marts-en-lambda-y-analytics-de-solo-lectura.md) |
| Despliegue y CI | [docs/despliegue.md](docs/despliegue.md) |

## Construcción y despliegue

Cómo se construye y arranca cada servicio: ver [docs/despliegue.md](docs/despliegue.md).

## Identity

El servicio exige la variable `JWT_SECRET` (no hay valor por defecto: si falta, no arranca).

- **Docker Compose:** crea infra/.env con la línea JWT_SECRET=<secreto>. Genera uno con
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- **Local con uvicorn** (desde `services/identity`):
  `uvicorn app.main:app --env-file ../../infra/.env`
- **Tests:** no hace falta configurar nada, `tests/conftest.py` define un valor de prueba.
