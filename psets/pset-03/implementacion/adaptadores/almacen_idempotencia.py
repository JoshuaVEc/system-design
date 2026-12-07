import json
import threading


class AlmacenIdempotenciaMemoria:
    """Almacén compartido de claves de idempotencia entre instancias stateless."""

    def __init__(self):
        self._lock = threading.Lock()
        self._registros: dict[str, tuple[str, int, dict]] = {}

    @staticmethod
    def _serializar_cuerpo(body: dict | None) -> str:
        return json.dumps(body or {}, sort_keys=True, default=str)

    def consultar(self, clave: str, body: dict | None) -> tuple[str, tuple[int, dict] | None]:
        """Retorna ('NUEVA', None), ('REPETIDA', (status, body)) o ('CONFLICTO', None)."""
        firma = self._serializar_cuerpo(body)
        with self._lock:
            existente = self._registros.get(clave)
            if existente is None:
                return "NUEVA", None
            firma_guardada, status, resp_body = existente
            if firma_guardada != firma:
                return "CONFLICTO", None
            return "REPETIDA", (status, dict(resp_body))

    def guardar(self, clave: str, body: dict | None, status: int, resp_body: dict) -> None:
        firma = self._serializar_cuerpo(body)
        with self._lock:
            self._registros[clave] = (firma, status, dict(resp_body))
