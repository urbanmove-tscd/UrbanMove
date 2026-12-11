## Vista de componentes

Los dos servicios críticos son **reservations** y **rides**: son los que más carga reciben y los que coordinan el estado de los vehículos. Ambos siguen la estructura hexagonal general descrita arriba; aquí se concreta qué puertos y adaptadores tiene cada uno y con qué servicios externos hablan. La diferencia con la plantilla general son los adaptadores HTTP hacia otros microservicios (`availability.py`, `reservations.py`).

### reservations

![reservations](img/reservations.png)


| Componente | Responsabilidad |
|---|---|
| `main.py` | Crea los adaptadores (SQLite, SNS, cliente HTTP de availability) y se los inyecta a `ReservationService`; arranca la app |
| `api.py` | Endpoints `/reservations`, traduce errores del dominio a códigos HTTP (404, 409, 503) |
| `service.py` | Casos de uso: crear, confirmar, cancelar, expirar, marcar como usada (`fulfill`). Primero guarda y después publica el evento |
| `domain/model.py` | Estados de la reserva (PENDING, CONFIRMED, FULFILLED, CANCELLED, EXPIRED) y errores de negocio |
| `adapters/db.py` | Persistencia SQLite. Los índices únicos impiden la doble reserva incluso con peticiones simultáneas |
| `adapters/events.py` | Publica `VehicleReserved`, `ReservationCancelled`, `ReservationExpired` en SNS |
| `adapters/availability.py` | Comprueba que el vehículo está AVAILABLE. Si availability no responde en 2 s, devuelve 503 en vez de reservar a ciegas |

### rides

![ride](img/ride.png)


| Componente | Responsabilidad |
|---|---|
| `main.py` | Crea los adaptadores (SQLite, SNS, clientes HTTP de availability y reservations) y se los inyecta a `RideService` |
| `api.py` | Endpoints `/rides/start`, `/rides/{id}/finish`, `/rides` |
| `service.py` | Inicia el viaje (comprueba el vehículo, consume la reserva, guarda y publica) y lo finaliza (calcula duración y coste: 0,50 € + 0,15 €/min). Finalizar es idempotente |
| `domain/model.py` | Estados del viaje (IN_PROGRESS, FINISHED) |
| `adapters/db.py` | Persistencia SQLite |
| `adapters/events.py` | Publica `RideStarted` y `RideFinished` |
| `adapters/availability.py` | Comprueba que el vehículo está AVAILABLE o RESERVED |
| `adapters/reservations.py` | Comprueba que la reserva es de ese usuario y vehículo y la marca como usada (FULFILLED) |