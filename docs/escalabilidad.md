# Escalabilidad

## Cómo escala cada parte (enunciado 7.2)

| Parte | Cómo escala | Por qué es posible |
|---|---|---|
| **App de usuarios, reservations y rides** | Horizontalmente: más réplicas detrás de un balanceador (`docker compose up --scale rides=3` tras quitar el puerto fijo, o réplicas en ECS/Kubernetes) | No guardan estado en memoria: cada petición es independiente y el estado está en su base de datos. La app de usuarios es un cliente sin estado |
| **Consumidores de eventos** | Varias réplicas de un servicio leen de la misma cola SQS; cada mensaje lo procesa una sola | SQS reparte los mensajes. Al ser idempotentes, una entrega doble no hace daño |
| **Lambdas** | Procesan en paralelo: Lambda lanza varias instancias si la cola crece (lotes de 10 mensajes) | No tienen estado. Cada mensaje se procesa por separado (`ReportBatchItemFailures`) |
| **Data Lake** | Crece por volumen y tiempo sin reorganizar | Particionado por fecha y productor (raw) y por tipo y día (trusted). Escribir es añadir ficheros nuevos |
| **Data marts** | Recalculables por ventanas temporales | Las funciones de `marts.py` son puras: el mismo cálculo sirve para un día o una hora. `demanda` ya usa una ventana de 60 minutos |
| **Analytics** | Réplicas sin estado; la caché de 15 s reduce las lecturas a S3 | Solo lee `curated/` y nunca llama a reservations ni a rides |

**La analítica no bloquea las operaciones.** Reservar, iniciar o terminar un viaje solo escribe en la base de datos del servicio y publica un evento. Todo lo analítico ocurre después, de forma asíncrona, desde otras colas y Lambdas.

## Cuellos de botella probables

### 1. El recálculo completo de los data marts

**Problema.** `datamart_builder` lee **todos** los eventos de `trusted/` en cada ejecución. Con millones de eventos, cada pasada tardaría más y costaría más lecturas.

**Mitigación.**
- **Ventanas temporales.** Los data marts de flujo (viajes, reservas, demanda por hora) se recalculan solo para las particiones `date=` de hoy y se acumulan con los totales de días anteriores. Esos totales ya están guardados en `curated/domain=<mart>/date=<día>/snapshot.json`.
- **Instantánea de estado.** La flota se calcula desde una instantánea diaria más los eventos del día, en vez de reproducir la historia completa.
- **Formato columnar.** A mayor escala, guardar trusted en Parquet y consultar con Athena o DuckDB en lugar de leer JSON uno a uno.

### 2. availability como punto caliente

**Problema.** Cada reserva y cada inicio de viaje consulta a availability, y availability procesa los eventos de todos los vehículos. En hora punta es el servicio más solicitado y su SQLite solo admite un escritor a la vez.

**Mitigación.**
- Varias réplicas de availability. Para que puedan compartir datos hay que cambiar SQLite por una base de datos con escrituras concurrentes (PostgreSQL o DynamoDB, con clave `vehicle_id`).
- Particionar la cola de availability por zona (FIFO con `MessageGroupId = zone_id`): mantiene el orden de los eventos de cada vehículo y permite procesar zonas en paralelo.
- Las consultas de disponibilidad de la app de usuarios se pueden servir desde una réplica de lectura o una caché de pocos segundos.

### 3. La reserva del mismo vehículo en hora punta

**Problema.** Muchos usuarios intentando reservar los pocos vehículos de una zona con déficit.

**Mitigación.** Ya está resuelto sin bloqueos largos. El índice único parcial de reservations rechaza la segunda reserva en la propia base de datos (409 inmediato), sin "comprobar y luego insertar". Además, el déficit dispara la recolocación para aumentar la oferta en esa zona.

## Configuración en el despliegue

- Cada microservicio es un contenedor independiente, con su volumen de datos, su health check y su reinicio automático.
- Las Lambdas tienen 256 MB y 30 s de timeout. La concurrencia la gestiona Lambda según el tamaño de la cola; en AWS real se limitaría con `ReservedConcurrentExecutions` para no saturar maintenance o relocation.
- En AWS real, los contenedores irían a ECS con *autoscaling* por CPU o número de peticiones en reservations y rides, que son los servicios de más carga.
