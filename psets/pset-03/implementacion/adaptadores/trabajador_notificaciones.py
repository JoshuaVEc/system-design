from adaptadores.cola_memoria import ColaMensajesMemoria
from casos_de_uso.puertos import PuertoNotificador


class ProveedorMensajesSimulado:
    """Simula proveedores externos de Correo (Norte) y SMS (Sur) con fallos controlables."""

    def __init__(self):
        self.campus_sur_caido = False
        self.fallo_permanente_destinatarios: set[str] = set()
        self.enviados: list[tuple[str, str, str]] = []

    def enviar(self, sede: str, destinatario: str, mensaje: str) -> None:
        if destinatario in self.fallo_permanente_destinatarios:
            raise RuntimeError(f"Error permanente entregando a {destinatario}")
        if sede == "Campus Sur" and self.campus_sur_caido:
            raise RuntimeError("Proveedor SMS de Campus Sur caído (503)")

        canal = "[Correo Institucional]" if sede == "Campus Norte" else "[SMS]"
        texto = f"{canal} ({destinatario}) {mensaje}"
        self.enviados.append((sede, destinatario, texto))
        print(texto)


class NotificadorEncolado(PuertoNotificador):
    """Adaptador de notificación que encola avisos sin bloquear la confirmación."""

    TOPICO = "notificaciones.pendientes"

    def __init__(self, cola: ColaMensajesMemoria):
        self.cola = cola
        self.historial: list[tuple[str, str, str]] = []

    def notificar(self, sede: str, destinatario: str, mensaje: str) -> None:
        self.historial.append((sede, destinatario, mensaje))
        self.cola.publicar(
            self.TOPICO,
            {
                "sede": sede,
                "destinatario": destinatario,
                "mensaje": mensaje,
                "intentos": 0,
            },
        )


class TrabajadorNotificaciones:
    """Worker que procesa notificaciones con hasta 3 intentos antes de enviar a DLQ."""

    TOPICO_PENDIENTES = "notificaciones.pendientes"
    TOPICO_DLQ = "notificaciones.dlq"

    def __init__(self, cola: ColaMensajesMemoria, proveedor: ProveedorMensajesSimulado, max_intentos: int = 3):
        self.cola = cola
        self.proveedor = proveedor
        self.max_intentos = max_intentos
        self.confirmados = 0
        self.dlq: list[dict] = []

    def procesar_una_ronda(self) -> int:
        lote = []
        with self.cola._lock:
            cola_actual = self.cola._topicos.get(self.TOPICO_PENDIENTES, [])
            while cola_actual:
                lote.append(cola_actual.pop(0))

        procesados = 0
        for msg in lote:
            msg["intentos"] += 1
            try:
                self.proveedor.enviar(msg["sede"], msg["destinatario"], msg["mensaje"])
                self.confirmados += 1
            except RuntimeError:
                if msg["intentos"] >= self.max_intentos:
                    self.cola.publicar(self.TOPICO_DLQ, msg)
                    self.dlq.append(dict(msg))
                else:
                    self.cola.publicar(self.TOPICO_PENDIENTES, msg)
            procesados += 1
        return procesados
