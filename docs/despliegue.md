# Construcción, despliegue y CI

## Entorno de despliegue

UrbanMove se despliega en local con **Docker Compose** y **LocalStack**, que simula los servicios de AWS (SNS, SQS, S3 y Lambda) sin coste y sin credenciales reales. Se eligió así para que cualquier miembro del grupo, o el profesor, pueda reproducir el sistema completo con un único comando.

Todo está definido en `infra/docker-compose.yml`:

| Contenedor | Puerto | Qué es |
|---|---|---|
| localstack | 4566 | Simulación de AWS |
| identity | 8001 | Microservicio |
| profiles | 8002 | Microservicio |
| inventory | 8003 | Microservicio |
| availability | 8004 | Microservicio |
| reservations | 8005 | Microservicio |
| rides | 8006 | Microservicio |
| history | 8007 | Microservicio |
| maintenance | 8008 | Microservicio |
| relocation | 8009 | Microservicio |
| analytics | 8010 | Microservicio |

Cada microservicio tiene su propio volumen Docker (`<servicio>-data`) donde guarda su base de datos SQLite, de modo que los datos sobreviven a un reinicio del contenedor. Todos tienen `restart: unless-stopped`: si un contenedor se cae, Docker lo vuelve a arrancar.

## Pasos para levantar el sistema

Requisitos: Docker Desktop y Python 3.12.

**1. Configurar el secreto de identity**

Crear el fichero `infra/.env` con esta línea:

```
JWT_SECRET=<secreto>
```

Se puede generar un secreto con:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

El fichero `.env` está en `.gitignore` y nunca se sube al repositorio.

**2. Arrancar todo**

```powershell
docker compose -f infra/docker-compose.yml up --build
```

Orden de arranque:
1. Se levanta **LocalStack**. Al estar listo ejecuta `infra/localstack/init-aws.sh`, que crea:
   - el tópico SNS `urbanmove-events`;
   - la dead-letter queue `urbanmove-dlq`;
   - una cola SQS por consumidor (`urbanmove-history`, `urbanmove-availability`, `urbanmove-profiles`, `urbanmove-datalake-ingest`, `urbanmove-maintenance-detector`), suscrita al tópico y con redirección a la DLQ tras 3 fallos;
   - el bucket `urbanmove-datalake` con las capas `raw/`, `trusted/` y `curated/`.
2. Después ejecuta `infra/localstack/deploy-lambdas.sh`, que empaqueta las 5 Lambdas con `lambdas/package.py`, las crea (o actualiza su código) y las conecta a su disparador: las colas `urbanmove-datalake-ingest` y `urbanmove-maintenance-detector`, o reglas de EventBridge cada minuto. Ver [lambdas.md](lambdas.md).
3. Los microservicios esperan a que LocalStack pase su *health check* (que el tópico exista) antes de arrancar. Así nunca intentan publicar en un bus que todavía no existe.
4. El dashboard arranca en http://localhost:8080.

**3. Cargar datos de prueba**

Con todo levantado, desde la raíz del repositorio:

```powershell
python infra/seed.py
```

El script no escribe en ninguna base de datos directamente: llama a las APIs igual que lo haría un cliente real, y los eventos hacen el resto.

- Da de alta 5 vehículos en **inventory** (`POST /vehicles`). Cada alta publica `VehiclePurchased` y **availability** crea el vehículo como `AVAILABLE` con batería al 100 %.
- Registra 3 usuarios en **identity** (`POST /users`), uno por rol: `USER`, `ADMIN` y `MAINTENANCE`. Cada registro publica `UserRegistered` y **profiles** crea el perfil.
- Espera unos segundos y consulta **availability** para mostrar los vehículos disponibles. Así comprueba que los eventos han viajado correctamente por SNS/SQS.

Solo usa la librería estándar de Python, no hay que instalar nada.

**4. Recorrer los flujos de la demo**

```powershell
python scripts/demo_flujos.py
```

Crea la flota, hace el flujo de usuario, simula batería baja (la Lambda crea la orden de mantenimiento) y genera demanda en Z01 hasta que se crea una orden de recolocación. Ver [fallos.md](fallos.md) para los escenarios de fallo.

**5. Comprobar**

Cada servicio expone su documentación interactiva en `http://localhost:<puerto>/docs` y su estado en `http://localhost:<puerto>/health`.

## Parar y limpiar

```powershell
docker compose -f infra/docker-compose.yml down       # para los contenedores, conserva los datos
docker compose -f infra/docker-compose.yml down -v    # además borra los volúmenes (bases de datos)
```

Como todo se ejecuta en local con LocalStack, no se crea ningún recurso en AWS real y no hay coste.

## Cómo se construye y arranca cada microservicio

- **CI (lint y tests):** ejecuta ruff y pytest directamente con Python, sin Docker.
- **CI (job docker):** construye la imagen de cada servicio con su Dockerfile para comprobar que compila.
- **docker-compose:** construye y arranca los 10 servicios y descarga la imagen de LocalStack.
- Dentro de cada contenedor, **uvicorn** abre el puerto y sirve la app **FastAPI**, que expone los endpoints, la documentación `/docs` y valida los datos de entrada.

![Construcción y arranque de los servicios](img/despliegue.png)

## Pipeline de CI (GitHub Actions)

Definido en `.github/workflows/ci.yml`. Se ejecuta en cada push a `main` y en cada pull request:

1. **Lint:** comprueba estilo y formato con ruff (servicios, Lambdas, apps y scripts).
2. **Tests:** ejecuta pytest de cada uno de los 10 servicios en paralelo y publica los resultados como artefactos.
3. **Lambdas:** ejecuta los tests de cada Lambda por separado, las empaqueta con `lambdas/package.py` y publica los .zip como artefactos (`lambdas-<commit>`).
4. **Docker build:** solo si lint, tests y Lambdas pasan, construye la imagen de cada servicio.

![Pipeline de CI](img/pipeline-ci.png)