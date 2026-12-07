import threading
from dominio.pagos import Garantia
from casos_de_uso.puertos import PuertoRepositorioGarantias


class RepositorioGarantiasMemoria(PuertoRepositorioGarantias):
    """Almacén en memoria del contexto de Pagos (separado del de Reservas)."""

    def __init__(self):
        self._por_reserva: dict[str, Garantia] = {}
        self._lock = threading.Lock()

    def guardar(self, garantia: Garantia) -> None:
        with self._lock:
            self._por_reserva[garantia.id_reserva] = garantia

    def actualizar(self, garantia: Garantia) -> None:
        with self._lock:
            self._por_reserva[garantia.id_reserva] = garantia

    def obtener_por_reserva(self, id_reserva: str) -> Garantia | None:
        with self._lock:
            return self._por_reserva.get(id_reserva)
