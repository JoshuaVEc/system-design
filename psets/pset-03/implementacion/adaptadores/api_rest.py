import threading
from datetime import datetime

from adaptadores.almacen_idempotencia import AlmacenIdempotenciaMemoria
from adaptadores.pasarela_pagos import ConflictoIdempotenciaError, TimeoutRedSimulado
from dominio.value_objects import Dinero, FranjaHoraria, ReglaDominioError


class InstanciaAPI:
    """Adaptador de entrada REST (/v1/ y /v2/) completamente sin estado (stateless)."""

    def __init__(
        self,
        nombre: str,
        cu_buscar,
        cu_reservar,
        cu_cancelar,
        cu_unirse_espera,
        cu_aceptar_oferta,
        cu_cobrar_garantia,
        repositorio,
        almacen_idempotencia: AlmacenIdempotenciaMemoria,
        nodos_por_id: dict,
        solicitantes_por_id: dict,
    ):
        self.nombre = nombre
        self.activa = True
        self._cu_buscar = cu_buscar
        self._cu_reservar = cu_reservar
        self._cu_cancelar = cu_cancelar
        self._cu_unirse_espera = cu_unirse_espera
        self._cu_aceptar_oferta = cu_aceptar_oferta
        self._cu_cobrar_garantia = cu_cobrar_garantia
        self._repositorio = repositorio
        self._almacen_idempotencia = almacen_idempotencia
        self._nodos = nodos_por_id
        self._solicitantes = solicitantes_por_id

    def health(self) -> tuple[int, dict]:
        if not self.activa:
            return 503, {"status": "down", "instancia": self.nombre}
        return 200, {"status": "ok", "instancia": self.nombre}

    def manejar_solicitud(
        self,
        metodo: str,
        ruta: str,
        headers: dict | None = None,
        body: dict | None = None,
    ) -> tuple[int, dict]:
        headers = headers or {}
        body = body or {}

        if not self.activa:
            return 503, {"error": f"Instancia {self.nombre} caída"}

        if metodo == "GET" and ruta == "/health":
            return self.health()

        # ---------------- /v1/ ----------------
        if metodo == "GET" and ruta == "/v1/disponibilidad":
            nodo = self._nodos[body["nodo_id"]]
            fecha = datetime.strptime(body["fecha"], "%Y-%m-%d").replace(hour=int(body["hora"]), minute=0)
            franja = FranjaHoraria(fecha, 60)
            res = self._cu_buscar.ejecutar(nodo, franja)
            return 200, {"disponibles": [{"id": r.id_nodo, "nombre": r.nombre} for r in res]}

        if metodo == "POST" and ruta == "/v1/reservas":
            try:
                recurso = self._nodos[body["recurso_id"]]
                solicitante = self._solicitantes[body["solicitante_id"]]
                fecha = datetime.strptime(body["fecha"], "%Y-%m-%d").replace(hour=int(body["hora"]), minute=0)
                r = self._cu_reservar.ejecutar(solicitante, recurso, FranjaHoraria(fecha, 60))
                return 201, {
                    "id_reserva": r.id_reserva,
                    "recurso_id": r.recurso_id,
                    "fecha": r.franja.fecha_inicio.strftime("%Y-%m-%d"),
                    "hora": r.franja.fecha_inicio.hour,
                    "estado": r.estado,
                }
            except ReglaDominioError as e:
                return 409, {"error": str(e)}

        if metodo == "GET" and ruta.startswith("/v1/reservas/"):
            id_res = ruta.split("/")[-1]
            r = self._repositorio.obtener_por_id(id_res)
            if r is None:
                return 404, {"error": "Reserva no encontrada"}
            return 200, {
                "id_reserva": r.id_reserva,
                "recurso_id": r.recurso_id,
                "fecha": r.franja.fecha_inicio.strftime("%Y-%m-%d"),
                "hora": r.franja.fecha_inicio.hour,
                "estado": r.estado,
            }

        # ---------------- /v2/ ----------------
        if metodo == "GET" and ruta == "/v2/disponibilidad":
            nodo = self._nodos[body["nodo_id"]]
            inicio = datetime.fromisoformat(body["inicio"])
            franja = FranjaHoraria(inicio, int(body["duracion_min"]))
            res = self._cu_buscar.ejecutar(nodo, franja)
            return 200, {"disponibles": [{"id": r.id_nodo, "nombre": r.nombre} for r in res]}

        if metodo == "POST" and ruta == "/v2/reservas":
            idem_key = headers.get("Idempotency-Key")
            if idem_key:
                estado_idem, resp_prev = self._almacen_idempotencia.consultar(idem_key, body)
                if estado_idem == "CONFLICTO":
                    return 422, {"error": "422 Unprocessable Entity: Idempotency-Key reutilizada con otro cuerpo."}
                if estado_idem == "REPETIDA":
                    return resp_prev

            try:
                solicitante = self._solicitantes[body["solicitante_id"]]
                inicio = datetime.fromisoformat(body["inicio"])
                franja = FranjaHoraria(inicio, int(body["duracion_min"]))
                nodo = self._nodos[body["recurso_id"]]

                if body.get("cancha_completa"):
                    ra, rb = self._cu_reservar.ejecutar_cancha_completa(solicitante, nodo, franja)
                    resp_body = {
                        "id_reservas": [ra.id_reserva, rb.id_reserva],
                        "recurso_id": nodo.id_nodo,
                        "inicio": ra.franja.fecha_inicio.strftime("%H:%M"),
                        "duracion_min": ra.franja.duracion_min,
                        "estado": ra.estado,
                    }
                else:
                    r = self._cu_reservar.ejecutar(
                        solicitante,
                        nodo,
                        franja,
                        idempotency_key=idem_key,
                    )
                    resp_body = {
                        "id_reserva": r.id_reserva,
                        "recurso_id": r.recurso_id,
                        "fecha": r.franja.fecha_inicio.strftime("%Y-%m-%d"),
                        "inicio": r.franja.fecha_inicio.strftime("%H:%M"),
                        "duracion_min": r.franja.duracion_min,
                        "estado": r.estado,
                    }
                if idem_key:
                    self._almacen_idempotencia.guardar(idem_key, body, 201, resp_body)
                return 201, resp_body
            except ReglaDominioError as e:
                return 409, {"error": str(e)}

        if metodo == "GET" and ruta.startswith("/v2/reservas/"):
            id_res = ruta.split("/")[-1]
            r = self._repositorio.obtener_por_id(id_res)
            if r is None:
                return 404, {"error": "Reserva no encontrada"}
            return 200, {
                "id_reserva": r.id_reserva,
                "recurso_id": r.recurso_id,
                "fecha": r.franja.fecha_inicio.strftime("%Y-%m-%d"),
                "inicio": r.franja.fecha_inicio.strftime("%H:%M"),
                "duracion_min": r.franja.duracion_min,
                "estado": r.estado,
            }

        if metodo == "POST" and ruta.startswith("/v2/reservas/") and ruta.endswith("/cancelar"):
            id_res = ruta.split("/")[-2]
            recurso = self._nodos[body["recurso_id"]]
            try:
                estado = self._cu_cancelar.ejecutar(recurso, id_res)
                return 200, {"id_reserva": id_res, "estado": estado}
            except ReglaDominioError as e:
                return 409, {"error": str(e)}

        if metodo == "POST" and ruta == "/v2/espera":
            recurso = self._nodos[body["recurso_id"]]
            solicitante = self._solicitantes[body["solicitante_id"]]
            franja = FranjaHoraria(datetime.fromisoformat(body["inicio"]), int(body["duracion_min"]))
            try:
                self._cu_unirse_espera.ejecutar(recurso, franja, solicitante)
                return 201, {"estado": "en_lista_espera"}
            except ReglaDominioError as e:
                return 409, {"error": str(e)}

        if metodo == "POST" and ruta.startswith("/v2/espera/") and ruta.endswith("/aceptar"):
            id_oferta = ruta.split("/")[-2]
            recurso = self._nodos[body["recurso_id"]]
            try:
                r = self._cu_aceptar_oferta.ejecutar(id_oferta, recurso)
                return 200, {"id_reserva": r.id_reserva, "id_oferta": id_oferta, "estado": r.estado}
            except ReglaDominioError as e:
                return 409, {"error": str(e)}

        if metodo == "POST" and ruta == "/v2/pagos":
            idem_key = headers.get("Idempotency-Key")
            if not idem_key:
                return 400, {"error": "Cabecera Idempotency-Key obligatoria."}

            estado_idem, resp_prev = self._almacen_idempotencia.consultar(idem_key, body)
            if estado_idem == "CONFLICTO":
                return 422, {"error": "422 Unprocessable Entity: Idempotency-Key reutilizada con otro monto o cuerpo."}
            if estado_idem == "REPETIDA":
                return resp_prev

            try:
                monto = Dinero(int(body["monto_centavos"]), body.get("moneda", "USD"))
                garantia = self._cu_cobrar_garantia.ejecutar(
                    id_reserva=body["id_reserva"],
                    titular_id=body["titular_id"],
                    monto=monto,
                    idempotency_key=idem_key,
                )
                resp_body = {
                    "id_garantia": garantia.id_garantia,
                    "id_reserva": garantia.id_reserva,
                    "monto": str(garantia.monto),
                    "estado": garantia.estado,
                }
                self._almacen_idempotencia.guardar(idem_key, body, 201, resp_body)
                return 201, resp_body
            except TimeoutRedSimulado as e:
                return 504, {"error": str(e)}
            except ConflictoIdempotenciaError as e:
                return 422, {"error": str(e)}

        return 404, {"error": f"Ruta no encontrada: {metodo} {ruta}"}


class BalanceadorCarga:
    """Balanceador Round-Robin con health checks sobre múltiples instancias stateless."""

    def __init__(self, instancias: list[InstanciaAPI]):
        self.instancias = instancias
        self._indice = 0
        self._lock = threading.Lock()
        self.ultima_instancia: str | None = None

    def _seleccionar_instancia_sana(self) -> InstanciaAPI | None:
        with self._lock:
            total = len(self.instancias)
            for _ in range(total):
                inst = self.instancias[self._indice % total]
                self._indice = (self._indice + 1) % total
                if inst.health()[0] == 200:
                    return inst
        return None

    def enviar_solicitud(
        self,
        metodo: str,
        ruta: str,
        headers: dict | None = None,
        body: dict | None = None,
    ) -> tuple[int, dict]:
        instancia = self._seleccionar_instancia_sana()
        if instancia is None:
            return 503, {"error": "No hay instancias saludables disponibles."}
        self.ultima_instancia = instancia.nombre
        return instancia.manejar_solicitud(metodo, ruta, headers=headers, body=body)
