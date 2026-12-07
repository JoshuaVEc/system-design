from abc import ABC, abstractmethod
from datetime import datetime
from dominio.entidades import Reserva
from dominio.pagos import Garantia
from dominio.value_objects import Dinero


class PuertoRepositorioReservas(ABC):
    @abstractmethod
    def guardar(self, reserva: Reserva) -> None:
        pass

    @abstractmethod
    def actualizar(self, reserva: Reserva) -> None:
        pass

    @abstractmethod
    def obtener_por_id(self, id_reserva: str) -> Reserva | None:
        pass

    @abstractmethod
    def listar_todas(self) -> list[Reserva]:
        pass


class PuertoReloj(ABC):
    @abstractmethod
    def ahora(self) -> datetime:
        pass


class PuertoNotificador(ABC):
    @abstractmethod
    def notificar(self, sede: str, destinatario: str, mensaje: str) -> None:
        pass


class PuertoPasarelaPagos(ABC):
    @abstractmethod
    def cobrar(self, idempotency_key: str, titular_id: str, monto: Dinero) -> dict:
        pass

    @abstractmethod
    def reembolsar(self, id_transaccion: str, monto: Dinero) -> dict:
        pass


class PuertoRepositorioGarantias(ABC):
    @abstractmethod
    def guardar(self, garantia: Garantia) -> None:
        pass

    @abstractmethod
    def actualizar(self, garantia: Garantia) -> None:
        pass

    @abstractmethod
    def obtener_por_reserva(self, id_reserva: str) -> Garantia | None:
        pass


class PuertoColaEventos(ABC):
    @abstractmethod
    def publicar(self, topico: str, mensaje: dict) -> None:
        pass
