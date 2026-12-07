import threading
from dominio.entidades import Reserva
from casos_de_uso.puertos import PuertoRepositorioReservas


class RepositorioReservasMemoria(PuertoRepositorioReservas):
    """Adaptador de repositorio en memoria thread-safe."""

    def __init__(self):
        self._reservas: dict[str, Reserva] = {}
        self._lock = threading.Lock()

    def guardar(self, reserva: Reserva) -> None:
        with self._lock:
            self._reservas[reserva.id_reserva] = reserva

    def actualizar(self, reserva: Reserva) -> None:
        with self._lock:
            self._reservas[reserva.id_reserva] = reserva

    def obtener_por_id(self, id_reserva: str) -> Reserva | None:
        with self._lock:
            return self._reservas.get(id_reserva)

    def listar_todas(self) -> list[Reserva]:
        with self._lock:
            return list(self._reservas.values())
