# Arquitectura de UrbanMove

## Vista de contenedores

Componentes desplegados con Docker Compose:

- 10 microservicios FastAPI (puertos 8001–8010), cada uno con su propia base de datos SQLite en un volumen.
- LocalStack: tópico SNS `urbanmove-events`, una cola SQS por consumidor, la DLQ `urbanmove-dlq` y el bucket S3 `urbanmove-datalake`.
- Lambdas desplegadas en LocalStack (ver `lambdas/README.md`).

PENDIENTEEE

## Estructura interna de los microservicios (arquitectura hexagonal)

Todos los microservicios siguen la misma estructura:

- `domain/`: modelo y reglas de negocio (estados, validaciones). No depende de nada externo.
- `ports/`: interfaces que el dominio necesita (repositorio, publicador de eventos, otros servicios).
- `adapters/`: implementaciones concretas de esos puertos (SQLite, SNS, llamadas HTTP a otros servicios).
- `service.py`: casos de uso; usa el dominio y los puertos.
- `api.py` / `main.py`: endpoints FastAPI y arranque del servicio.

![Estructura hexagonal](img/hexagonal.png)

![Capas de un microservicio](img/hexagonal2.png)

