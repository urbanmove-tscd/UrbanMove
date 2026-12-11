"""Puertos de analytics: contratos que el dominio necesita del exterior.

- MartRepository      -> dónde están los data marts (S3 curated/ o una carpeta local)
- FailedEventsMonitor -> cuántos eventos hay en la dead-letter queue
"""

from abc import ABC, abstractmethod


class MartRepository(ABC):
    @abstractmethod
    def ping(self) -> None:
        """Lanza una excepción si el almacenamiento no está accesible."""

    @abstractmethod
    def load(self, name: str) -> dict | None:
        """Documento del data mart ({mart, generated_at, events_used, rows}) o None si no existe."""


class FailedEventsMonitor(ABC):
    @abstractmethod
    def dead_letter_count(self) -> int | None:
        """Mensajes en la DLQ, o None si no se puede consultar."""
