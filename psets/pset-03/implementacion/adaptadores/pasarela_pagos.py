import threading
import uuid
from dominio.value_objects import Dinero
from casos_de_uso.puertos import PuertoPasarelaPagos


class TimeoutRedSimulado(Exception):
    """Simula una respuesta perdida en la red después de que la pasarela procesó el cobro."""


class ConflictoIdempotenciaError(Exception):
    """Equivalente a HTTP 422: misma Idempotency-Key con un cuerpo/monto distinto."""


class PasarelaPagosSimulada(PuertoPasarelaPagos):
    """Adaptador de pasarela de pagos con soporte de idempotencia y fallos de red simulados."""

    def __init__(self):
        self._lock = threading.Lock()
        self._idempotencia: dict[str, tuple[tuple, dict]] = {}
        self.cargos_realizados: int = 0
        self.reembolsos_realizados: int = 0
        self.respuestas_perdidas_pendientes: int = 0

    def cobrar(self, idempotency_key: str, titular_id: str, monto: Dinero) -> dict:
        if not idempotency_key:
            raise ValueError("Idempotency-Key es obligatoria para cobrar en la pasarela.")

        firma_cuerpo = (titular_id, monto.monto_centavos, monto.moneda)
        with self._lock:
            if idempotency_key in self._idempotencia:
                firma_guardada, respuesta_guardada = self._idempotencia[idempotency_key]
                if firma_guardada != firma_cuerpo:
                    raise ConflictoIdempotenciaError(
                        f"422 Unprocessable Entity: Idempotency-Key '{idempotency_key}' "
                        "ya fue usada con otro monto o titular."
                    )
                respuesta = dict(respuesta_guardada)
            else:
                self.cargos_realizados += 1
                respuesta = {
                    "id_transaccion": f"tx-{str(uuid.uuid4())[:8]}",
                    "titular_id": titular_id,
                    "monto": str(monto),
                    "estado": "APROBADO",
                }
                self._idempotencia[idempotency_key] = (firma_cuerpo, respuesta)

            if self.respuestas_perdidas_pendientes > 0:
                self.respuestas_perdidas_pendientes -= 1
                raise TimeoutRedSimulado(
                    f"Respuesta perdida en la red para clave '{idempotency_key}' (cargo ya efectuado)."
                )
            return dict(respuesta)

    def reembolsar(self, id_transaccion: str, monto: Dinero) -> dict:
        with self._lock:
            self.reembolsos_realizados += 1
            return {
                "id_reembolso": f"ref-{str(uuid.uuid4())[:8]}",
                "id_transaccion": id_transaccion,
                "monto": str(monto),
                "estado": "REEMBOLSADO",
            }
