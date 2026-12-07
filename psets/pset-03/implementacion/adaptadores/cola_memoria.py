import threading
from typing import Callable
from casos_de_uso.puertos import PuertoColaEventos


class ColaMensajesMemoria(PuertoColaEventos):
    """Cola de mensajes en memoria para comunicación asíncrona entre contextos."""

    def __init__(self):
        self._topicos: dict[str, list[dict]] = {}
        self._lock = threading.Lock()

    def publicar(self, topico: str, mensaje: dict) -> None:
        with self._lock:
            self._topicos.setdefault(topico, []).append(dict(mensaje))

    def procesar_pendientes(self, topico: str, consumidor: Callable[[dict], object]) -> int:
        procesados = 0
        while True:
            with self._lock:
                cola = self._topicos.get(topico, [])
                if not cola:
                    break
                mensaje = cola.pop(0)
            consumidor(mensaje)
            procesados += 1
        return procesados
