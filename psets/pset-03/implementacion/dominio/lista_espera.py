import uuid
from datetime import datetime, timedelta
from typing import Callable, Optional
from dominio.entidades import ConfiguracionGlobal, Reserva, Solicitante
from dominio.eventos import ObservadorCalendario
from dominio.value_objects import FranjaHoraria, ReglaDominioError


class OfertaListaEspera:
    """Entidad con máquina de estados para una oferta de lista de espera (plazo 15 min)."""

    ESTADOS_TERMINALES = ("ACEPTADA", "EXPIRADA", "CANCELADA_POR_OCUPACION")

    def __init__(
        self,
        recurso_id: str,
        sede: str,
        franja: FranjaHoraria,
        solicitante: Solicitante,
        fecha_creacion: datetime,
        plazo_minutos: int = 15,
    ):
        self.id_oferta = str(uuid.uuid4())[:8]
        self.recurso_id = recurso_id
        self.sede = sede
        self.franja = franja
        self.solicitante = solicitante
        self.fecha_creacion = fecha_creacion
        self.fecha_expiracion = fecha_creacion + timedelta(minutes=plazo_minutos)
        self.estado = "PENDIENTE"

    def es_terminal(self) -> bool:
        return self.estado in self.ESTADOS_TERMINALES

    def esta_vigente(self, ahora: datetime) -> bool:
        return self.estado == "PENDIENTE" and ahora <= self.fecha_expiracion

    def aceptar(self, ahora: datetime) -> None:
        if self.es_terminal():
            raise ReglaDominioError(
                f"La oferta '{self.id_oferta}' ya está en estado terminal ({self.estado})."
            )
        if ahora > self.fecha_expiracion:
            self.estado = "EXPIRADA"
            raise ReglaDominioError(
                f"La oferta '{self.id_oferta}' expiró a las {self.fecha_expiracion.strftime('%H:%M')}."
            )
        self.estado = "ACEPTADA"

    def expirar_si_vencio(self, ahora: datetime) -> bool:
        if self.estado == "PENDIENTE" and ahora > self.fecha_expiracion:
            self.estado = "EXPIRADA"
            return True
        return False

    def cancelar_por_ocupacion(self) -> None:
        if self.es_terminal():
            return
        self.estado = "CANCELADA_POR_OCUPACION"


class ListaEspera(ObservadorCalendario):
    """Observador de eventos del calendario que gestiona colas FIFO y ofertas con plazo."""

    def __init__(
        self,
        obtener_ahora: Callable[[], datetime],
        al_notificar: Optional[Callable[[str, Solicitante, str], None]] = None,
    ):
        self._obtener_ahora = obtener_ahora
        self._al_notificar = al_notificar
        self._colas: dict[tuple[str, FranjaHoraria], list[tuple[str, Solicitante]]] = {}
        self._ofertas_activas: dict[tuple[str, FranjaHoraria], OfertaListaEspera] = {}
        self._ofertas_por_id: dict[str, OfertaListaEspera] = {}

    def _notificar(self, sede: str, solicitante: Solicitante, mensaje: str) -> None:
        if self._al_notificar is not None:
            self._al_notificar(sede, solicitante.nombre, mensaje)

    def unirse(self, recurso_id: str, sede: str, franja: FranjaHoraria, solicitante: Solicitante) -> None:
        clave = (recurso_id, franja)
        cola = self._colas.setdefault(clave, [])
        if any(s.id_solicitante == solicitante.id_solicitante for _, s in cola):
            raise ReglaDominioError(
                f"{solicitante.nombre} ya se encuentra en la lista de espera para {recurso_id} en {franja}."
            )
        cola.append((sede, solicitante))

    def obtener_oferta_por_id(self, id_oferta: str) -> OfertaListaEspera:
        if id_oferta not in self._ofertas_por_id:
            raise ReglaDominioError(f"Oferta '{id_oferta}' no encontrada.")
        return self._ofertas_por_id[id_oferta]

    def obtener_oferta_activa(self, recurso_id: str, franja: FranjaHoraria) -> Optional[OfertaListaEspera]:
        return self._ofertas_activas.get((recurso_id, franja))

    def _ofrecer_siguiente(self, clave: tuple[str, FranjaHoraria]) -> Optional[OfertaListaEspera]:
        cola = self._colas.get(clave, [])
        if not cola:
            self._ofertas_activas.pop(clave, None)
            return None

        recurso_id, franja = clave
        sede, siguiente = cola.pop(0)
        plazo = ConfiguracionGlobal().minutos_oferta_lista_espera
        oferta = OfertaListaEspera(
            recurso_id=recurso_id,
            sede=sede,
            franja=franja,
            solicitante=siguiente,
            fecha_creacion=self._obtener_ahora(),
            plazo_minutos=plazo,
        )
        self._ofertas_activas[clave] = oferta
        self._ofertas_por_id[oferta.id_oferta] = oferta
        self._notificar(
            sede,
            siguiente,
            f"Franja liberada en {recurso_id} ({franja}). Tienes {plazo} minutos para aceptar la oferta {oferta.id_oferta}.",
        )
        return oferta

    def procesar_expiraciones(self) -> list[OfertaListaEspera]:
        ahora = self._obtener_ahora()
        nuevas_ofertas: list[OfertaListaEspera] = []
        for clave, oferta in list(self._ofertas_activas.items()):
            if oferta.expirar_si_vencio(ahora):
                nueva = self._ofrecer_siguiente(clave)
                if nueva is not None:
                    nuevas_ofertas.append(nueva)
        return nuevas_ofertas

    def marcar_oferta_aceptada(self, id_oferta: str) -> OfertaListaEspera:
        oferta = self.obtener_oferta_por_id(id_oferta)
        ahora = self._obtener_ahora()
        oferta.aceptar(ahora)
        return oferta

    def al_ocurrir_evento(
        self,
        evento: str,
        recurso_id: str,
        franja: FranjaHoraria,
        reserva: Reserva = None,
    ) -> None:
        clave = (recurso_id, franja)
        if evento == "liberada":
            if clave not in self._ofertas_activas or self._ofertas_activas[clave].es_terminal():
                self._ofrecer_siguiente(clave)
        elif evento == "ocupada":
            oferta = self._ofertas_activas.get(clave)
            if oferta is None:
                return
            # Si la reserva fue hecha por quien aceptó la oferta, NO enviar aviso de "ya no está disponible"
            if (
                oferta.estado == "ACEPTADA"
                and reserva is not None
                and reserva.solicitante.id_solicitante == oferta.solicitante.id_solicitante
            ):
                self._ofertas_activas.pop(clave, None)
                return
            if oferta.estado == "PENDIENTE":
                oferta.cancelar_por_ocupacion()
                self._ofertas_activas.pop(clave, None)
                self._notificar(
                    oferta.sede,
                    oferta.solicitante,
                    f"La oferta {oferta.id_oferta} para {recurso_id} ({franja}) ya no está disponible.",
                )
