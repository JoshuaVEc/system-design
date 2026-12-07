from abc import ABC, abstractmethod
from dominio.calendario import CalendarioRecurso
from dominio.entidades import FabricaReserva, Reserva, Solicitante, ValidadorHorario
from dominio.value_objects import FranjaHoraria, ReglaDominioError


class NodoEspacio(ABC):
    """Componente base del patrón Composite para la jerarquía de espacios y recursos."""

    def __init__(self, id_nodo: str, nombre: str):
        self.id_nodo = id_nodo
        self.nombre = nombre

    @abstractmethod
    def buscar_disponibles(self, franja: FranjaHoraria) -> list["RecursoReservable"]:
        pass


class ContenedorEspacio(NodoEspacio):
    """Nodo compuesto (Campus, Edificio, Piso, Ala, Sala con recursos)."""

    def __init__(self, id_nodo: str, nombre: str, tipo_contenedor: str):
        super().__init__(id_nodo, nombre)
        self.tipo_contenedor = tipo_contenedor
        self._hijos: list[NodoEspacio] = []

    def agregar(self, nodo: NodoEspacio) -> None:
        self._hijos.append(nodo)

    @property
    def hijos(self) -> tuple[NodoEspacio, ...]:
        return tuple(self._hijos)

    def buscar_disponibles(self, franja: FranjaHoraria) -> list["RecursoReservable"]:
        disponibles: list[RecursoReservable] = []
        for hijo in self._hijos:
            disponibles.extend(hijo.buscar_disponibles(franja))
        return disponibles


class RecursoReservable(NodoEspacio):
    """Hoja del árbol Composite: cualquier recurso con su propio CalendarioRecurso."""

    def __init__(
        self,
        id_nodo: str,
        nombre: str,
        tipo_recurso: str,
        sede: str,
        validador_horario: ValidadorHorario,
        duraciones_permitidas: tuple[int, ...] = (60,),
        minutos_inicio_permitidos: tuple[int, ...] = (0,),
    ):
        super().__init__(id_nodo, nombre)
        self.tipo_recurso = tipo_recurso
        self.sede = sede
        self.validador_horario = validador_horario
        self.duraciones_permitidas = duraciones_permitidas
        self.minutos_inicio_permitidos = minutos_inicio_permitidos
        self.calendario = CalendarioRecurso(id_nodo)

    def acepta_franja(self, franja: FranjaHoraria) -> bool:
        if franja.duracion_min not in self.duraciones_permitidas:
            return False
        if franja.fecha_inicio.minute not in self.minutos_inicio_permitidos:
            return False
        if not self.validador_horario.es_valido(franja.fecha_inicio.time()):
            return False
        return True

    def validar_franja(self, franja: FranjaHoraria) -> None:
        if franja.duracion_min not in self.duraciones_permitidas:
            raise ReglaDominioError(
                f"El recurso '{self.nombre}' ({self.tipo_recurso}) no permite bloques de {franja.duracion_min} min."
            )
        if franja.fecha_inicio.minute not in self.minutos_inicio_permitidos:
            raise ReglaDominioError(
                f"El recurso '{self.nombre}' ({self.tipo_recurso}) no permite iniciar en :{franja.fecha_inicio.minute:02d}."
            )
        if not self.validador_horario.es_valido(franja.fecha_inicio.time()):
            raise ReglaDominioError(f"Horario no permitido en {self.sede}.")

    def buscar_disponibles(self, franja: FranjaHoraria) -> list["RecursoReservable"]:
        if self.acepta_franja(franja) and self.calendario.esta_disponible(franja):
            return [self]
        return []


class CanchaDivisible(NodoEspacio):
    """Cancha principal divisible en dos mitades (reserva por mitad o completa todo-o-nada)."""

    def __init__(
        self,
        id_nodo: str,
        nombre: str,
        sede: str,
        validador_horario: ValidadorHorario,
    ):
        super().__init__(id_nodo, nombre)
        self.sede = sede
        self.validador_horario = validador_horario
        self.mitad_a = RecursoReservable(
            f"{id_nodo}-A",
            f"{nombre} (Mitad A)",
            "CANCHA_MITAD",
            sede,
            validador_horario,
            duraciones_permitidas=(60,),
            minutos_inicio_permitidos=(0,),
        )
        self.mitad_b = RecursoReservable(
            f"{id_nodo}-B",
            f"{nombre} (Mitad B)",
            "CANCHA_MITAD",
            sede,
            validador_horario,
            duraciones_permitidas=(60,),
            minutos_inicio_permitidos=(0,),
        )

    def buscar_disponibles(self, franja: FranjaHoraria) -> list[RecursoReservable]:
        disponibles: list[RecursoReservable] = []
        disponibles.extend(self.mitad_a.buscar_disponibles(franja))
        disponibles.extend(self.mitad_b.buscar_disponibles(franja))
        return disponibles

    def esta_disponible_completa(self, franja: FranjaHoraria) -> bool:
        return (
            self.mitad_a.acepta_franja(franja)
            and self.mitad_b.acepta_franja(franja)
            and self.mitad_a.calendario.esta_disponible(franja)
            and self.mitad_b.calendario.esta_disponible(franja)
        )

    def reservar_completa(
        self,
        solicitante: Solicitante,
        franja: FranjaHoraria,
        fabrica: FabricaReserva,
        equipo: str = None,
        notas: str = None,
    ) -> tuple[Reserva, Reserva]:
        self.mitad_a.validar_franja(franja)
        self.mitad_b.validar_franja(franja)

        reserva_a = fabrica.crear_reserva(
            self.mitad_a.id_nodo, self.sede, solicitante, franja, equipo=equipo, notas=notas
        )
        reserva_b = fabrica.crear_reserva(
            self.mitad_b.id_nodo, self.sede, solicitante, franja, equipo=equipo, notas=notas
        )

        # Adquisición ordenada de locks para garantizar todo-o-nada sin deadlocks
        with self.mitad_a.calendario.lock:
            with self.mitad_b.calendario.lock:
                self.mitad_a.calendario.validar_agregar(reserva_a)
                self.mitad_b.calendario.validar_agregar(reserva_b)
                self.mitad_a.calendario.confirmar_sin_validar(reserva_a)
                self.mitad_b.calendario.confirmar_sin_validar(reserva_b)

        return reserva_a, reserva_b
