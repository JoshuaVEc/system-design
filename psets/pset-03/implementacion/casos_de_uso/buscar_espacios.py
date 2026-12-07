from dominio.espacios import NodoEspacio, RecursoReservable
from dominio.value_objects import FranjaHoraria


class BuscarEspaciosDisponibles:
    """Caso de uso unificado para consultar disponibilidad (con soporte cache-aside opcional)."""

    def __init__(self, cache=None):
        self.cache = cache
        self.consultas_al_repositorio = 0

    def ejecutar(self, nodo: NodoEspacio, franja: FranjaHoraria) -> list[RecursoReservable]:
        if self.cache is not None:
            en_cache = self.cache.obtener(nodo.id_nodo, franja)
            if en_cache is not None:
                return en_cache

        self.consultas_al_repositorio += 1
        disponibles = nodo.buscar_disponibles(franja)
        if self.cache is not None:
            self.cache.guardar(nodo.id_nodo, franja, disponibles)
        return disponibles
