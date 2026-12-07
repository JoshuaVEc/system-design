from dominio.entidades import (
    Estudiante,
    FabricaReservaCapitan,
    FabricaReservaEstudiante,
    Reserva,
    Solicitante,
)
from dominio.espacios import RecursoReservable
from dominio.lista_espera import ListaEspera, OfertaListaEspera
from dominio.value_objects import FranjaHoraria, ReglaDominioError
from casos_de_uso.puertos import PuertoNotificador, PuertoReloj, PuertoRepositorioReservas


class UnirseListaEspera:
    def __init__(self, lista_espera: ListaEspera, reloj: PuertoReloj):
        self.lista_espera = lista_espera
        self.reloj = reloj

    def ejecutar(
        self,
        recurso: RecursoReservable,
        franja: FranjaHoraria,
        solicitante: Solicitante,
    ) -> None:
        if solicitante.esta_suspendido(self.reloj.ahora()):
            raise ReglaDominioError("Rechazo: Solicitante suspendido.")
        if recurso.calendario.esta_disponible(franja):
            raise ReglaDominioError(
                f"El recurso '{recurso.nombre}' está libre en {franja}; puedes reservar directamente."
            )
        self.lista_espera.unirse(recurso.id_nodo, recurso.sede, franja, solicitante)


class AceptarOfertaListaEspera:
    def __init__(
        self,
        lista_espera: ListaEspera,
        repositorio: PuertoRepositorioReservas,
        reloj: PuertoReloj,
        notificador: PuertoNotificador,
    ):
        self.lista_espera = lista_espera
        self.repositorio = repositorio
        self.reloj = reloj
        self.notificador = notificador

    def ejecutar(self, id_oferta: str, recurso: RecursoReservable) -> Reserva:
        self.lista_espera.procesar_expiraciones()
        oferta = self.lista_espera.marcar_oferta_aceptada(id_oferta)

        fabrica = (
            FabricaReservaEstudiante()
            if isinstance(oferta.solicitante, Estudiante)
            else FabricaReservaCapitan()
        )
        reserva = fabrica.crear_reserva(
            recurso.id_nodo,
            recurso.sede,
            oferta.solicitante,
            oferta.franja,
        )
        recurso.calendario.agregar_reserva(reserva)
        self.repositorio.guardar(reserva)
        self.notificador.notificar(
            recurso.sede,
            oferta.solicitante.nombre,
            f"Oferta {id_oferta} aceptada. Reserva confirmada en {recurso.nombre} ({oferta.franja}).",
        )
        return reserva


class VerificarExpiracionesOfertas:
    def __init__(self, lista_espera: ListaEspera):
        self.lista_espera = lista_espera

    def ejecutar(self) -> list[OfertaListaEspera]:
        return self.lista_espera.procesar_expiraciones()
