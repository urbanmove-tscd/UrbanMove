# UrbanMove

Sistema distribuido de movilidad urbana (bicicletas y patinetes eléctricos). Proyecto de grupo de **Tecnologías de Servicios para Ciencia de Datos** (Grado en Ciencia e Ingeniería de Datos, ULPGC).

## Tecnologías

| Pieza | Tecnología |
|---|---|
| Microservicios | Python 3.12 + FastAPI (OpenAPI automático en `/docs`) |
| Base de datos | SQLite, una por microservicio (cada servicio es dueño de sus datos) |
| Bus de eventos | SNS + SQS (con dead-letter queue) en LocalStack |
| Data Lake | S3 en LocalStack: `raw/`, `trusted/`, `curated/` |
| Lambdas | Python en LocalStack |
| Despliegue local | Docker Compose |
| CI | GitHub Actions: ruff, pytest y docker build |

## Estructura del repositorio

```
services/      un directorio por microservicio (app/, tests/, Dockerfile)
shared/        código común: formato de eventos y logs con correlation id
lambdas/       funciones serverless
apps/          app de usuarios, app de mantenimiento y dashboard
infra/         docker-compose.yml y script de LocalStack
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
| analytics | 8010 | esqueleto |

Documentación interactiva de cada API: `http://localhost:<puerto>/docs`

## Cómo levantarlo en local

Requisitos: Docker Desktop.

```bash
docker compose -f infra/docker-compose.yml up --build
```

Esto arranca LocalStack (crea el tópico SNS, las colas SQS, la DLQ y el bucket del Data Lake) y los 10 microservicios.

## Construcción y despliegue

Cómo se construye y arranca cada servicio: ver [docs/despliegue.md](docs/despliegue.md).

## Identity

El servicio exige la variable `JWT_SECRET` (no hay valor por defecto: si falta, no arranca).

- **Docker Compose:** crea infra/.env con la línea JWT_SECRET=<secreto>. Genera uno con
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- **Local con uvicorn** (desde `services/identity`):
  `uvicorn app.main:app --env-file ../../infra/.env`
- **Tests:** no hace falta configurar nada, `tests/conftest.py` define un valor de prueba.
