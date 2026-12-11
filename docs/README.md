# Documentación de UrbanMove

| Documento | Contenido |
|---|---|
| [arquitectura.md](arquitectura.md) | Vista de contexto, vista de contenedores y estructura hexagonal |
| [componentes.md](componentes.md) | Vista de componentes de reservations y rides |
| [secuencia.md](secuencia.md) | Reserva, inicio de viaje, retirada por mantenimiento y recolocación |
| [estados.md](estados.md) | Estados de los vehículos, transiciones, eventos y quién las valida |
| [propiedad-de-datos.md](propiedad-de-datos.md) | Qué servicio es dueño de cada tabla |
| [api/](api/README.md) | Contratos de las APIs (OpenAPI) |
| [eventos.md](eventos.md) | Contrato de eventos: envoltura, productores y consumidores |
| [reservations.md](reservations.md) | Detalle del servicio de reservas |
| [lambdas.md](lambdas.md) | Las 5 Lambdas, disparadores y despliegue |
| [data-lake.md](data-lake.md) | Capas raw, trusted y curated; los 9 data marts; regla de recolocación |
| [fallos.md](fallos.md) | Mecanismos de tolerancia a fallos y los 2 escenarios probados |
| [escalabilidad.md](escalabilidad.md) | Cómo escala cada parte y cuellos de botella |
| [observabilidad.md](observabilidad.md) | Logs con correlation_id, métricas y capturas para el PDF |
| [adr/](adr/) | ADR-001 (bus SNS + SQS) y ADR-002 (data marts y analytics) |
| [despliegue.md](despliegue.md) | Cómo levantar, desplegar y el pipeline de CI |
