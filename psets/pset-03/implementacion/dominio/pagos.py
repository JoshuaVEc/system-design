import uuid
from typing import Optional
from dominio.entidades import Estudiante, Solicitante
from dominio.value_objects import Dinero, ReglaDominioError


class Garantia:
    """Agregado del contexto de Pagos. Almacena id_reserva, nunca la entidad Reserva."""

    ESTADOS_TERMINALES = ("REEMBOLSADA", "RETENIDA")

    def __init__(
        self,
        id_reserva: str,
        titular_id: str,
        monto: Dinero,
        id_transaccion_pasarela: str,
        id_garantia: str = None,
    ):
        if not id_reserva:
            raise ReglaDominioError("La garantía requiere un identificador de reserva.")
        if monto.monto_centavos <= 0:
            raise ReglaDominioError("El monto de una garantía debe ser mayor a cero.")
        self.id_garantia = id_garantia or f"gar-{str(uuid.uuid4())[:8]}"
        self.id_reserva = id_reserva
        self.titular_id = titular_id
        self.monto = monto
        self.id_transaccion_pasarela = id_transaccion_pasarela
        self.estado = "COBRADA"

    def reembolsar(self) -> None:
        if self.estado in self.ESTADOS_TERMINALES:
            raise ReglaDominioError(
                f"La garantía '{self.id_garantia}' ya está en estado terminal ({self.estado})."
            )
        self.estado = "REEMBOLSADA"

    def retener(self) -> None:
        if self.estado in self.ESTADOS_TERMINALES:
            raise ReglaDominioError(
                f"La garantía '{self.id_garantia}' ya está en estado terminal ({self.estado})."
            )
        self.estado = "RETENIDA"

    def __str__(self) -> str:
        return (
            f"Garantia(id={self.id_garantia}, id_reserva={self.id_reserva}, "
            f"monto={self.monto}, estado={self.estado})"
        )


class PoliticaGarantia:
    """Determina cuándo una reserva requiere garantía de 5 USD."""

    MONTO_GARANTIA_CANCHA = Dinero.desde_dolares(5.0, "USD")
    TIPOS_CON_GARANTIA = ("CANCHA", "CANCHA_MITAD")

    @classmethod
    def monto_requerido(cls, solicitante: Solicitante, tipo_recurso: str) -> Optional[Dinero]:
        if isinstance(solicitante, Estudiante) and tipo_recurso in cls.TIPOS_CON_GARANTIA:
            return cls.MONTO_GARANTIA_CANCHA
        return None
