# Contratos de las APIs

Cada servicio expone su documentación interactiva (Swagger) en `http://localhost:<puerto>/docs` mientras el sistema está levantado. El contrato completo de cada API está exportado en esta carpeta como `<servicio>.openapi.json`.

Todos los servicios exponen `GET /health`.

**Códigos de respuesta comunes:** `200` OK · `201` creado · `401` no autenticado · `404` no existe · `409` conflicto (por ejemplo, vehículo ya reservado o transición de estado no permitida) · `422` datos de entrada inválidos · `503` servicio dependiente no disponible.

## identity (8001)
| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/users` | Registra un usuario con rol (USER, MAINTENANCE, ADMIN) |
| GET | `/users/{user_id}` | Consulta un usuario |
| POST | `/login` | Devuelve un token JWT |
| POST | `/validate` | Valida un token |

## profiles (8002)
| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/profiles` | Crea un perfil |
| GET | `/profiles/{user_id}` | Consulta un perfil |
| PUT | `/profiles/{user_id}` | Modifica un perfil |
| DELETE | `/profiles/{user_id}` | Baja lógica |

## inventory (8003)
| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/vehicles` | Registra la compra de un vehículo |
| GET | `/vehicles` | Lista los vehículos |
| GET | `/vehicles/{vehicle_id}` | Consulta un vehículo |
| PATCH | `/vehicles/{vehicle_id}/admin-status` | Cambia el estado administrativo |

## availability (8004)
| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/availability` | Vehículos disponibles (filtrable por zona/tipo) |
| GET | `/vehicles/{vehicle_id}` | Estado operativo de un vehículo |
| POST | `/vehicles/{vehicle_id}/transition` | Cambia el estado del vehículo |
| POST | `/vehicles/{vehicle_id}/battery` | Recibe el nivel de batería (telemetría) |

## reservations (8005)
| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/reservations` | Crea una reserva |
| GET | `/reservations` | Lista reservas |
| GET | `/reservations/{id}` | Consulta una reserva |
| POST | `/reservations/{id}/confirm` | Confirma |
| POST | `/reservations/{id}/cancel` | Cancela |
| POST | `/reservations/{id}/expire` | Expira una reserva |
| POST | `/reservations/{id}/fulfill` | La marca como usada (al iniciar viaje) |
| POST | `/reservations/expire-overdue` | Expira todas las caducadas |

## rides (8006)
| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/rides/start` | Inicia un viaje |
| POST | `/rides/{ride_id}/finish` | Finaliza el viaje en una zona |
| GET | `/rides` | Lista viajes |
| GET | `/rides/{ride_id}` | Consulta un viaje |

## history (8007)
| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/history/users/{user_id}` | Historial de un usuario |
| GET | `/history/vehicles/{vehicle_id}` | Historial de un vehículo |

## maintenance (8008)
| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/orders` | Crea una orden de mantenimiento |
| GET | `/orders` | Lista órdenes |
| GET | `/orders/{order_id}` | Consulta una orden |
| POST | `/orders/{order_id}/assign` | Asigna a un técnico |
| POST | `/orders/{order_id}/withdraw` | Retira el vehículo |
| POST | `/orders/{order_id}/complete` | Completa y devuelve a servicio |

## relocation (8009)
| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/orders` | Crea una orden de recolocación |
| GET | `/orders` | Lista órdenes |
| GET | `/orders/{order_id}` | Consulta una orden |
| POST | `/orders/{order_id}/assign` | Asignada |
| POST | `/orders/{order_id}/start` | En curso |
| POST | `/orders/{order_id}/complete` | Completada |

## analytics (8010)
| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/marts` | Data marts disponibles, filas y fecha de generación |
| GET | `/marts/{name}` | Filas de un data mart (404 si no existe o aún no se ha generado) |
| GET | `/kpis/overview` | Todos los indicadores en una llamada (lo usa el dashboard) |
| GET | `/kpis/fleet` | Vehículos por estado, tipo y zona |
| GET | `/kpis/demand?zone=&vehicle_type=&status=` | Disponibilidad frente a demanda; zonas con déficit o exceso |
| GET | `/kpis/reservations` | Reservas creadas, canceladas, caducadas y % sin usar |
| GET | `/kpis/rides` | Viajes por hora, duración media y rutas más frecuentes |
| GET | `/kpis/maintenance` | Vehículos fuera de servicio y tiempos de mantenimiento |
| GET | `/kpis/operations` | Recolocaciones creadas, completadas y retraso medio |
| GET | `/kpis/users` | Usuarios activos, con más viajes y con más cancelaciones |
| GET | `/kpis/system` | Antigüedad de los data marts y mensajes en la DLQ |

`503` si el Data Lake no está accesible y no hay copia en caché. Detalle de cada data mart: [../data-lake.md](../data-lake.md).