"""Lógica de negocio de analytics.

Lee los data marts (a través del puerto MartRepository) y calcula los
indicadores que muestra el dashboard. Solo depende del modelo y los puertos.

Tolerancia a fallos y rendimiento:
- Caché de `cache_seconds` por data mart: el dashboard puede refrescar a
  menudo sin leer S3 en cada petición.
- Degradación: si S3 no responde, se sirve la última copia en caché marcada
  como `stale` en vez de devolver un error. Solo falla si nunca se leyó.
- Analytics nunca llama a reservations ni a rides: la analítica no puede
  bloquear las operaciones principales.
"""

import time
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timezone

from .domain.model import KNOWN_MARTS, VEHICLE_STATUSES, Mart, MartNotFound, StorageUnavailable
from .ports.ports import FailedEventsMonitor, MartRepository


class AnalyticsService:
    def __init__(
        self,
        repository: MartRepository,
        failed_events: FailedEventsMonitor,
        cache_seconds: float = 15,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.repository = repository
        self.failed_events = failed_events
        self.cache_seconds = cache_seconds
        self.clock = clock
        self._cache: dict[str, tuple[float, dict]] = {}

    def check_health(self) -> None:
        self.repository.ping()

    # ---------- data marts ----------

    def get_mart(self, name: str) -> Mart:
        if name not in KNOWN_MARTS:
            raise MartNotFound(name)
        cached = self._cache.get(name)
        if cached and self.clock() - cached[0] < self.cache_seconds:
            return Mart(**cached[1])
        try:
            document = self.repository.load(name)
        except Exception as exc:  # noqa: BLE001 - S3 caído o lento
            if cached:
                return Mart(**cached[1], stale=True)
            raise StorageUnavailable(str(exc)) from exc
        if document is None:
            raise MartNotFound(name)
        self._cache[name] = (self.clock(), document)
        return Mart(**document)

    def _rows(self, name: str) -> list[dict]:
        try:
            return self.get_mart(name).rows
        except MartNotFound:
            return []  # todavía no generado: indicadores a cero

    def list_marts(self) -> list[dict]:
        result = []
        for name in KNOWN_MARTS:
            try:
                mart = self.get_mart(name)
                result.append(
                    {
                        "mart": name,
                        "generated_at": mart.generated_at,
                        "rows": len(mart.rows),
                        "stale": mart.stale,
                    }
                )
            except MartNotFound:
                result.append({"mart": name, "generated_at": None, "rows": 0, "stale": False})
        return result

    # ---------- indicadores ----------

    def fleet(self) -> dict:
        """Vehículos por estado (todos los estados, aunque sea 0) y por zona."""
        by_status = dict.fromkeys(VEHICLE_STATUSES, 0)
        by_zone: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        by_type: dict[str, int] = defaultdict(int)
        for row in self._rows("flota"):
            by_status[row["status"]] = by_status.get(row["status"], 0) + row["vehicles"]
            by_zone[row["zone_id"]][row["status"]] += row["vehicles"]
            by_type[row["vehicle_type"]] += row["vehicles"]
        return {
            "total": sum(by_status.values()),
            "by_status": by_status,
            "by_type": dict(by_type),
            "by_zone": {zone: dict(statuses) for zone, statuses in sorted(by_zone.items())},
        }

    def demand(
        self, zone: str | None = None, vehicle_type: str | None = None, status: str | None = None
    ) -> dict:
        rows = [
            r
            for r in self._rows("demanda")
            if (zone is None or r["zone_id"] == zone)
            and (vehicle_type is None or r["vehicle_type"] == vehicle_type)
            and (status is None or r["status"] == status)
        ]
        by_hour = [
            r
            for r in self._rows("demanda_por_hora")
            if (zone is None or r["zone_id"] == zone)
            and (vehicle_type is None or r["vehicle_type"] == vehicle_type)
        ]
        return {
            "zones": rows,
            "deficit": [r for r in rows if r["status"] == "DEFICIT"],
            "excess": [r for r in rows if r["status"] == "EXCESS"],
            "by_hour": by_hour,
        }

    def reservations(self) -> dict:
        rows = self._rows("reservas")
        created = sum(r["created"] for r in rows)
        unused = sum(r["cancelled"] + r["expired"] for r in rows)
        return {
            "created": created,
            "cancelled": sum(r["cancelled"] for r in rows),
            "expired": sum(r["expired"] for r in rows),
            "unused_pct": round(unused / created * 100, 1) if created else 0.0,
            "by_zone": sorted(rows, key=lambda r: r["created"], reverse=True),
        }

    def rides(self) -> dict:
        rows = self._rows("viajes")
        total = sum(r["rides"] for r in rows)
        minutes = sum(r["rides"] * r["avg_duration_min"] for r in rows)
        by_hour: dict[int, int] = defaultdict(int)
        routes: dict[tuple[str, str], int] = defaultdict(int)
        for r in rows:
            by_hour[r["hour"]] += r["rides"]
            routes[(r["origin_zone"], r["destination_zone"])] += r["rides"]
        top_routes = sorted(routes.items(), key=lambda item: item[1], reverse=True)[:5]
        return {
            "total": total,
            "avg_duration_min": round(minutes / total, 2) if total else 0.0,
            "by_hour": [{"hour": h, "rides": n} for h, n in sorted(by_hour.items())],
            "top_routes": [{"origin_zone": o, "destination_zone": d, "rides": n} for (o, d), n in top_routes],
        }

    def maintenance(self) -> dict:
        rows = self._rows("mantenimiento")
        out = [r for r in rows if r["out_of_service"]]
        withdrawals = sum(r["withdrawals"] for r in rows)
        return {
            "vehicles_out_of_service": len(out),
            "withdrawals": withdrawals,
            "by_type": {kind: sum(r[kind] for r in rows) for kind in ("charge", "repair", "review")},
            "battery_low_alerts": sum(r["battery_low_alerts"] for r in rows),
            "avg_minutes_out_of_service": (
                round(sum(r["minutes_out_of_service"] for r in rows) / withdrawals, 1) if withdrawals else 0.0
            ),
            "vehicles": sorted(rows, key=lambda r: r["minutes_out_of_service"], reverse=True),
        }

    def operations(self) -> dict:
        rows = self._rows("operaciones")
        completed = [r for r in rows if r["status"] == "COMPLETED"]
        return {
            "created": len(rows),
            "completed": len(completed),
            "avg_delay_min": (
                round(sum(r["delay_min"] for r in completed) / len(completed), 1) if completed else 0.0
            ),
            "orders": rows,
        }

    def users(self) -> dict:
        rows = self._rows("usuarios")
        return {
            "users": len(rows),
            "active_by_day": self._rows("usuarios_activos"),
            "top_riders": rows[:5],
            "top_cancellers": sorted(rows, key=lambda r: r["cancellations"], reverse=True)[:5],
        }

    def system(self) -> dict:
        """Salud de la capa analítica: frescura de los data marts y eventos fallidos (DLQ)."""
        marts = self.list_marts()
        generated = [m["generated_at"] for m in marts if m["generated_at"]]
        age = None
        if generated:
            newest = max(datetime.fromisoformat(g) for g in generated)
            age = round((datetime.now(timezone.utc) - newest).total_seconds())
        return {
            "dead_letter_messages": self.failed_events.dead_letter_count(),
            "marts_age_seconds": age,
            "marts": marts,
        }

    def overview(self) -> dict:
        """Todo lo que necesita el dashboard en una sola llamada."""
        return {
            "fleet": self.fleet(),
            "demand": self.demand(),
            "reservations": self.reservations(),
            "rides": self.rides(),
            "maintenance": self.maintenance(),
            "operations": self.operations(),
            "users": self.users(),
            "system": self.system(),
        }
