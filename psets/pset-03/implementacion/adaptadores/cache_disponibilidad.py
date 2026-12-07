import threading
from datetime import datetime, timedelta
from typing import Optional

from casos_de_uso.puertos import PuertoReloj
from dominio.espacios import RecursoReservable
from dominio.eventos import ObservadorCalendario
from dominio.value_objects import FranjaHoraria


class CacheDisponibilidad(ObservadorCalendario):
    """Caché cache-aside sobre disponibilidad con TTL e invalidación por evento."""

    def __init__(self, reloj: PuertoReloj, ttl_segundos: int = 30):
        self._reloj = reloj
        self.ttl_segundos = ttl_segundos
        self._entradas: dict[tuple[str, FranjaHoraria], tuple[list[RecursoReservable], datetime]] = {}
        self._dependencias: dict[str, set[tuple[str, FranjaHoraria]]] = {}
        self._lock = threading.Lock()
        self.consultas_totales = 0
        self.hits = 0
        self.misses = 0

    def obtener(self, nodo_id: str, franja: FranjaHoraria) -> Optional[list[RecursoReservable]]:
        clave = (nodo_id, franja)
        ahora = self._reloj.ahora()
        with self._lock:
            self.consultas_totales += 1
            entrada = self._entradas.get(clave)
            if entrada is None:
                self.misses += 1
                return None
            recursos, expira_en = entrada
            if ahora > expira_en:
                self._entradas.pop(clave, None)
                self.misses += 1
                return None
            self.hits += 1
            return list(recursos)

    def guardar(self, nodo_id: str, franja: FranjaHoraria, recursos: list[RecursoReservable]) -> None:
        clave = (nodo_id, franja)
        expira_en = self._reloj.ahora() + timedelta(seconds=self.ttl_segundos)
        with self._lock:
            self._entradas[clave] = (list(recursos), expira_en)
            self._dependencias.setdefault(nodo_id, set()).add(clave)
            for r in recursos:
                self._dependencias.setdefault(r.id_nodo, set()).add(clave)

    def al_ocurrir_evento(
        self,
        evento: str,
        recurso_id: str,
        franja: FranjaHoraria,
        reserva=None,
    ) -> None:
        if evento not in ("ocupada", "liberada"):
            return
        with self._lock:
            # Invalida todas las entradas asociadas al recurso o contenedores que lo incluían
            claves_afectadas = list(self._dependencias.get(recurso_id, set()))
            for clave in claves_afectadas:
                if clave[1].se_solapa_con(franja):
                    self._entradas.pop(clave, None)
            # También invalidar cualquier entrada por franja solapada si el recurso estaba libre antes
            for clave in list(self._entradas.keys()):
                if clave[1].se_solapa_con(franja):
                    self._entradas.pop(clave, None)
