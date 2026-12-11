"""Regla de recolocación (enunciado, sección 8.3).

Entrada: las filas del data mart `demanda` (una por zona y tipo de vehículo).

Para cada zona en DEFICIT (menos de 3 disponibles y más de 10 intentos de
uso en la última hora) se busca la zona del mismo tipo de vehículo con más
vehículos SOBRANTES y se propone mover desde ella los que faltan.

- Sobrantes de una zona = disponibles - max(mínimo, demanda de la última hora):
  nunca se deja a la zona de origen por debajo de lo que ella misma necesita.
- Se mueven los que faltan para llegar al mínimo, limitado por los sobrantes.
- Una misma zona de origen no se vacía dos veces en la misma pasada.
"""


def plan_relocations(rows: list[dict], min_available: int = 3) -> tuple[list[dict], list[dict]]:
    """Devuelve (hotspots, órdenes). Cada orden: from_zone, to_zone, vehicle_type, quantity, reason."""
    hotspots = [r for r in rows if r["status"] == "DEFICIT"]
    surplus = {
        (r["zone_id"], r["vehicle_type"]): r["available"] - max(min_available, r["demand_last_hour"])
        for r in rows
        if r["status"] != "DEFICIT"
    }

    orders = []
    # Primero las zonas con más demanda
    for hotspot in sorted(hotspots, key=lambda r: r["demand_last_hour"], reverse=True):
        vtype = hotspot["vehicle_type"]
        needed = max(min_available - hotspot["available"], 1)
        donors = [
            (zone, s)
            for (zone, t), s in surplus.items()
            if t == vtype and s > 0 and zone != hotspot["zone_id"]
        ]
        if not donors:
            continue
        donor_zone, donor_surplus = max(donors, key=lambda d: (d[1], d[0]))
        quantity = min(needed, donor_surplus)
        surplus[(donor_zone, vtype)] -= quantity
        orders.append(
            {
                "from_zone": donor_zone,
                "to_zone": hotspot["zone_id"],
                "vehicle_type": vtype,
                "quantity": quantity,
                "reason": (
                    f"Déficit en {hotspot['zone_id']}: {hotspot['available']} disponibles y "
                    f"{hotspot['demand_last_hour']} intentos de uso en la última hora"
                ),
            }
        )
    return hotspots, orders
