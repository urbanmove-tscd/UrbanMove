# ADR-002: Data marts construidos por una Lambda sobre el Data Lake; analytics solo lee `curated/`

**Estado:** aceptada

## Problema

El dashboard y la regla de recolocación necesitan indicadores agregados: flota por estado, demanda por zona y hora, reservas que no se usan, tiempos de mantenimiento... Esos datos están repartidos entre las bases de datos de seis microservicios. Hay que decidir dónde y cuándo se calculan, sin que la analítica frene las reservas y los viajes y sin romper la propiedad de los datos.

## Alternativas

1. **analytics consulta en vivo las APIs (o las bases de datos) de los demás servicios** en cada petición del dashboard. Los datos están siempre al día, pero cada refresco del dashboard carga a reservations y rides, y leer bases de datos ajenas rompe la propiedad de los datos.
2. **analytics consume los eventos y mantiene sus propias tablas agregadas.** Funciona, pero mezcla en un mismo servicio la ingesta, el cálculo y la consulta, y no deja un histórico de eventos crudos para auditar o recalcular.
3. **Data Lake por capas + Lambda programada que construye los data marts en `curated/`**, con analytics como servicio de solo lectura sobre esa capa.

## Decisión

Opción 3:

- La Lambda `datalake_ingest` guarda todos los eventos en `raw/` y los válidos en `trusted/`.
- La Lambda `datamart_builder` (cada minuto) recalcula los 9 data marts desde `trusted/` y los escribe en `curated/domain=<mart>/`.
- analytics solo lee `curated/` (con caché de 15 s) y expone los indicadores. El dashboard y la Lambda `relocation_planner` consumen esos datos.

## Consecuencias

- ✅ Separación total entre operación y analítica: reservar o viajar nunca espera a la analítica, y analytics nunca llama a reservations ni a rides.
- ✅ Se respeta la propiedad de los datos: nadie lee bases de datos ajenas; todo sale de los eventos.
- ✅ Los data marts se pueden recalcular desde cero en cualquier momento (funciones puras sobre `trusted/`), lo que también recupera de un fallo de la Lambda.
- ✅ `raw/` conserva el histórico completo para auditoría, incluso los eventos inválidos.
- ⚠️ Los indicadores llevan hasta ~1 minuto de retraso (más la caché de analytics). Es aceptable para un dashboard operativo y para la recolocación. Las órdenes abiertas, que sí necesitan estar al día, el dashboard las lee en vivo de maintenance y relocation.
- ⚠️ El recálculo completo no escala indefinidamente. La mitigación (ventanas temporales e instantáneas diarias) está en [escalabilidad.md](../escalabilidad.md).
