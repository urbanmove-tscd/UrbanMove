# ADR-001: Bus de eventos con SNS y una cola SQS por consumidor

**Estado:** aceptada

## Problema

Muchos componentes reaccionan a lo que pasa en otro: una reserva tiene que llegar a availability, history, el Data Lake y la Lambda de mantenimiento. Si el productor llamara a cada consumidor por HTTP:

- Una reserva fallaría si history está caído, aunque el historial no es crítico para reservar.
- reservations tendría que conocer a todos sus consumidores y cambiar cada vez que aparece uno nuevo.
- Un pico de carga en el Data Lake frenaría las reservas.

## Alternativas

1. **Llamadas HTTP síncronas** del productor a cada consumidor. Es lo más simple, pero acopla los servicios y propaga los fallos.
2. **Kafka o RabbitMQ.** Potentes, pero son un servicio más que operar, y Kafka es excesivo para el volumen de una práctica.
3. **SNS + una cola SQS por consumidor** (fan-out), en LocalStack, sustituible por AWS real sin cambiar código.

## Decisión

Opción 3. Los servicios publican cada evento **una sola vez** en el tópico SNS `urbanmove-events`. Cada consumidor tiene **su propia cola SQS** suscrita al tópico: history, availability, profiles, datalake-ingest y maintenance-detector. Todas comparten una dead-letter queue (`urbanmove-dlq`) que aparta los mensajes tras 3 fallos.

Las consultas que necesitan respuesta inmediata siguen siendo HTTP con timeout corto: reservations y rides preguntan a availability; rides consume la reserva en reservations.

## Consecuencias

- ✅ Un consumidor caído no afecta al productor ni a los demás: sus mensajes esperan en su cola (escenario de fallo 1).
- ✅ Añadir un consumidor nuevo es crear una cola y una suscripción, sin tocar al productor.
- ✅ Cada consumidor escala por separado y SQS reparte los mensajes entre réplicas.
- ✅ La DLQ permite revisar y reprocesar los fallos (escenario de fallo 2).
- ⚠️ Consistencia eventual: availability marca el vehículo RESERVED un instante después de crear la reserva. La doble reserva se impide igualmente, porque reservations la controla en su propia base de datos.
- ⚠️ SQS estándar puede entregar un mensaje dos veces o fuera de orden. Por eso todos los consumidores son idempotentes (`event_id`) y availability valida cada transición.
- ⚠️ La DLQ es común: al reprocesar hay que indicar a qué cola se devuelve el mensaje (`scripts/reprocesar_dlq.py --to`).
