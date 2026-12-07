import sqlite3
import threading
from datetime import datetime

from casos_de_uso.puertos import PuertoRepositorioReservas
from dominio.entidades import (
    CancelacionAdministrativa,
    CancelacionCapitan,
    CancelacionEstudiante,
    CapitanEquipo,
    Estudiante,
    Reserva,
)
from dominio.value_objects import FranjaHoraria


class RepositorioReservasSQLite(PuertoRepositorioReservas):
    """Adaptador de repositorio persistente usando sqlite3."""

    def __init__(self, db_path: str = ":memory:"):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._crear_tabla()

    def _crear_tabla(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reservas (
                    id_reserva TEXT PRIMARY KEY,
                    recurso_id TEXT NOT NULL,
                    sede TEXT NOT NULL,
                    solicitante_id TEXT NOT NULL,
                    solicitante_nombre TEXT NOT NULL,
                    es_capitan INTEGER NOT NULL,
                    fecha_inicio TEXT NOT NULL,
                    duracion_min INTEGER NOT NULL,
                    estado TEXT NOT NULL,
                    equipo TEXT,
                    notas TEXT
                )
                """
            )
            self._conn.commit()

    def _fila_a_reserva(self, fila: tuple) -> Reserva:
        (
            id_reserva,
            recurso_id,
            sede,
            solicitante_id,
            solicitante_nombre,
            es_capitan,
            fecha_inicio_iso,
            duracion_min,
            estado,
            equipo,
            notas,
        ) = fila
        solicitante = (
            CapitanEquipo(solicitante_nombre, id_solicitante=solicitante_id)
            if es_capitan
            else Estudiante(solicitante_nombre, id_solicitante=solicitante_id)
        )
        if estado == "anulada":
            politica = CancelacionAdministrativa()
        elif es_capitan:
            politica = CancelacionCapitan()
        else:
            politica = CancelacionEstudiante()
        reserva = Reserva(
            recurso_id=recurso_id,
            sede=sede,
            solicitante=solicitante,
            franja=FranjaHoraria(datetime.fromisoformat(fecha_inicio_iso), duracion_min),
            politica=politica,
            equipo=equipo,
            notas=notas,
            id_reserva=id_reserva,
        )
        reserva.estado = estado
        return reserva

    def guardar(self, reserva: Reserva) -> None:
        es_capitan = 1 if isinstance(reserva.solicitante, CapitanEquipo) else 0
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO reservas (
                    id_reserva, recurso_id, sede, solicitante_id, solicitante_nombre,
                    es_capitan, fecha_inicio, duracion_min, estado, equipo, notas
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reserva.id_reserva,
                    reserva.recurso_id,
                    reserva.sede,
                    reserva.solicitante.id_solicitante,
                    reserva.solicitante.nombre,
                    es_capitan,
                    reserva.franja.fecha_inicio.isoformat(),
                    reserva.franja.duracion_min,
                    reserva.estado,
                    reserva.equipo,
                    reserva.notas,
                ),
            )
            self._conn.commit()

    def actualizar(self, reserva: Reserva) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE reservas SET estado = ? WHERE id_reserva = ?",
                (reserva.estado, reserva.id_reserva),
            )
            self._conn.commit()

    def obtener_por_id(self, id_reserva: str) -> Reserva | None:
        with self._lock:
            cur = self._conn.execute(
                """
                SELECT id_reserva, recurso_id, sede, solicitante_id, solicitante_nombre,
                       es_capitan, fecha_inicio, duracion_min, estado, equipo, notas
                FROM reservas WHERE id_reserva = ?
                """,
                (id_reserva,),
            )
            fila = cur.fetchone()
            return self._fila_a_reserva(fila) if fila else None

    def listar_todas(self) -> list[Reserva]:
        with self._lock:
            cur = self._conn.execute(
                """
                SELECT id_reserva, recurso_id, sede, solicitante_id, solicitante_nombre,
                       es_capitan, fecha_inicio, duracion_min, estado, equipo, notas
                FROM reservas
                """
            )
            return [self._fila_a_reserva(f) for f in cur.fetchall()]
