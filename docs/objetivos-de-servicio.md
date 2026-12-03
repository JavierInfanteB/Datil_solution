# Objetivos de servicio de Datil (criterio de aceptación 9)

El caso de negocio pide "definir SLA, ventanas de mantenimiento, recuperación ante fallos y continuidad" y "tiempos objetivo
para consultas, valoración, cargas masivas, tableros y generación de reportes según volúmenes esperados". Este documento
fija esos objetivos y dice, para cada uno, cómo se comprueba y qué falta.

**Estado:** propuesta técnica. El criterio 9 habla de requisitos "aprobados": los números de abajo los propone el equipo
técnico y **los aprueba el responsable del negocio**; mientras no lo haga, el criterio queda cumplido en lo técnico pero no
firmado.

## 1. Volumen de referencia

| Concepto | Volumen |
|---|---|
| Clientes con corte guardado | 500 |
| Clientes de un consultor | 200 |
| Alertas de monitoreo abiertas | 1,000 |
| Archivo de carga | 5,000 filas (el máximo que acepta el sistema) y 2 MB |

Si el negocio espera más, se vuelven a correr las pruebas con el volumen nuevo (cambia una constante) y se ajustan los objetivos.

## 2. Tiempos objetivo y cómo se comprueban

Las pruebas están en `backend/tests/test_objetivos_servicio.py` y corren contra PostgreSQL real. Miden la aplicación y su SQL en
el servidor de pruebas, **sin red ni navegador**: el tiempo que ve una persona es ese más su red. Las cifras medidas son de una
corrida en el equipo de desarrollo y sirven como referencia, no como garantía de producción.

| Operación | Objetivo | Medido |
|---|---|---|
| Tablero del administrador (500 clientes) | ≤ 2.0 s | 0.07 s |
| Tablero del consultor (200 clientes) | ≤ 2.0 s | 0.06 s |
| Exportación del tablero con huella (500 clientes) | ≤ 3.0 s | 0.06 s |
| Carga masiva de 5,000 filas | ≤ 10 s | 2.7 s |
| Misma carga repetida (idempotente, no duplica) | ≤ 3 s | 0.05 s |
| Estado de salud (`/api/health`) con la base arriba | ≤ 0.5 s | 0.01 s |
| Estado de salud con la base caída | responde 503 `degraded` en ≤ 5 s | < 0.01 s |

Lo que **no** se midió, a propósito: la valoración de una cartera en vivo y el reporte de un cliente dependen de los precios
de Yahoo Finance y de Banxico (red externa, con reintentos y vigilancia), así que su tiempo lo manda el proveedor. Para
cuidarlos existe el estado de integraciones (tasa de fallas en 24 h, incidentes y aviso a administradores) y el corte de
valoración guardado, que el tablero usa para no depender del proveedor.

La carga masiva inserta fila por fila; con 5,000 filas cumple con holgura. Si el volumen esperado sube a decenas de miles de
filas por archivo, conviene cambiarla a inserción por lote antes de subir el límite.

## 3. Disponibilidad

| Concepto | Propuesta |
|---|---|
| Disponibilidad mensual de la API | 99.5 % en horario de operación (lunes a viernes, 8:00–20:00, hora del centro de México), medida con `/api/health` |
| Ventana de mantenimiento | domingos de 2:00 a 6:00; los cambios de esquema se aplican con las migraciones versionadas (`database/schema`) y avisan antes |
| Si la base cae | la API responde 503 con mensaje controlado, sin detalles internos; `/api/health` pasa a `degraded` con 503, listo para el healthcheck del despliegue (el compose del repositorio solo vigila la base, no la API) |
| Si un proveedor de mercado cae | se reintenta una vez, se registra, se abre un incidente al cruzar el umbral de la metodología de límites y se avisa a los administradores; el tablero sigue con el último corte guardado |

Comprobado por prueba: salud con la base arriba y caída, y error controlado sin rastro técnico en una consulta con la base caída
(la base caída se **simula**; no se apagó un servidor real).

## 4. Recuperación y continuidad

| Concepto | Objetivo propuesto | Estado |
|---|---|---|
| Pérdida máxima de datos (RPO) | 24 h | **Falta**: el repositorio no trae respaldos programados de la base. Hay que activar `pg_dump` diario (o respaldo del volumen) en el entorno de despliegue |
| Tiempo de recuperación (RTO) | 4 h | **Falta**: depende del respaldo anterior; no se ha ensayado una restauración |
| Reconstruir el esquema desde cero | minutos | Cumple: las migraciones numeradas levantan el esquema completo y se ejecutan en cada prueba |
| Evidencia que no se puede reescribir | siempre | Cumple: las tablas de evidencia son de solo inserción (permisos y disparadores) |

Para dar el criterio por cumplido en continuidad falta **ensayar una restauración** desde un respaldo real y anotar cuánto
tardó. No se afirma aquí porque no se hizo.

## 5. Seguridad, privacidad y auditoría: dónde está cada requisito

| Requisito | Dónde se cumple |
|---|---|
| Autenticación robusta | sesión con vencimiento (8 h, inactividad configurable), segundo factor, contraseñas con hash |
| Autorización por roles y mínimo privilegio | roles administrador/consultor/usuario y permisos por módulo; la aplicación se conecta con un usuario de base que solo puede lo que `R__seguridad_permisos.sql` le concede |
| Segregación de funciones | el consultor solo ve a sus clientes asignados y cada rol tiene sus permisos. De cada versión de metodología y de moneda queda quién la creó (y, en metodologías, quién la aprobó), pero **no se exige** que sean personas distintas: falta |
| Cifrado en reposo | los datos personales de contacto (chat de Telegram) se cifran con AES-256-GCM con clave fuera de la base. El resto de la base **no** está cifrado a nivel de columna: depende del cifrado del disco/volumen en el despliegue |
| Cifrado en tránsito | lo da el proxy o túnel que publica el sitio (HTTPS); la aplicación no termina TLS |
| Trazabilidad de accesos y cambios | `auditoria_general` (quién, qué, cuándo, antes y después) y tablas de evidencia de solo inserción (envíos de aviso, incidentes, eventos, metodologías, monedas) |
| Retención y eliminación | **Falta** una política de retención aprobada; hoy nada se borra |
| Consentimiento | el perfil de riesgo guarda el consentimiento y su fecha; falta el aviso de privacidad formal firmado por el negocio |

## 6. Lo que queda abierto

1. Aprobación de estos números por el responsable del negocio.
2. Respaldo programado y ensayo de restauración (RPO/RTO).
3. Política de retención y eliminación de datos.
4. Cifrado en reposo de toda la base (volumen cifrado) y TLS en el despliegue.
5. Prueba de carga con usuarios concurrentes; las pruebas de arriba miden una petición a la vez.
