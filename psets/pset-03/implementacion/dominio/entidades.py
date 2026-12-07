import copy
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, time, timedelta
from dominio.value_objects import FranjaHoraria


class ConfiguracionGlobal:
    _instancia = None

    def __new__(cls):
        if cls._instancia is None:
            cls._instancia = super(ConfiguracionGlobal, cls).__new__(cls)
            cls._instancia.limite_no_shows = 3
            cls._instancia.dias_suspension = 7
            cls._instancia.horas_cancelacion_estudiante = 2
            cls._instancia.horas_cancelacion_capitan = 24
            cls._instancia.hora_limite_prioridad = time(18, 0)
            cls._instancia.max_reservas_dia_por_recurso = 2
            cls._instancia.minutos_oferta_lista_espera = 15
        return cls._instancia


class ReglaPrioridad(ABC):
    @abstractmethod
    def tiene_prioridad(self, hora_reserva: time) -> bool:
        pass


class PrioridadAntesDeLas6(ReglaPrioridad):
    def tiene_prioridad(self, hora_reserva: time) -> bool:
        return hora_reserva < ConfiguracionGlobal().hora_limite_prioridad


class SinPrioridad(ReglaPrioridad):
    def tiene_prioridad(self, hora_reserva: time) -> bool:
        return False


class PoliticaCancelacion(ABC):
    @abstractmethod
    def determinar_penalidad(self, reserva: "Reserva", hora_actual: datetime) -> str:
        pass


class CancelacionEstudiante(PoliticaCancelacion):
    def determinar_penalidad(self, reserva: "Reserva", hora_actual: datetime) -> str:
        config = ConfiguracionGlobal()
        diferencia = reserva.franja.fecha_inicio - hora_actual
        if diferencia.total_seconds() < config.horas_cancelacion_estudiante * 3600:
            return "no-show"
        return "cancelada"


class CancelacionCapitan(PoliticaCancelacion):
    def determinar_penalidad(self, reserva: "Reserva", hora_actual: datetime) -> str:
        config = ConfiguracionGlobal()
        diferencia = reserva.franja.fecha_inicio - hora_actual
        if diferencia.total_seconds() < config.horas_cancelacion_capitan * 3600:
            return "no-show"
        return "cancelada"


class CancelacionAdministrativa(PoliticaCancelacion):
    def determinar_penalidad(self, reserva: "Reserva", hora_actual: datetime) -> str:
        return "anulada"


class Solicitante:
    def __init__(self, nombre: str, regla_prioridad: ReglaPrioridad, id_solicitante: str = None):
        self.id_solicitante = id_solicitante or nombre
        self.nombre = nombre
        self.regla_prioridad = regla_prioridad
        self.no_shows_mes_actual = 0
        self.ultimo_mes_no_show = None
        self.fecha_fin_suspension = None

    def _sincronizar_mes_no_shows(self, fecha_actual: datetime):
        mes_actual = (fecha_actual.year, fecha_actual.month)
        if self.ultimo_mes_no_show != mes_actual:
            self.no_shows_mes_actual = 0
            self.ultimo_mes_no_show = mes_actual

    def verificar_prioridad(self, hora_reserva: time) -> bool:
        return self.regla_prioridad.tiene_prioridad(hora_reserva)

    def esta_suspendido(self, fecha_actual: datetime) -> bool:
        self._sincronizar_mes_no_shows(fecha_actual)
        if self.fecha_fin_suspension and fecha_actual < self.fecha_fin_suspension:
            return True
        return False

    def registrar_no_show(self, fecha_actual: datetime):
        config = ConfiguracionGlobal()
        self._sincronizar_mes_no_shows(fecha_actual)
        self.no_shows_mes_actual += 1
        if self.no_shows_mes_actual >= config.limite_no_shows:
            self.fecha_fin_suspension = fecha_actual + timedelta(days=config.dias_suspension)


class Estudiante(Solicitante):
    def __init__(self, nombre: str, id_solicitante: str = None):
        super().__init__(nombre, SinPrioridad(), id_solicitante=id_solicitante)


class CapitanEquipo(Solicitante):
    def __init__(self, nombre: str, id_solicitante: str = None):
        super().__init__(nombre, PrioridadAntesDeLas6(), id_solicitante=id_solicitante)


class ValidadorHorario(ABC):
    @abstractmethod
    def es_valido(self, hora: time) -> bool:
        pass


class ValidadorNorte(ValidadorHorario):
    def es_valido(self, hora: time) -> bool:
        return time(6, 0) <= hora <= time(22, 0)


class ValidadorSur(ValidadorHorario):
    def es_valido(self, hora: time) -> bool:
        return time(7, 0) <= hora <= time(23, 0)


class Reserva:
    def __init__(
        self,
        recurso_id: str,
        sede: str,
        solicitante: Solicitante,
        franja: FranjaHoraria,
        politica: PoliticaCancelacion,
        equipo: str = None,
        notas: str = None,
        id_reserva: str = None,
    ):
        self.id_reserva = id_reserva or str(uuid.uuid4())[:8]
        self.recurso_id = recurso_id
        self.sede = sede
        self.solicitante = solicitante
        self.franja = franja
        self.politica_cancelacion = politica
        self.equipo = equipo
        self.notas = notas
        self.estado = "activa"

    @property
    def fecha_hora_inicio(self) -> datetime:
        return self.franja.fecha_inicio

    def procesar_cancelacion(self, hora_actual: datetime) -> str:
        nuevo_estado = self.politica_cancelacion.determinar_penalidad(self, hora_actual)
        self.estado = nuevo_estado
        if nuevo_estado == "no-show":
            self.solicitante.registrar_no_show(hora_actual)
        return self.estado

    def __str__(self) -> str:
        extras = ""
        if self.equipo:
            extras += f", equipo={self.equipo}"
        if self.notas:
            extras += f", notas={self.notas}"
        return (
            f"Reserva(id={self.id_reserva}, recurso={self.recurso_id}, "
            f"solicitante={self.solicitante.nombre}, franja={self.franja}, "
            f"estado={self.estado}{extras})"
        )

    def __repr__(self) -> str:
        return self.__str__()


class FabricaReserva(ABC):
    @abstractmethod
    def crear_reserva(
        self,
        recurso_id: str,
        sede: str,
        solicitante: Solicitante,
        franja: FranjaHoraria,
        equipo: str = None,
        notas: str = None,
    ) -> Reserva:
        pass


class FabricaReservaEstudiante(FabricaReserva):
    def crear_reserva(
        self,
        recurso_id: str,
        sede: str,
        solicitante: Solicitante,
        franja: FranjaHoraria,
        equipo: str = None,
        notas: str = None,
    ) -> Reserva:
        return Reserva(
            recurso_id,
            sede,
            solicitante,
            franja,
            CancelacionEstudiante(),
            equipo=equipo,
            notas=notas,
        )


class FabricaReservaCapitan(FabricaReserva):
    def crear_reserva(
        self,
        recurso_id: str,
        sede: str,
        solicitante: Solicitante,
        franja: FranjaHoraria,
        equipo: str = None,
        notas: str = None,
    ) -> Reserva:
        return Reserva(
            recurso_id,
            sede,
            solicitante,
            franja,
            CancelacionCapitan(),
            equipo=equipo,
            notas=notas,
        )


class ReservaRecurrenteBuilder:
    def __init__(self, solicitante: Solicitante, recurso, fecha_hora_inicio: datetime, duracion_min: int = 60):
        self.solicitante = solicitante
        self.recurso = recurso
        self.fecha_hora_inicio = fecha_hora_inicio
        self.duracion_min = duracion_min
        self.semanas = 2
        self.equipo = None
        self.notas = None

    def con_semanas(self, numero: int):
        if 2 <= numero <= 8:
            self.semanas = numero
        return self

    def con_equipo(self, equipo: str):
        self.equipo = equipo
        return self

    def con_notas(self, notas: str):
        self.notas = notas
        return self

    def build_fechas(self) -> list:
        return [self.fecha_hora_inicio + timedelta(weeks=i) for i in range(self.semanas)]

    def build(self, fabrica: FabricaReserva) -> list:
        return [
            fabrica.crear_reserva(
                self.recurso.id_nodo,
                self.recurso.sede,
                self.solicitante,
                FranjaHoraria(fecha, self.duracion_min),
                equipo=self.equipo,
                notas=self.notas,
            )
            for fecha in self.build_fechas()
        ]


class Bloqueo:
    def __init__(self, motivo: str, equipo_montaje: str):
        self.motivo = motivo
        self.equipo_montaje = equipo_montaje
        self.recurso = None
        self.franja = None

    def clonar(self):
        return copy.deepcopy(self)
