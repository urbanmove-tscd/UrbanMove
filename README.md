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
## Estructura de los módulos (Hexagonal)

<img width="1017" height="610" alt="image" src="https://github.com/user-attachments/assets/ba3e8d21-01da-4a31-9e99-cc505f388338" />

<img width="1235" height="537" alt="image" src="https://github.com/user-attachments/assets/2765af1c-4e45-4618-8106-b3af8e1e05f3" />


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


## Almacenamiento de eventos

<img width="1077" height="552" alt="image" src="https://github.com/user-attachments/assets/caa2349a-76cd-48ec-92e6-9d3be8706c4d" />



## Contenedores

<img width="856" height="588" alt="image" src="https://github.com/user-attachments/assets/b9ddb6e9-10c3-4064-9403-262867c3b4fd" />


## TESTs

<img width="877" height="447" alt="image" src="https://github.com/user-attachments/assets/063b0646-2280-45fa-baef-0d8e44431050" />

## Identity

El servicio exige la variable `JWT_SECRET` (no hay valor por defecto: si falta, no arranca).

- **Docker Compose:** copia `infra/.env.example` a `infra/.env` y pon tu secreto. Genera uno con
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- **Local con uvicorn** (desde `services/identity`):
  `uvicorn app.main:app --env-file ../../infra/.env`
- **Tests:** no hace falta configurar nada, `tests/conftest.py` define un valor de prueba.
