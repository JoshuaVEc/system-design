from datetime import datetime, timedelta
from casos_de_uso.puertos import PuertoReloj


class RelojSimulado(PuertoReloj):
    """Adaptador de reloj controlable para simular el paso del tiempo."""

    def __init__(self, hora_inicial: datetime):
        self._hora_actual = hora_inicial

    def ahora(self) -> datetime:
        return self._hora_actual

    def fijar(self, nueva_hora: datetime) -> None:
        self._hora_actual = nueva_hora

    def avanzar_minutos(self, minutos: int) -> datetime:
        self._hora_actual += timedelta(minutes=minutos)
        return self._hora_actual

    def avanzar_horas(self, horas: int) -> datetime:
        self._hora_actual += timedelta(hours=horas)
        return self._hora_actual
