from abc import ABC, abstractmethod
from dominio.value_objects import FranjaHoraria


class ObservadorCalendario(ABC):
    """Interfaz de dominio para observadores de eventos del calendario."""

    @abstractmethod
    def al_ocurrir_evento(
        self,
        evento: str,
        recurso_id: str,
        franja: FranjaHoraria,
        reserva=None,
    ) -> None:
        pass
