from dominio.entidades import Bloqueo, CancelacionAdministrativa, PoliticaCancelacion
from dominio.espacios import RecursoReservable
from dominio.value_objects import FranjaHoraria
from casos_de_uso.puertos import (
    PuertoColaEventos,
    PuertoNotificador,
    PuertoReloj,
    PuertoRepositorioReservas,
)


class CancelarReserva:
    """Caso de uso para cancelar reservas o aplicar bloqueos administrativos."""

    def __init__(
        self,
        repositorio: PuertoRepositorioReservas,
        reloj: PuertoReloj,
        notificador: PuertoNotificador,
        cola_eventos: PuertoColaEventos = None,
    ):
        self.repositorio = repositorio
        self.reloj = reloj
        self.notificador = notificador
        self.cola_eventos = cola_eventos

    def ejecutar(
        self,
        recurso: RecursoReservable,
        reserva_id: str,
        politica_override: PoliticaCancelacion = None,
    ) -> str:
        ahora = self.reloj.ahora()
        estado = recurso.calendario.cancelar_reserva(
            reserva_id, ahora, politica_override=politica_override
        )
        reserva = self.repositorio.obtener_por_id(reserva_id)
        if reserva is not None:
            self.repositorio.actualizar(reserva)
        if self.cola_eventos is not None:
            self.cola_eventos.publicar(
                "reservas.canceladas",
                {"id_reserva": reserva_id, "resultado": estado},
            )
        return estado

    def bloquear_recursos(
        self,
        plantilla: Bloqueo,
        destinos: list[tuple[RecursoReservable, FranjaHoraria]],
    ) -> list[Bloqueo]:
        ahora = self.reloj.ahora()
        creados: list[Bloqueo] = []
        for recurso, franja in destinos:
            clon = plantilla.clonar()
            clon.recurso = recurso
            clon.franja = franja
            creados.append(clon)

            afectadas = [
                r
                for r in recurso.calendario.obtener_reservas()
                if r.estado == "activa" and r.franja.se_solapa_con(franja)
            ]
            for r in afectadas:
                estado_anulacion = recurso.calendario.cancelar_reserva(
                    r.id_reserva, ahora, politica_override=CancelacionAdministrativa()
                )
                self.repositorio.actualizar(r)
                if self.cola_eventos is not None:
                    self.cola_eventos.publicar(
                        "reservas.canceladas",
                        {"id_reserva": r.id_reserva, "resultado": estado_anulacion},
                    )
                self.notificador.notificar(
                    recurso.sede,
                    r.solicitante.nombre,
                    f"Reserva anulada por bloqueo administrativo: {clon.motivo}.",
                )
        return creados
