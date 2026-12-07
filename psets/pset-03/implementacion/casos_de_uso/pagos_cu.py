from typing import Optional
from dominio.pagos import Garantia
from dominio.value_objects import Dinero
from casos_de_uso.puertos import PuertoPasarelaPagos, PuertoRepositorioGarantias


class CobrarGarantiaReserva:
    """Caso de uso del contexto de Pagos para cobrar una garantía de forma idempotente."""

    def __init__(
        self,
        pasarela: PuertoPasarelaPagos,
        repositorio_garantias: PuertoRepositorioGarantias,
    ):
        self.pasarela = pasarela
        self.repositorio_garantias = repositorio_garantias

    def ejecutar(
        self,
        id_reserva: str,
        titular_id: str,
        monto: Dinero,
        idempotency_key: str,
    ) -> Garantia:
        respuesta = self.pasarela.cobrar(idempotency_key, titular_id, monto)
        existente = self.repositorio_garantias.obtener_por_reserva(id_reserva)
        if existente is not None:
            return existente

        garantia = Garantia(
            id_reserva=id_reserva,
            titular_id=titular_id,
            monto=monto,
            id_transaccion_pasarela=respuesta["id_transaccion"],
        )
        self.repositorio_garantias.guardar(garantia)
        return garantia


class ProcesarResultadoCancelacionPagos:
    """Consumidor de cola en Pagos: reembolsa o retiene la garantía según el resultado."""

    def __init__(
        self,
        pasarela: PuertoPasarelaPagos,
        repositorio_garantias: PuertoRepositorioGarantias,
    ):
        self.pasarela = pasarela
        self.repositorio_garantias = repositorio_garantias

    def ejecutar(self, evento: dict) -> Optional[Garantia]:
        id_reserva = evento["id_reserva"]
        resultado = evento["resultado"]
        garantia = self.repositorio_garantias.obtener_por_reserva(id_reserva)
        if garantia is None:
            return None

        if resultado in ("cancelada", "anulada"):
            self.pasarela.reembolsar(garantia.id_transaccion_pasarela, garantia.monto)
            garantia.reembolsar()
            self.repositorio_garantias.actualizar(garantia)
        elif resultado == "no-show":
            garantia.retener()
            self.repositorio_garantias.actualizar(garantia)
        return garantia
