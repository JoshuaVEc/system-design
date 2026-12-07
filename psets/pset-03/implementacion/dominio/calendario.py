import threading
from datetime import datetime
from dominio.entidades import ConfiguracionGlobal, PoliticaCancelacion, Reserva
from dominio.eventos import ObservadorCalendario
from dominio.value_objects import FranjaHoraria, ReglaDominioError


class CalendarioRecurso:
    """Agregado raíz que protege las invariantes de reserva de un recurso."""

    def __init__(self, recurso_id: str):
        self.recurso_id = recurso_id
        self._reservas: list[Reserva] = []
        self._observadores: dict[str, list[ObservadorCalendario]] = {
            "ocupada": [],
            "liberada": [],
        }
        self._lock = threading.RLock()

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def suscribir(self, evento: str, observador: ObservadorCalendario) -> None:
        if evento not in self._observadores:
            raise ReglaDominioError(f"Evento de calendario desconocido: {evento}")
        if observador not in self._observadores[evento]:
            self._observadores[evento].append(observador)

    def _emitir(self, evento: str, franja: FranjaHoraria, reserva: Reserva) -> None:
        for observador in list(self._observadores[evento]):
            observador.al_ocurrir_evento(evento, self.recurso_id, franja, reserva)

    def obtener_reservas(self) -> tuple[Reserva, ...]:
        with self._lock:
            return tuple(self._reservas)

    def esta_disponible(self, franja: FranjaHoraria) -> bool:
        with self._lock:
            return not any(
                r.estado == "activa" and r.franja.se_solapa_con(franja)
                for r in self._reservas
            )

    def contar_reservas_dia(self, solicitante_id: str, fecha: datetime) -> int:
        with self._lock:
            return sum(
                1
                for r in self._reservas
                if r.estado == "activa"
                and r.solicitante.id_solicitante == solicitante_id
                and r.franja.mismo_dia(fecha)
            )

    def validar_agregar(self, reserva: Reserva) -> None:
        with self._lock:
            if not self.esta_disponible(reserva.franja):
                raise ReglaDominioError(
                    f"Conflicto: el recurso '{self.recurso_id}' ya está ocupado en {reserva.franja}."
                )
            limite = ConfiguracionGlobal().max_reservas_dia_por_recurso
            actuales = self.contar_reservas_dia(
                reserva.solicitante.id_solicitante,
                reserva.franja.fecha_inicio,
            )
            if actuales >= limite:
                raise ReglaDominioError(
                    f"Límite excedido: {reserva.solicitante.nombre} ya tiene {actuales} "
                    f"reservas activas en '{self.recurso_id}' el {reserva.franja.fecha_inicio.date()}."
                )

    def confirmar_sin_validar(self, reserva: Reserva) -> Reserva:
        """Registra una reserva previamente validada y emite el evento después de mutar."""
        with self._lock:
            self._reservas.append(reserva)
        self._emitir("ocupada", reserva.franja, reserva)
        return reserva

    def agregar_reserva(self, reserva: Reserva) -> Reserva:
        with self._lock:
            self.validar_agregar(reserva)
            self._reservas.append(reserva)
        # Emitir siempre después de cambiar el estado
        self._emitir("ocupada", reserva.franja, reserva)
        return reserva

    def cancelar_reserva(
        self,
        reserva_id: str,
        hora_actual: datetime,
        politica_override: PoliticaCancelacion = None,
    ) -> str:
        reserva_objetivo = None
        with self._lock:
            for r in self._reservas:
                if r.id_reserva == reserva_id:
                    reserva_objetivo = r
                    break
            if reserva_objetivo is None:
                raise ReglaDominioError(
                    f"No existe la reserva '{reserva_id}' en el recurso '{self.recurso_id}'."
                )
            if reserva_objetivo.estado != "activa":
                raise ReglaDominioError(
                    f"La reserva '{reserva_id}' ya no está activa (estado={reserva_objetivo.estado})."
                )
            if politica_override is not None:
                reserva_objetivo.politica_cancelacion = politica_override
            nuevo_estado = reserva_objetivo.procesar_cancelacion(hora_actual)

        # Emitir siempre después de cambiar el estado
        self._emitir("liberada", reserva_objetivo.franja, reserva_objetivo)
        return nuevo_estado
