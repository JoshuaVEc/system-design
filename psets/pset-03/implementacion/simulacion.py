import threading
from datetime import datetime, timedelta

from adaptadores.almacen_idempotencia import AlmacenIdempotenciaMemoria
from adaptadores.api_rest import BalanceadorCarga, InstanciaAPI
from adaptadores.cache_disponibilidad import CacheDisponibilidad
from adaptadores.cola_memoria import ColaMensajesMemoria
from adaptadores.pasarela_pagos import PasarelaPagosSimulada
from adaptadores.reloj_simulado import RelojSimulado
from adaptadores.repositorio_garantias_memoria import RepositorioGarantiasMemoria
from adaptadores.repositorio_memoria import RepositorioReservasMemoria
from adaptadores.repositorio_sqlite import RepositorioReservasSQLite
from adaptadores.trabajador_notificaciones import (
    NotificadorEncolado,
    ProveedorMensajesSimulado,
    TrabajadorNotificaciones,
)
from casos_de_uso.buscar_espacios import BuscarEspaciosDisponibles
from casos_de_uso.cancelar_reserva import CancelarReserva
from casos_de_uso.lista_espera_cu import (
    AceptarOfertaListaEspera,
    UnirseListaEspera,
    VerificarExpiracionesOfertas,
)
from casos_de_uso.pagos_cu import (
    CobrarGarantiaReserva,
    ProcesarResultadoCancelacionPagos,
)
from casos_de_uso.reservar_espacio import ReservarEspacio
from dominio.entidades import CapitanEquipo, Estudiante, ValidadorNorte, ValidadorSur
from dominio.espacios import CanchaDivisible, ContenedorEspacio, RecursoReservable
from dominio.lista_espera import ListaEspera


def construir_catalogo():
    val_norte = ValidadorNorte()
    val_sur = ValidadorSur()

    campus_norte = ContenedorEspacio("campus-norte", "Campus Norte", "Campus")
    complejo_norte = ContenedorEspacio("comp-norte", "Complejo Deportivo Norte", "Edificio")
    cancha_norte_1 = RecursoReservable("Norte-01", "Cancha Norte 1", "CANCHA", "Campus Norte", val_norte)
    cancha_norte_2 = RecursoReservable("Norte-02", "Cancha Norte 2", "CANCHA", "Campus Norte", val_norte)
    cancha_principal = CanchaDivisible("Principal-N", "Cancha Principal Norte", "Campus Norte", val_norte)
    balones_norte = RecursoReservable(
        "Eq-Balones-N",
        "Set de Balones Norte",
        "EQUIPO",
        "Campus Norte",
        val_norte,
        duraciones_permitidas=(30, 60, 90),
        minutos_inicio_permitidos=(0, 30),
    )
    complejo_norte.agregar(cancha_norte_1)
    complejo_norte.agregar(cancha_norte_2)
    complejo_norte.agregar(cancha_principal)
    complejo_norte.agregar(balones_norte)

    biblioteca = ContenedorEspacio("bib-norte", "Biblioteca Central", "Edificio")
    piso_1 = ContenedorEspacio("bib-p1", "Piso 1", "Piso")
    sala_101 = RecursoReservable(
        "Sala-101",
        "Sala de Estudio 101",
        "SALA_ESTUDIO",
        "Campus Norte",
        val_norte,
        duraciones_permitidas=(30, 60, 90),
        minutos_inicio_permitidos=(0, 30),
    )
    piso_1.agregar(sala_101)

    piso_2 = ContenedorEspacio("bib-p2", "Piso 2", "Piso")
    ala_oriente = ContenedorEspacio("bib-p2-oriente", "Ala Oriente", "Ala")
    sala_201_cont = ContenedorEspacio("cont-sala-201", "Conjunto Sala 201", "Sala")
    sala_201 = RecursoReservable(
        "Sala-201",
        "Sala de Estudio 201",
        "SALA_ESTUDIO",
        "Campus Norte",
        val_norte,
        duraciones_permitidas=(30, 60, 90),
        minutos_inicio_permitidos=(0, 30),
    )
    proyector_201 = RecursoReservable(
        "Proy-201",
        "Proyector Sala 201",
        "PROYECTOR",
        "Campus Norte",
        val_norte,
        duraciones_permitidas=(30, 60, 90),
        minutos_inicio_permitidos=(0, 30),
    )
    sala_201_cont.agregar(sala_201)
    sala_201_cont.agregar(proyector_201)
    ala_oriente.agregar(sala_201_cont)

    sala_202 = RecursoReservable(
        "Sala-202",
        "Sala de Estudio 202",
        "SALA_ESTUDIO",
        "Campus Norte",
        val_norte,
        duraciones_permitidas=(30, 60, 90),
        minutos_inicio_permitidos=(0, 30),
    )
    piso_2.agregar(ala_oriente)
    piso_2.agregar(sala_202)

    biblioteca.agregar(piso_1)
    biblioteca.agregar(piso_2)
    campus_norte.agregar(complejo_norte)
    campus_norte.agregar(biblioteca)

    cancha_sur_1 = RecursoReservable("Sur-01", "Cancha Sur 1", "CANCHA", "Campus Sur", val_sur)

    nodos = {
        "campus-norte": campus_norte,
        "bib-norte": biblioteca,
        "bib-p2": piso_2,
        "cont-sala-201": sala_201_cont,
        "Sala-101": sala_101,
        "Sala-201": sala_201,
        "Sala-202": sala_202,
        "Proy-201": proyector_201,
        "Norte-01": cancha_norte_1,
        "Norte-02": cancha_norte_2,
        "Principal-N": cancha_principal,
        "Principal-N-A": cancha_principal.mitad_a,
        "Principal-N-B": cancha_principal.mitad_b,
        "Eq-Balones-N": balones_norte,
        "Sur-01": cancha_sur_1,
    }
    recursos_hoja = [
        cancha_norte_1,
        cancha_norte_2,
        cancha_principal.mitad_a,
        cancha_principal.mitad_b,
        balones_norte,
        sala_101,
        sala_201,
        sala_202,
        proyector_201,
        cancha_sur_1,
    ]
    return nodos, recursos_hoja


def crear_entorno(repositorio_reservas):
    fecha_base = datetime(2026, 10, 5, 12, 0)
    reloj = RelojSimulado(fecha_base)
    cola = ColaMensajesMemoria()
    proveedor_mensajes = ProveedorMensajesSimulado()
    notificador = NotificadorEncolado(cola)
    trabajador_notif = TrabajadorNotificaciones(cola, proveedor_mensajes, max_intentos=3)

    cache = CacheDisponibilidad(reloj, ttl_segundos=30)
    lista_espera = ListaEspera(obtener_ahora=reloj.ahora, al_notificar=notificador.notificar)

    nodos, recursos_hoja = construir_catalogo()
    for rec in recursos_hoja:
        rec.calendario.suscribir("liberada", lista_espera)
        rec.calendario.suscribir("ocupada", lista_espera)
        rec.calendario.suscribir("liberada", cache)
        rec.calendario.suscribir("ocupada", cache)

    pasarela = PasarelaPagosSimulada()
    repo_garantias = RepositorioGarantiasMemoria()
    almacen_idem = AlmacenIdempotenciaMemoria()

    cu_buscar = BuscarEspaciosDisponibles(cache=cache)
    cu_cobrar_garantia = CobrarGarantiaReserva(pasarela, repo_garantias)
    cu_procesar_pagos = ProcesarResultadoCancelacionPagos(pasarela, repo_garantias)
    cu_reservar = ReservarEspacio(
        repositorio_reservas, reloj, notificador, cobrar_garantia_cu=cu_cobrar_garantia
    )
    cu_cancelar = CancelarReserva(repositorio_reservas, reloj, notificador, cola_eventos=cola)
    cu_unirse_espera = UnirseListaEspera(lista_espera, reloj)
    cu_aceptar_oferta = AceptarOfertaListaEspera(
        lista_espera, repositorio_reservas, reloj, notificador
    )
    cu_expiraciones = VerificarExpiracionesOfertas(lista_espera)

    solicitantes = {
        "juan": Estudiante("Juan", id_solicitante="juan"),
        "carlos": CapitanEquipo("Carlos", id_solicitante="carlos"),
        "sofia": Estudiante("Sofía", id_solicitante="sofia"),
        "ana": Estudiante("Ana", id_solicitante="ana"),
        "luis": Estudiante("Luis", id_solicitante="luis"),
        "maria": Estudiante("María", id_solicitante="maria"),
        "diego": Estudiante("Diego", id_solicitante="diego"),
    }

    instancias = [
        InstanciaAPI(
            nombre=f"api-{i}",
            cu_buscar=cu_buscar,
            cu_reservar=cu_reservar,
            cu_cancelar=cu_cancelar,
            cu_unirse_espera=cu_unirse_espera,
            cu_aceptar_oferta=cu_aceptar_oferta,
            cu_cobrar_garantia=cu_cobrar_garantia,
            repositorio=repositorio_reservas,
            almacen_idempotencia=almacen_idem,
            nodos_por_id=nodos,
            solicitantes_por_id=solicitantes,
        )
        for i in range(1, 4)
    ]
    balanceador = BalanceadorCarga(instancias)

    return {
        "balanceador": balanceador,
        "instancias": instancias,
        "reloj": reloj,
        "cola": cola,
        "proveedor": proveedor_mensajes,
        "trabajador_notif": trabajador_notif,
        "notificador": notificador,
        "cache": cache,
        "cu_buscar": cu_buscar,
        "lista_espera": lista_espera,
        "cu_expiraciones": cu_expiraciones,
        "cu_procesar_pagos": cu_procesar_pagos,
        "pasarela": pasarela,
        "repo_garantias": repo_garantias,
        "nodos": nodos,
    }


def ejecutar_escenario_3(entorno, recurso_id: str = "Sala-201") -> list[str]:
    lb = entorno["balanceador"]
    salidas: list[str] = []
    status_1, resp_1 = lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": f"esc3-{recurso_id}-1"},
        body={
            "recurso_id": recurso_id,
            "solicitante_id": "sofia",
            "inicio": "2026-10-08T09:00:00",
            "duracion_min": 60,
        },
    )
    salidas.append(f"Reserva 1 -> HTTP {status_1} ({resp_1.get('estado')})")

    resultados_hilos: list[str] = []

    def intentar(hora: int, nombre_tel: str):
        st, body = lb.enviar_solicitud(
            "POST",
            "/v2/reservas",
            headers={"Idempotency-Key": f"esc3-{recurso_id}-{nombre_tel}"},
            body={
                "recurso_id": recurso_id,
                "solicitante_id": "sofia",
                "inicio": f"2026-10-08T{hora:02d}:00:00",
                "duracion_min": 60,
            },
        )
        resultados_hilos.append(f"HTTP {st}")

    t1 = threading.Thread(target=intentar, args=(11, "tel1"))
    t2 = threading.Thread(target=intentar, args=(14, "tel2"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    resultados_hilos.sort()
    salidas.append(f"Concurrencia (2da y 3ra) -> {resultados_hilos}")
    return salidas


def main():
    print("=" * 70)
    print("SIMULACIÓN RESERVAU PSET 3 - 3 INSTANCIAS STATELESS + BALANCEADOR HTTP")
    print("=" * 70)

    env = crear_entorno(RepositorioReservasMemoria())
    lb = env["balanceador"]

    # ------------------------------------------------------------------
    # ESCENARIO 1: Búsqueda unificada a 4 niveles vía HTTP
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 1] Búsqueda 18:00-19:00 en Campus, Biblioteca, Piso 2 y Sala 201:")
    for etiqueta, nodo_id in [
        ("Campus Norte", "campus-norte"),
        ("Biblioteca Central", "bib-norte"),
        ("Piso 2 (con Ala Oriente)", "bib-p2"),
        ("Sala 201 (sala + proyector)", "cont-sala-201"),
    ]:
        st, body = lb.enviar_solicitud(
            "GET",
            "/v2/disponibilidad",
            body={"nodo_id": nodo_id, "inicio": "2026-10-06T18:00:00", "duracion_min": 60},
        )
        nombres = [d["nombre"] for d in body["disponibles"]]
        print(f"- {etiqueta} (HTTP {st} via {lb.ultima_instancia}) -> {len(nombres)} disponibles: {nombres}")

    # ------------------------------------------------------------------
    # ESCENARIO 2: Cancha principal divisible (Todo o Nada)
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 2] Cancha divisible (Mitad A ocupada -> Completa rechazada):")
    st_a, resp_a = lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc2-mitad-a"},
        body={
            "recurso_id": "Principal-N-A",
            "solicitante_id": "juan",
            "inicio": "2026-10-07T17:00:00",
            "duracion_min": 60,
        },
    )
    st_comp, resp_comp = lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc2-completa"},
        body={
            "recurso_id": "Principal-N",
            "solicitante_id": "carlos",
            "inicio": "2026-10-07T17:00:00",
            "duracion_min": 60,
            "cancha_completa": True,
        },
    )
    print(f"- Reserva Mitad A: HTTP {st_a} -> {resp_a}")
    print(f"- Intento cancha completa: HTTP {st_comp} -> {resp_comp}")
    env["trabajador_notif"].procesar_una_ronda()

    # ------------------------------------------------------------------
    # ESCENARIO 3: Límite 2 reservas/día por recurso (concurrencia)
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 3] Límite de 2 reservas/día en Sala-201:")
    for linea in ejecutar_escenario_3(env, "Sala-201"):
        print(f"- {linea}")
    env["trabajador_notif"].procesar_una_ronda()

    # ------------------------------------------------------------------
    # ESCENARIO 4: Lista de espera con plazo de 15 min simulados
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 4] Lista de espera (15 min simulados, vencimiento y aceptación):")
    _, r_orig = lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc4-orig"},
        body={
            "recurso_id": "Norte-02",
            "solicitante_id": "juan",
            "inicio": "2026-10-09T16:00:00",
            "duracion_min": 60,
        },
    )
    lb.enviar_solicitud(
        "POST",
        "/v2/espera",
        body={
            "recurso_id": "Norte-02",
            "solicitante_id": "ana",
            "inicio": "2026-10-09T16:00:00",
            "duracion_min": 60,
        },
    )
    lb.enviar_solicitud(
        "POST",
        "/v2/espera",
        body={
            "recurso_id": "Norte-02",
            "solicitante_id": "luis",
            "inicio": "2026-10-09T16:00:00",
            "duracion_min": 60,
        },
    )
    env["reloj"].fijar(datetime(2026, 10, 9, 10, 0))
    lb.enviar_solicitud(
        "POST",
        f"/v2/reservas/{r_orig['id_reserva']}/cancelar",
        body={"recurso_id": "Norte-02"},
    )
    env["trabajador_notif"].procesar_una_ronda()

    env["reloj"].avanzar_minutos(16)
    env["cu_expiraciones"].ejecutar()
    franja_esp = env["nodos"]["Norte-02"].calendario.obtener_reservas()[0].franja
    oferta_luis = env["lista_espera"].obtener_oferta_activa("Norte-02", franja_esp)

    hist_antes = len(env["notificador"].historial)
    st_ac, resp_ac = lb.enviar_solicitud(
        "POST",
        f"/v2/espera/{oferta_luis.id_oferta}/aceptar",
        body={"recurso_id": "Norte-02"},
    )
    msgs_luis = [m for _, dest, m in env["notificador"].historial[hist_antes:] if dest == "Luis"]
    print(f"- Aceptación de Luis: HTTP {st_ac} -> {resp_ac}")
    print(f"- ¿Luis recibió 'ya no está disponible'?: {any('ya no está disponible' in m for m in msgs_luis)}")
    env["trabajador_notif"].procesar_una_ronda()

    # ------------------------------------------------------------------
    # ESCENARIO 5: Caché (50 consultas + invalidación por reserva)
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 5] Caché cache-aside (50 consultas + invalidación por evento):")
    repo_antes = env["cu_buscar"].consultas_al_repositorio
    for _ in range(50):
        lb.enviar_solicitud(
            "GET",
            "/v2/disponibilidad",
            body={"nodo_id": "Sala-101", "inicio": "2026-10-12T10:00:00", "duracion_min": 60},
        )
    repo_durante = env["cu_buscar"].consultas_al_repositorio - repo_antes
    print(f"- Consultas que llegaron al repositorio tras 50 GET iguales: {repo_durante}")

    lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc5-inv"},
        body={
            "recurso_id": "Sala-101",
            "solicitante_id": "juan",
            "inicio": "2026-10-12T10:00:00",
            "duracion_min": 60,
        },
    )
    _, resp_post = lb.enviar_solicitud(
        "GET",
        "/v2/disponibilidad",
        body={"nodo_id": "Sala-101", "inicio": "2026-10-12T10:00:00", "duracion_min": 60},
    )
    print(f"- Disponibilidad en Sala-101 tras reserva (invalidación): {resp_post['disponibles']}")
    env["trabajador_notif"].procesar_una_ronda()

    # ------------------------------------------------------------------
    # ESCENARIO 6: Cola de notificaciones, caída SMS Campus Sur y DLQ
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 6] Proveedor SMS Campus Sur caído, reintentos y DLQ:")
    env["proveedor"].campus_sur_caido = True
    st_sur, resp_sur = lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc6-sur"},
        body={
            "recurso_id": "Sur-01",
            "solicitante_id": "carlos",
            "inicio": "2026-10-13T15:00:00",
            "duracion_min": 60,
        },
    )
    print(f"- Reserva en Campus Sur con SMS caído: HTTP {st_sur} -> {resp_sur['estado']}")
    env["trabajador_notif"].procesar_una_ronda()  # intento 1 falla, sigue en cola
    print("- Proveedor SMS vuelve en línea; procesando cola...")
    env["proveedor"].campus_sur_caido = False
    env["trabajador_notif"].procesar_una_ronda()  # intento 2 exitoso

    env["proveedor"].fallo_permanente_destinatarios.add("Diego")
    lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc6-dlq"},
        body={
            "recurso_id": "Norte-01",
            "solicitante_id": "diego",
            "inicio": "2026-10-13T17:00:00",
            "duracion_min": 60,
        },
    )
    for _ in range(3):
        env["trabajador_notif"].procesar_una_ronda()
    print(f"- Mensajes en DLQ tras 3 intentos fallidos: {len(env['trabajador_notif'].dlq)} -> {env['trabajador_notif'].dlq[0]['destinatario']}")

    # ------------------------------------------------------------------
    # ESCENARIO 7: Cobro de garantía con 2 pérdidas de red + 422
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 7] Cobro de garantía con 2 respuestas perdidas en red e idempotencia:")
    cargos_antes = env["pasarela"].cargos_realizados
    env["pasarela"].respuestas_perdidas_pendientes = 2
    pago_body = {
        "id_reserva": "res-pago-7",
        "titular_id": "maria",
        "monto_centavos": 500,
        "moneda": "USD",
    }
    for intento in range(1, 4):
        st_p, body_p = lb.enviar_solicitud(
            "POST",
            "/v2/pagos",
            headers={"Idempotency-Key": "esc7-pago-01"},
            body=pago_body,
        )
        print(f"- Intento {intento} (via {lb.ultima_instancia}): HTTP {st_p} -> {body_p}")

    print(f"- Cargos reales en tarjeta: {env['pasarela'].cargos_realizados - cargos_antes}")
    st_422, body_422 = lb.enviar_solicitud(
        "POST",
        "/v2/pagos",
        headers={"Idempotency-Key": "esc7-pago-01"},
        body={
            "id_reserva": "res-pago-7",
            "titular_id": "maria",
            "monto_centavos": 1000,
            "moneda": "USD",
        },
    )
    print(f"- Misma clave con otro monto: HTTP {st_422} -> {body_422}")

    # ------------------------------------------------------------------
    # ESCENARIO 8: Reembolso vs Retención vía cola Reservas -> Pagos
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 8] Garantía: reembolso (cancelada) vs retención (no-show) vía cola:")
    env["reloj"].fijar(datetime(2026, 10, 14, 10, 0))
    _, r_reemb = lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc8-r1"},
        body={
            "recurso_id": "Norte-01",
            "solicitante_id": "maria",
            "inicio": "2026-10-14T18:00:00",
            "duracion_min": 60,
        },
    )
    _, r_ret = lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc8-r2"},
        body={
            "recurso_id": "Norte-01",
            "solicitante_id": "maria",
            "inicio": "2026-10-14T20:00:00",
            "duracion_min": 60,
        },
    )
    lb.enviar_solicitud("POST", f"/v2/reservas/{r_reemb['id_reserva']}/cancelar", body={"recurso_id": "Norte-01"})
    env["reloj"].fijar(datetime(2026, 10, 14, 19, 0))
    lb.enviar_solicitud("POST", f"/v2/reservas/{r_ret['id_reserva']}/cancelar", body={"recurso_id": "Norte-01"})
    env["cola"].procesar_pendientes("reservas.canceladas", env["cu_procesar_pagos"].ejecutar)
    print(f"- Garantía cancelada a tiempo: {env['repo_garantias'].obtener_por_reserva(r_reemb['id_reserva'])}")
    print(f"- Garantía no-show: {env['repo_garantias'].obtener_por_reserva(r_ret['id_reserva'])}")
    env["trabajador_notif"].procesar_una_ronda()

    # ------------------------------------------------------------------
    # ESCENARIO 9: Convivencia /v1/ y /v2/ sobre las mismas reservas
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 9] App vieja (/v1/) y app nueva (/v2/) leyendo reservas cruzadas:")
    st_v1, res_v1 = lb.enviar_solicitud(
        "POST",
        "/v1/reservas",
        body={"recurso_id": "Norte-02", "solicitante_id": "carlos", "fecha": "2026-10-15", "hora": 18},
    )
    st_v2, res_v2 = lb.enviar_solicitud(
        "POST",
        "/v2/reservas",
        headers={"Idempotency-Key": "esc9-v2"},
        body={
            "recurso_id": "Sala-202",
            "solicitante_id": "juan",
            "inicio": "2026-10-15T18:30:00",
            "duracion_min": 90,
        },
    )
    _, v2_lee_v1 = lb.enviar_solicitud("GET", f"/v2/reservas/{res_v1['id_reserva']}")
    _, v1_lee_v2 = lb.enviar_solicitud("GET", f"/v1/reservas/{res_v2['id_reserva']}")
    print(f"- Creada en /v1/ (HTTP {st_v1}), leída en /v2/: {v2_lee_v1}")
    print(f"- Creada en /v2/ (HTTP {st_v2}), leída en /v1/: {v1_lee_v2}")
    env["trabajador_notif"].procesar_una_ronda()

    # ------------------------------------------------------------------
    # ESCENARIO 10: Caída de una instancia durante reintento de cobro
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 10] Caída de instancia durante reintento de cobro (stateless):")
    cargos_e10 = env["pasarela"].cargos_realizados
    env["pasarela"].respuestas_perdidas_pendientes = 1
    body_e10 = {"id_reserva": "res-10", "titular_id": "juan", "monto_centavos": 500, "moneda": "USD"}
    st_10a, _ = lb.enviar_solicitud("POST", "/v2/pagos", headers={"Idempotency-Key": "esc10-key"}, body=body_e10)
    inst_caida = lb.ultima_instancia
    for inst in env["instancias"]:
        if inst.nombre == inst_caida:
            inst.activa = False
    st_10b, resp_10b = lb.enviar_solicitud("POST", "/v2/pagos", headers={"Idempotency-Key": "esc10-key"}, body=body_e10)
    print(f"- Intento 1 en {inst_caida}: HTTP {st_10a} (instancia cae)")
    print(f"- Reintento en {lb.ultima_instancia}: HTTP {st_10b} -> {resp_10b}")
    print(f"- Cargos reales en tarjeta: {env['pasarela'].cargos_realizados - cargos_e10}")

    # ------------------------------------------------------------------
    # ESCENARIO 11: Escenario 3 en Memoria vs SQLite con idéntica salida
    # ------------------------------------------------------------------
    print("\n[ESCENARIO 11] Escenario 3 en Memoria vs SQLite:")
    salida_mem = ejecutar_escenario_3(crear_entorno(RepositorioReservasMemoria()), "Sala-101")
    salida_sql = ejecutar_escenario_3(crear_entorno(RepositorioReservasSQLite(":memory:")), "Sala-101")
    print(f"- Memoria: {salida_mem}")
    print(f"- SQLite:  {salida_sql}")
    print(f"- ¿Salidas idénticas?: {salida_mem == salida_sql}")

    print("\n" + "=" * 70)
    print("SIMULACIÓN COMPLETADA")
    print("=" * 70)


if __name__ == "__main__":
    main()
