from casos_de_uso.puertos import PuertoNotificador


class NotificadorPorSede(PuertoNotificador):
    """Adaptador de notificaciones que enruta según la sede (Correo en Norte, SMS en Sur)."""

    def __init__(self):
        self.historial: list[tuple[str, str, str]] = []

    def notificar(self, sede: str, destinatario: str, mensaje: str) -> None:
        canal = "[Correo Institucional]" if sede == "Campus Norte" else "[SMS]"
        texto = f"{canal} ({destinatario}) {mensaje}"
        self.historial.append((sede, destinatario, texto))
        print(texto)
