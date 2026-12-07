# ReservaU - PSet 3: ReservaU a escala

Joshua Vivero 00341255  
ING. Ciencia de la Computación

---

## 1. Transición desde PSet 2 y qué pasó con `ReservaFacade`

En el PSet 2, `ReservaFacade` concentraba en una sola clase las fábricas, los validadores de horario, los notificadores, el `threading.Lock()` y la lista en memoria `self.reservas`. Al crecer hacia arquitectura hexagonal y servidores sin estado:
- **`ReservaFacade` fue eliminada** y reemplazada por:
  1. **Casos de uso explícitos** en `implementacion/casos_de_uso/` (`BuscarEspaciosDisponibles`, `ReservarEspacio`, `CancelarReserva`, `UnirseListaEspera`, `AceptarOfertaListaEspera`, `CobrarGarantiaReserva`, `ProcesarResultadoCancelacionPagos`).
  2. **Puertos** (`PuertoRepositorioReservas`, `PuertoRepositorioGarantias`, `PuertoReloj`, `PuertoNotificador`, `PuertoPasarelaPagos`, `PuertoColaEventos`) que aíslan al dominio de la infraestructura.
  3. **Invariantes movidas al dominio:** la exclusión mutua y el límite de 2 reservas/día ahora viven dentro del agregado `CalendarioRecurso`, no en una fachada monolítica ni en estado local de un servidor.

---

## 2. Decisiones de Escalabilidad

### 2.1 Estimación de tráfico y servidores
- **Tráfico en hora pico (7:00–8:00 a.m.):**
  - Estudiantes activos: `12,000`
  - Consultas de disponibilidad por estudiante: `20` $\rightarrow$ `240,000` consultas/hora
  - Reservas por estudiante: `1.5` $\rightarrow$ `18,000` reservas/hora
  - Total en la hora: `258,000` solicitudes/hora
- **Minuto pico (10% del tráfico de la hora):**
  - `258,000 * 0.10 = 25,800` solicitudes/minuto
  - `25,800 / 60 s = 430` **solicitudes por segundo (req/s)** (`400` consultas/s + `30` reservas/s).
- **Cálculo de servidores (tolerancia N+1 ante caída de 1 servidor):**
  - Capacidad por servidor: `500 req/s`.
  - Con `2` servidores, si cae `1` queda `1` (`500 req/s >= 430 req/s`, al 86% de saturación).
  - Con **`3` instancias stateless** (configuración elegida), si cae `1` quedan `2` (`1,000 req/s` disponibles, ~43% de carga en pico), absorbiendo el minuto pico con margen seguro.

### 2.2 Balanceo de carga
- **Algoritmo elegido:** **Round-Robin con Health Checks (`/health`)**, porque las solicitudes REST de ReservaU son cortas, homogéneas y completamente **stateless** (no hay afinidad de sesión ni estado en `self`).
- **Si se cae el balanceador:** Un balanceador único sería un Punto Único de Falla (SPOF) que dejaría inaccesibles a las 3 instancias.
- **Solución:** Desplegar el balanceador en configuración **Activo-Pasivo** con IP Virtual (VRRP/Keepalived) o balanceador administrado multi-AZ con failover automático.

### 2.3 Clave de partición (Sharding) de la tabla de reservas
- **Clave propuesta:** **`sede_id`** (particionamiento por sede: Campus Norte, Campus Sur, y las 2 sedes nuevas).
  *(Nota: el sharding no se implementa en Python; se justifica aquí.)*
- **Criterio 1 — Distribución de datos:** Cada campus concentra una población estudiantil y un catálogo de espacios comparable, repartiendo el historial de 5 años de forma balanceada entre shards sin concentrar todo en un solo nodo.
- **Criterio 2 — Consultas dirigidas vs. scatter-gather:**
  1. *Disponibilidad de un recurso en una fecha:* **1 solo shard** (el recurso pertenece a una sede conocida).
  2. *Reporte semanal de ocupación por sede:* **1 solo shard** (agregación local dentro del shard de esa sede).
  3. *"Mis reservas" de un estudiante:* **Scatter-gather** si el estudiante reserva en más de una sede (consulta paralela a los shards de sedes).
- **Qué pasa cuando se suman las 2 sedes nuevas:** Se aprovisionan **2 shards nuevos** para las nuevas sedes sin migrar ni repartir los datos históricos de Campus Norte y Campus Sur (crecimiento horizontal sin *resharding* masivo).

### 2.4 Réplicas de lectura y consistencia
| Consulta / Operación | Lee de | Por qué |
| :--- | :--- | :--- |
| 1. Disponibilidad de un recurso en una fecha | **Réplica** (y caché *cache-aside*) | Es la consulta más frecuente (`400 req/s` en pico) y tolera un desfase mínimo acotado por TTL/invalidación. |
| 2. "Mis reservas" de un estudiante | **Réplica** (o **Primaria** inmediatamente tras reservar) | Lectura frecuente que descarga a la primaria; para el propio usuario recién confirmado se aplica *read-your-own-writes*. |
| 3. Reporte semanal de ocupación por sede | **Réplica** | Consulta analítica pesada que no debe competir con las transacciones de escritura en la primaria. |
| 4. Verificación previa a reservar | **Primaria** | Exige consistencia fuerte (`RNF-13`) para evitar dobles reservas y garantizar el límite de 2 reservas/día. |

- **Cómo garantizar *read-your-own-writes*:** Tras confirmar `POST /v2/reservas`, la respuesta devuelve la reserva creada al cliente (para render inmediato) y durante los siguientes segundos (o mediante un token de versión/sesión) las lecturas de `"Mis reservas"` de ese estudiante se enrutan a la **primaria** hasta que la réplica alcance la posición de replicación.

### 2.5 Caché y CDN
- **Qué se cachea y estrategia:** La disponibilidad de espacios (`disponibilidad:{nodo_id}:{fecha_inicio}:{duracion_min}`) mediante **cache-aside**, con **TTL de 30 segundos** e **invalidación por evento** (`"ocupada"` y `"liberada"`).
- **Por qué invalidar además de usar TTL:** El TTL acota el desfase máximo si se pierde un evento, pero esperar 30 segundos mostraría franjas ya ocupadas o recién liberadas como desactualizadas en horas pico. La invalidación por evento actualiza la vista casi de inmediato.
- **Qué sirve el CDN y por qué no la caché:** Las **fotos de los espacios y los mapas de los edificios** (estáticos e idénticos para todos los usuarios). El CDN los entrega desde el borde cerca del estudiante sin consumir memoria ni ancho de banda de la caché de disponibilidad (Redis).

### 2.6 Observer o Cola por cada evento del sistema
| Evento | Mecanismo | Qué ocurre si el receptor falla o está en otro servidor |
| :--- | :--- | :--- |
| `"ocupada"` ->`ListaEspera` (cerrar oferta) | **Observer** (en proceso / mismo dominio) | Ocurre dentro de la operación del calendario antes de responder; si fallara en otro servidor sin cola, requeriría bus distribuido, pero en el agregado local mantiene coherencia inmediata de la oferta. |
| `"ocupada"` / `"liberada"` -> `CacheDisponibilidad` | **Observer** (y pub/sub en Redis en prod) | Si la invalidación falla puntualmente, el **TTL de 30 s** garantiza recuperación automática sin bloquear la reserva. |
| `"liberada"` -> `ListaEspera` (ofrecer 15 min) | **Observer** | Genera la oferta inmediatamente tras liberar la franja; el aviso al estudiante sale por la **cola de notificaciones**. |
| Notificación al estudiante (Correo / SMS) | **Cola de mensajes** (+ 3 reintentos + **DLQ**) | Si el proveedor SMS/Correo cae o el trabajador está en otro servidor, la reserva igual se confirma; el mensaje espera en cola, se reintenta hasta 3 veces y si falla pasa a la DLQ. |
| Resultado de cancelación (`Reservas` -> `Pagos`) | **Cola de mensajes** (`reservas.canceladas`) | Si `Pagos` está caído o en otro servidor, el evento persiste en la cola y se procesa cuando `Pagos` esté disponible, sin bloquear la cancelación ni acoplar ambos contextos. |

---

## 3. Contrato REST (`/v1/` y `/v2/`)

| Método | Ruta | Cuerpo (JSON) | Respuestas posibles | Idempotente |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health` | — | `200 OK`, `503 Service Unavailable` | Sí |
| `GET` | `/v1/disponibilidad` | Query: `nodo_id`, `fecha`, `hora` (int) | `200 OK`, `400 Bad Request` | Sí |
| `POST` | `/v1/reservas` | `{"recurso_id", "solicitante_id", "fecha", "hora": 18}` | `201 Created`, `400`, `409 Conflict` | No |
| `GET` | `/v1/reservas/{id}` | — | `200 OK` (`"hora": int`), `404 Not Found` | Sí |
| `GET` | `/v2/disponibilidad` | Query: `nodo_id`, `inicio` (ISO/`HH:MM`), `duracion_min` | `200 OK`, `400 Bad Request` | Sí |
| `POST` | `/v2/reservas` | `{"recurso_id", "solicitante_id", "inicio", "duracion_min"}` + Header `Idempotency-Key` | `201 Created`, `400`, `409 Conflict`, `422 Unprocessable Entity` | **Sí** |
| `GET` | `/v2/reservas/{id}` | — | `200 OK` (`"inicio"`, `"duracion_min"`), `404 Not Found` | Sí |
| `POST` | `/v2/reservas/{id}/cancelar` | `{"recurso_id"}` | `200 OK`, `404`, `409` | No |
| `POST` | `/v2/espera` | `{"recurso_id", "solicitante_id", "inicio", "duracion_min"}` | `201 Created`, `400`, `409` | No |
| `POST` | `/v2/espera/{id_oferta}/aceptar` | `{"recurso_id"}` | `200 OK`, `409 Conflict`, `410 Gone` | No |
| `POST` | `/v2/pagos` | `{"id_reserva", "titular_id", "monto_centavos", "moneda"}` + Header `Idempotency-Key` | `201 Created`, `400`, `422 Unprocessable Entity`, `504` | **Sí** |

**¿Qué cambio entre las dos versiones obligó a crear `/v2/`?**  
El contrato `/v1/` representaba la franja como un entero (`"hora": 18`), asumiendo bloques fijos de 1 hora en punto. Para soportar salas de estudio con bloques de **30, 60 o 90 minutos** que pueden iniciar a la **media hora** (`"inicio": "18:30", "duracion_min": 90`), cambiar el tipo y estructura del payload habría roto las apps móviles viejas que no se actualizarán este semestre. Por eso se creó `/v2/` manteniendo `/v1/` compatible sobre las mismas reservas.

---

## 4. Tabla de Decisiones Arquitectónicas y de Diseño

| Decisión | Requerimiento que la justifica | Alternativa que descartaste | Qué se rompe sin ella | Clases y métodos |
| :--- | :--- | :--- | :--- | :--- |
| **Arquitectura Hexagonal** | RF-28, RNF-01 | Facade acoplada a memoria y print (`ReservaFacade`) | Cambiar memoria por SQLite o cambiar proveedor SMS obliga a reescribir reglas de negocio. | `dominio/`, `casos_de_uso/puertos.py`, `adaptadores/` |
| **Agregado `CalendarioRecurso`** | RF-22, RNF-05 | Validar límite de 2 reservas/día en el caso de uso | Dos solicitudes simultáneas desde dos teléfonos logran una 3ra reserva. | `CalendarioRecurso.validar_agregar()`, `agregar_reserva()`, `cancelar_reserva()` |
| **Agregado `Garantia`** | RF-25, RF-26, RNF-09 | Guardar referencia directa a `Reserva` o escribir desde Reservas | Acopla `Pagos` con `Reservas` y viola la autonomía contable de Finanzas. | `Garantia.reembolsar()`, `retener()`, `PoliticaGarantia.monto_requerido()` |
| **Composite** | RF-19, RNF-06 | Consultas con `isinstance` por Campus/Edificio/Piso/Sala | Agregar el nivel `Ala` el próximo semestre obligaría a reescribir la búsqueda. | `NodoEspacio.buscar_disponibles()`, `ContenedorEspacio`, `RecursoReservable`, `CanchaDivisible` |
| **Observer** | RF-23, RF-24, RNF-07 | Que `CalendarioRecurso` importe y llame directamente a `ListaEspera` y caché | Acopla el agregado de reservas con lista de espera y caché; riesgo de avisar antes de confirmar. | `ObservadorCalendario.al_ocurrir_evento()`, `CalendarioRecurso.suscribir()`, `ListaEspera`, `CacheDisponibilidad` |
| **Caché (`cache-aside`)** | RNF-12, RNF-13 | Consultar siempre la BD primaria o confiar en caché para confirmar | En pico (`400 req/s`) la BD se satura; o si se confirma con caché, hay dobles reservas. | `CacheDisponibilidad.obtener()`, `guardar()`, `al_ocurrir_evento()`, `BuscarEspaciosDisponibles` |
| **Cola de mensajes + DLQ** | RF-29, RNF-09, RNF-11 | Envío síncrono de SMS/Correo y llamada directa a `Pagos` | Si cae el proveedor SMS, fallan las reservas y se pierden avisos; `Reservas` queda acoplado a `Pagos`. | `ColaMensajesMemoria`, `TrabajadorNotificaciones.procesar()`, `ProcesarResultadoCancelacionPagos` |
| **Idempotencia** | RNF-08, RNF-14 | Reintentar `POST` sin `Idempotency-Key` | Pérdidas de respuesta en red provocan triple cobro en la tarjeta del estudiante. | `AlmacenIdempotenciaMemoria`, `PasarelaPagosSimulada.cobrar()`, `InstanciaAPI` |
| **Versionado (`/v1/` y `/v2/`)** | RF-27 | Modificar `/v1/` directamente para aceptar `inicio` y `duracion_min` | La mitad de los estudiantes con la app vieja deja de poder reservar o leer sus reservas. | `InstanciaAPI.manejar_solicitud()` (`/v1/...`, `/v2/...`) |
| **Balanceo de carga** | RNF-10 | Un único servidor de aplicación | Una caída en hora pico deja a toda la universidad sin servicio (como ocurrió a las 7:12). | `BalanceadorCarga.enviar_solicitud()`, `InstanciaAPI.health()` |
| **Clave de partición (`sede_id`)** | Escalabilidad datos (5 años + 2 sedes) | Particionar por `fecha` (hotspot en el día actual) o sin sharding | Crecimiento de 5 años y 2 nuevas sedes satura almacenamiento/índices o requiere *resharding*. | Justificado en Sección 2.3 (no implementado en código) |
| **Réplicas de lectura** | Consultas frecuentes + RNF-13 | Todas las lecturas a la primaria | `400 req/s` de consultas + reportes semanales degradan las escrituras de reservas. | Justificado en Sección 2.4 (no implementado en código) |
