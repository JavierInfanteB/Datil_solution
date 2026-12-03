# Auditoría del MVP de cartera de inversión

Fecha: 3 de diciembre de 2026 · Rama de trabajo: `integracion-mvp` (código en `integracion-mvp-codigo`, pruebas en `pruebas-mvp`)
Contra: caso de negocio "Plataforma de Cartera de Inversión" (RF-01 a RF-12 y 10 criterios de aceptación).

Lectura rápida: **los criterios 1 a 8 cumplen y tienen pruebas; el 9 cumple en lo técnico y espera aprobación y respaldos;
el 10 depende de personas y no se puede cerrar con código.** Abajo, requisito por requisito, con la evidencia y lo que falta.

## 1. Requisitos funcionales

| RF | Qué pide | Dónde está | Pruebas | Falta o límite |
|---|---|---|---|---|
| 01 | Clientes, cuentas, portafolios, instrumentos; acceso por rol y ámbito | usuarios y asignaciones (`modules/admin`, `consultant`, `permissions`), catálogo de instrumentos | `test_permisos_modulos` | Cada cliente tiene **una** cuenta y **un** portafolio; el caso habla de varios |
| 02 | Integrar posiciones, transacciones, saldos, eventos corporativos y datos de mercado, con estado, fecha, origen, validaciones y errores | cargas de precios, movimientos, posiciones y **eventos** (`utils/ingesta`, `db/cargas`, `modules/ingestion`) | `test_ingesta`, `test_cargas_db`, `test_ingestion_api`, `test_eventos`, `test_eventos_api` | Un split se registra y se avisa; aplicarlo a las posiciones es una corrección controlada de operaciones, no automática. Las compras y ventas se hacen en la plataforma, no se cargan |
| 03 | Valorar cartera por fecha de corte con metodología parametrizable y evidencia | `utils/cortes`, `db/valoracion`, metodología `valoracion` versionada | `test_cortes`, `test_cortes_valoracion_db`, `test_valoracion_api` | — |
| 04 | Rendimiento absoluto y relativo con flujos y costos | `utils/rendimiento` (TWR y MWR), `utils/comparacion` | `test_rendimiento`, `test_comparacion`, `test_comparacion_api` | Los **costos de transacción** no se modelan por separado; solo los flujos externos |
| 05 | Perfil de riesgo con historial, fuente, vigencia y consentimiento | `utils/perfil_riesgo`, `db/idoneidad`, `modules/suitability` | `test_perfil_riesgo`, `test_perfiles_db`, `test_idoneidad_api` | — |
| 06 | Compatibilidad cliente-instrumento-operación, con bloqueo o alerta auditados | `utils/idoneidad`, compra en `modules/trading`, excepciones de solo inserción | `test_idoneidad`, `test_idoneidad_api` | — |
| 07 | Monitorear concentración, límites, pérdidas, vencimientos y eventos con umbrales configurables y ciclo de atención | `utils/monitoreo`, `utils/ciclo_alerta`, metodología `limites` | `test_monitoreo`, `test_monitoreo_api`, `test_ciclo_alerta`, `test_eventos_api` | — |
| 08 | Tableros y reportes por tipo de usuario con fecha de corte | `utils/tablero`, `modules/tablero`, `frontend/.../Tablero.jsx`, reporte exportable con huella | `test_tablero`, `test_tablero_api` | — |
| 09 | Consulta histórica y comparación de periodos | `utils/comparacion`, `modules/history` | `test_comparacion`, `test_comparacion_api` | — |
| 10 | Auditoría de accesos, cambios, cálculos, cargas, alertas y acciones; inmutable, consultable y exportable | `utils/audit`, `db/auditoria`, `modules/audit_log`; tablas de evidencia de solo inserción | `test_auditoria_api` y las pruebas de cada módulo | — |
| 11 | Notificar por canales autorizados con preferencias, plantillas, consentimiento y trazabilidad de entrega | `utils/entrega`, `utils/notifications`, `envios_aviso`, preferencia por usuario | `test_entrega`, `test_entrega_api` | La plantilla es una por regla; Telegram no se probó contra el servicio real |
| 12 | Catálogos, metodologías, calendarios, monedas, reglas y parámetros con autorización, vigencia, versionado y responsable | `utils/catalogos` (metodologías), `utils/monedas`, calendario de días inhábiles | `test_catalogos`, `test_catalogs_api`, `test_monedas`, `test_monedas_api` | La autorización es "solo el administrador" con justificación; no se exige que quien propone y quien aprueba sean personas distintas |

## 2. Criterios de aceptación

| # | Criterio | Estado | Evidencia |
|---|---|---|---|
| 1 | Vista consolidada por cliente, cuenta y portafolio con fecha de corte | Cumple, con el límite de una cuenta por cliente (RF-01) | tablero y cartera con `fecha_corte` |
| 2 | Valoración y rendimiento explicables y reproducibles | Cumple | cortes con metodología y versión; `test_cortes`, `test_rendimiento` |
| 3 | Reglas de perfil y elegibilidad consistentes y con evidencia | Cumple | `test_idoneidad*`, `test_perfil_riesgo` |
| 4 | Alertas generadas, notificadas y gestionadas por prioridad y SLA | Cumple | `test_monitoreo*`, `test_ciclo_alerta`, `test_entrega*` |
| 5 | Cada rol solo lo autorizado | Cumple | `test_permisos_modulos` y el 403 de cada API |
| 6 | Datos publicados pasan validación y conciliación | Cumple | `test_conciliacion`, `test_reconciliation_api`, `test_publicacion_api` |
| 7 | Reportes y tableros para decidir y operar | Cumple | `test_tablero*`; recorrido real en el navegador con los tres roles |
| 8 | Integraciones con errores, reintentos, idempotencia y monitoreo | Cumple | `test_reintentos`, `test_incidentes*`, `test_integraciones_api`; cargas idempotentes por huella |
| 9 | Seguridad, privacidad, disponibilidad, rendimiento y auditoría aprobados | **Cumple en lo técnico; sin aprobación ni respaldos** | `docs/objetivos-de-servicio.md`, `test_objetivos_servicio` |
| 10 | Usuarios clave validan y firman | **No se puede cerrar con código** | depende de las personas |

## 3. Pendientes reales

1. Firma y aceptación de usuarios clave (criterio 10) y aprobación de los objetivos de servicio (criterio 9).
2. Respaldos programados y ensayo de restauración; política de retención; cifrado del volumen y TLS en el despliegue.
3. Varias cuentas y portafolios por cliente (hoy una).
4. Costos de transacción en el rendimiento.
5. Separar quien propone y quien aprueba un cambio de metodología o de moneda.
6. Prueba de carga con usuarios concurrentes.

## 4. Calidad del código nuevo

Se usó `ub-mode`. Sus herramientas (`crapper`, `dryer`, `mutator`) son de Clojure y este proyecto es Python, así que se usaron
equivalentes y se dice cuáles:

| Idea | Herramienta usada | Resultado |
|---|---|---|
| CRAP por función | `radon` (complejidad) y `coverage` (suite completa) | ver abajo |
| Duplicación | `pylint` (`duplicate-code`, bloques de 7 líneas o más) | sin bloques duplicados. Es una comprobación de texto, menos fina que `dryer` |
| Mutación | mutador propio de operadores (`==`/`!=`, `<`/`<=`, `and`/`or`, `True`/`False`, `+`/`-`, enteros) sobre los módulos puros nuevos | ver abajo |

**CRAP (radon + coverage, suite completa):** de 375 funciones del código cambiado, 55 quedaron en CRAP 10 o más; 26 eran código nuevo y se partieron las más complejas (`mwr`, validadores de catálogos, lectura y validación de cargas, monedas, saldos, filtros de auditoría). Quedan funciones nuevas con complejidad 10 a 14 y cobertura completa (validadores planos) y deuda previa a este trabajo sin tocar (`sell_asset`, `feed`, `yahoo_api`, `report.build`, etc.).

**Mutación (corrida final, mutador propio):**
- utils/monedas.py: mutantes=19 muertos=19 sobreviven=0 (tras agregar pruebas de frontera)
- utils/tablero.py: mutantes=26 muertos=25 sobreviven=1
- utils/integraciones.py: mutantes=17 muertos=16 sobreviven=1 (equivalente: `_ORDEN` 2→3 no cambia el orden)
- utils/entrega.py: mutantes=6 muertos=6 sobreviven=0
- utils/monitoreo.py: mutantes=44 muertos=32 sobreviven=12
- utils/ingesta.py: mutantes=101 muertos=53 sobreviven=48
- utils/rendimiento.py: mutantes=87 muertos=38 sobreviven=49

Los sobrevivientes son fronteras sin prueba (por ejemplo longitud del nombre de moneda, umbral exacto de fallas, `0`/`1` por omisión) y **siguen vivos en `monitoreo`, `ingesta`, `rendimiento` y `tablero`** (los de `monedas` e `integraciones` ya se mataron): es trabajo pendiente. Un primer intento dio resultados falsos por bytecode obsoleto; se corrigió el mutador (`-I -B`) y se repitió.

## 5. Cómo correr todo

```
cd backend
# base desechable (las pruebas BORRAN su esquema `datil`)
set TEST_DB_NAME=datil_db TEST_DB_HOST=127.0.0.1 TEST_DB_PORT=8098 POSTGRES_USER=datil_owner POSTGRES_PASSWORD=...
python -I tests/test_<nombre>.py
```

Sin `TEST_DB_NAME` las pruebas con PostgreSQL se saltan y corren solo las puras.
