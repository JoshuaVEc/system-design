from dominio.entidades import (
    Estudiante,
    FabricaReserva,
    FabricaReservaCapitan,
    FabricaReservaEstudiante,
    Reserva,
    ReservaRecurrenteBuilder,
    Solicitante,
)
from dominio.espacios import CanchaDivisible, RecursoReservable
from dominio.pagos import PoliticaGarantia
from dominio.value_objects import FranjaHoraria, ReglaDominioError
from casos_de_uso.puertos import PuertoNotificador, PuertoReloj, PuertoRepositorioReservas


class ReservarEspacio:
    """Caso de uso para reservar recursos individuales, canchas divisibles y recurrentes."""

    def __init__(
        self,
        repositorio: PuertoRepositorioReservas,
        reloj: PuertoReloj,
        notificador: PuertoNotificador,
        cobrar_garantia_cu=None,
    ):
        self.repositorio = repositorio
        self.reloj = reloj
        self.notificador = notificador
        self.cobrar_garantia_cu = cobrar_garantia_cu

    def _get_fabrica(self, solicitante: Solicitante) -> FabricaReserva:
        if isinstance(solicitante, Estudiante):
            return FabricaReservaEstudiante()
        return FabricaReservaCapitan()

    def ejecutar(
        self,
        solicitante: Solicitante,
        recurso: RecursoReservable,
        franja: FranjaHoraria,
        equipo: str = None,
        notas: str = None,
        idempotency_key: str = None,
    ) -> Reserva:
        ahora = self.reloj.ahora()
        if solicitante.esta_suspendido(ahora):
            raise ReglaDominioError("Rechazo: Solicitante suspendido.")

        recurso.validar_franja(franja)
        fabrica = self._get_fabrica(solicitante)
        reserva = fabrica.crear_reserva(
            recurso.id_nodo,
            recurso.sede,
            solicitante,
            franja,
            equipo=equipo,
            notas=notas,
        )

        monto_garantia = PoliticaGarantia.monto_requerido(solicitante, recurso.tipo_recurso)
        with recurso.calendario.lock:
            recurso.calendario.validar_agregar(reserva)
            if monto_garantia is not None and self.cobrar_garantia_cu is not None:
                clave = idempotency_key or f"gar-{reserva.id_reserva}"
                self.cobrar_garantia_cu.ejecutar(
                    id_reserva=reserva.id_reserva,
                    titular_id=solicitante.id_solicitante,
                    monto=monto_garantia,
                    idempotency_key=clave,
                )
            recurso.calendario.confirmar_sin_validar(reserva)

        self.repositorio.guardar(reserva)
        self.notificador.notificar(
            recurso.sede,
            solicitante.nombre,
            f"Reserva confirmada en {recurso.nombre} ({franja}).",
        )
        return reserva

    def ejecutar_cancha_completa(
        self,
        solicitante: Solicitante,
        cancha: CanchaDivisible,
        franja: FranjaHoraria,
        equipo: str = None,
        notas: str = None,
    ) -> tuple[Reserva, Reserva]:
        ahora = self.reloj.ahora()
        if solicitante.esta_suspendido(ahora):
            raise ReglaDominioError("Rechazo: Solicitante suspendido.")

        fabrica = self._get_fabrica(solicitante)
        reserva_a, reserva_b = cancha.reservar_completa(
            solicitante, franja, fabrica, equipo=equipo, notas=notas
        )
        self.repositorio.guardar(reserva_a)
        self.repositorio.guardar(reserva_b)
        self.notificador.notificar(
            cancha.sede,
            solicitante.nombre,
            f"Reserva completa confirmada en {cancha.nombre} ({franja}).",
        )
        return reserva_a, reserva_b

    def ejecutar_recurrente(self, builder: ReservaRecurrenteBuilder) -> list[Reserva]:
        ahora = self.reloj.ahora()
        if builder.solicitante.esta_suspendido(ahora):
            raise ReglaDominioError("Rechazo: Solicitante suspendido.")

        fabrica = self._get_fabrica(builder.solicitante)
        candidatas = builder.build(fabrica)
        recurso = builder.recurso

        for reserva in candidatas:
            recurso.validar_franja(reserva.franja)

        with recurso.calendario.lock:
            for reserva in candidatas:
                recurso.calendario.validar_agregar(reserva)
            for reserva in candidatas:
                recurso.calendario.confirmar_sin_validar(reserva)
                self.repositorio.guardar(reserva)

        self.notificador.notificar(
            recurso.sede,
            builder.solicitante.nombre,
            f"Reserva recurrente confirmada en {recurso.nombre} ({len(candidatas)} semanas).",
        )
        return candidatas
