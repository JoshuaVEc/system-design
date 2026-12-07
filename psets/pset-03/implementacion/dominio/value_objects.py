from dataclasses import dataclass
from datetime import datetime, timedelta


class ReglaDominioError(Exception):
    """Excepción lanzada cuando se viola una invariante del dominio."""


@dataclass(frozen=True)
class FranjaHoraria:
    """Value Object inmutable que representa una franja horaria reservable."""

    fecha_inicio: datetime
    duracion_min: int = 60

    def __post_init__(self) -> None:
        if self.duracion_min not in (30, 60, 90):
            raise ReglaDominioError(
                f"Duración inválida ({self.duracion_min} min). Solo se permiten 30, 60 o 90 minutos."
            )
        if self.fecha_inicio.minute not in (0, 30) or self.fecha_inicio.second != 0 or self.fecha_inicio.microsecond != 0:
            raise ReglaDominioError(
                f"Hora de inicio inválida ({self.fecha_inicio.strftime('%H:%M:%S')}). "
                "Debe iniciar en punto (:00) o a la media hora (:30)."
            )

    @property
    def fecha_fin(self) -> datetime:
        return self.fecha_inicio + timedelta(minutes=self.duracion_min)

    def se_solapa_con(self, otra: "FranjaHoraria") -> bool:
        return self.fecha_inicio < otra.fecha_fin and otra.fecha_inicio < self.fecha_fin

    def mismo_dia(self, fecha: datetime) -> bool:
        return self.fecha_inicio.date() == fecha.date()

    def __str__(self) -> str:
        return f"{self.fecha_inicio.strftime('%Y-%m-%d %H:%M')} ({self.duracion_min} min)"


@dataclass(frozen=True)
class Dinero:
    """Value Object inmutable que representa un monto monetario en centavos."""

    monto_centavos: int
    moneda: str = "USD"

    def __post_init__(self) -> None:
        if isinstance(self.monto_centavos, bool) or not isinstance(self.monto_centavos, int):
            raise ReglaDominioError("El monto en centavos debe ser un entero.")
        if self.monto_centavos < 0:
            raise ReglaDominioError(f"El monto no puede ser negativo ({self.monto_centavos} centavos).")
        if not isinstance(self.moneda, str) or len(self.moneda) != 3 or not self.moneda.isalpha():
            raise ReglaDominioError(f"Moneda inválida: '{self.moneda}'. Debe ser código ISO de 3 letras.")

    @classmethod
    def desde_dolares(cls, dolares: float, moneda: str = "USD") -> "Dinero":
        if dolares < 0:
            raise ReglaDominioError(f"El monto en dólares no puede ser negativo ({dolares}).")
        return cls(monto_centavos=round(dolares * 100), moneda=moneda.upper())

    @property
    def dolares(self) -> float:
        return self.monto_centavos / 100.0

    def __str__(self) -> str:
        return f"${self.dolares:.2f} {self.moneda}"
