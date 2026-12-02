# Documentación Integral del Proyecto: Plataforma de Cartera de Inversión (Dátil Solutions)

Este documento detalla la arquitectura, el diseño conceptual, las decisiones tecnológicas, las formulaciones matemáticas y la justificación técnica de cada componente implementado para la **Plataforma Integral de Cartera de Inversión** de **Dátil Solutions**, en estricto cumplimiento con el Business Case (`EjemploClase_cartera_inversion.pdf`).

---

## 1. Resumen Ejecutivo y Propósito del Sistema

### 1.1 El Problema de Negocio
En las instituciones financieras y bancarias tradicionales, la administración de inversiones suele enfrentarse a retos operativos críticos:
- **Dispersión de información:** Posiciones, saldos y precios fragmentados entre sistemas core, custodios y proveedores de mercado (Banxico, BMV, BIVA, Yahoo Finance, etc.).
- **Inconsistencia en valoraciones:** Retrasos en el cálculo del valor neto de las carteras y falta de reproducibilidad en las cifras reportadas al cliente.
- **Riesgo regulatorio y de idoneidad (*Suitability*):** Oferta de productos inadecuados para el perfil del cliente o falta de evidencia auditable al momento de recomendar o ejecutar operaciones.
- **Supervisión reactiva:** Falta de monitoreo automatizado sobre concentración en emisores, caídas de mercado (*drawdown*) o vencimiento de bonos.
- **Falta de trazabilidad:** Dificultad para reconstruir quién realizó una operación, con qué reglas y con qué precios de mercado en una fecha pasada.

### 1.2 La Solución Construida
Se implementó una **plataforma web modular, segura y multi-rol** que centraliza la administración, valuación Mark-to-Market, cálculo de rendimientos (TWR y MWR/XIRR), validación de idoneidad pre-transacción, monitoreo de límites con alertas proactivas, auditoría inmutable en base de datos y un asistente financiero inteligente (Chatbot IA), todo bajo una arquitectura contenerizada y lista para producción.

---

## 2. Decisiones de Arquitectura y Selección Tecnológica (*El Por Qué*)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                       CAPA DE EXPERIENCIA (FRONTEND)                        │
│   React 19 + TypeScript + Vite + Tailwind CSS + Recharts + Zustand Store   │
│   • 7 Tableros por Rol  • Cierre por Inactividad (5 min)  • Chatbot IA     │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ HTTPS / JSON / Bearer JWT
┌──────────────────────────────────────▼──────────────────────────────────────┐
│                        CAPA DE SERVICIOS (BACKEND)                          │
│               Python 3.12 + FastAPI + Pandas/Polars + Pydantic v2           │
│   • Auth & RBAC (7 Roles)          • Valuación Mark-to-Market (Act/365)     │
│   • Ingesta Batch & Conciliación   • Rendimientos TWR / MWR (XIRR)          │
│   • Motor de Idoneidad (Suitability)• Monitoreo de Concentración & SLAs     │
│   • Asistente Financiero IA        • Interceptor de Auditoría Inmutable     │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ Conexión Asíncrona (AsyncPG / ACID)
┌──────────────────────────────────────▼──────────────────────────────────────┐
│                    CAPA DE ALMACENAMIENTO (POSTGRESQL 15)                   │
│   • Tipos NUMERIC(18, 6) & (18, 4)   • 20 Enums Nativos                     │
│   • Índices B-Tree & Restricciones   • Trigger PL/pgSQL Inmutable en Auditoría│
└─────────────────────────────────────────────────────────────────────────────┘
```

### 2.1 Backend: Python 3.12 + FastAPI + Pandas + SQLAlchemy 2.0 Async
- **¿Por qué Python?** Es el estándar indiscutible en la industria cuantitativa y financiera para el procesamiento vectorial de series de tiempo, valuación de derivados/bonos y resolución de ecuaciones no lineales (como el cálculo de TIR / XIRR).
- **¿Por qué FastAPI?** Ofrece rendimiento asíncrono ultra alto (comparable a Node.js o Go), tipado estricto con Pydantic v2 (evitando errores de conversión de datos) y documentación interactiva Swagger/OpenAPI autogenerada.
- **¿Por qué SQLAlchemy 2.0 en modo Asíncrono (`asyncpg`)?** Permite gestionar cientos de conexiones concurrentes de lectura/escritura hacia PostgreSQL sin bloquear el bucle de eventos del servidor, garantizando transaccionalidad ACID y soporte nativo de bloqueos pesimistas (`with_for_update`).
- **¿Por qué Pydantic v2 con validación estricta (`extra="forbid"`)?** En sistemas financieros, cualquier campo desconocido o mal formateado en un payload debe ser rechazado de inmediato para evitar inyecciones o alteraciones no deseadas.

### 2.2 Frontend: React 19 + TypeScript + Vite + Tailwind CSS + Recharts
- **¿Por qué React 19 + TypeScript?** Garantiza un tipado estático 100% libre de errores entre los contratos de la API y los componentes visuales.
- **¿Por qué Vite?** Tiempos de arranque y construcción instantáneos en comparación con herramientas tradicionales como Webpack.
- **¿Por qué Recharts?** Librería declarativa basada en SVG que permite renderizar gráficos financieros interactivos (donas de asignación, áreas de evolución histórica y barras comparativas contra Benchmark) con renderizado óptimo y accesibilidad.
- **¿Por qué Zustand (Auth Store en memoria)?** Por seguridad bancaria contra ataques XSS, los tokens JWT **nunca se almacenan en `localStorage` ni `cookies` legibles por JavaScript**; se mantienen únicamente en la memoria volátil de la aplicación.

### 2.3 Base de Datos: PostgreSQL 15 con Precisión Numérica e Inmutabilidad
- **¿Por qué PostgreSQL?** Soporta tipos nativos `NUMERIC(18, 4)` para saldos monetarios y `NUMERIC(18, 6)` para precios, cantidades y tipos de cambio, eliminando por completo los errores de redondeo de punto flotante binario (`float`).
- **¿Por qué Claves Foráneas con política `RESTRICT`?** En un sistema financiero nunca se permite borrado en cascada (`CASCADE`); todo registro financiero histórico debe preservarse intacto.
- **¿Por qué Trigger Nativo PL/pgSQL en `audit_logs`?** Para garantizar inmutabilidad absoluta: la base de datos rechaza automáticamente cualquier intento de `UPDATE`, `DELETE` o `TRUNCATE` en la tabla de bitácora, incluso si un administrador intentara modificarla directamente en SQL.

### 2.4 DevOps & Seguridad: Docker con Principio de Menor Privilegio
- **Imágenes públicas basadas en Red Hat UBI 9 y Alpine:** Garantizan estabilidad empresarial, ligereza y compatibilidad nativa con arquitecturas ARM64 (Apple Silicon) y x86_64.
- **Contenedores no-root:** Los procesos corren bajo usuarios sin privilegios (UID 1001 para la aplicación y UID postgres para la BD).
- **Aislamiento de Red:** Los servicios se comunican dentro de una red interna bridge (`cartera_net`) y los puertos solo se publican en la interfaz local de loopback (`127.0.0.1`), nunca en interfaces abiertas (`0.0.0.0`).

---

## 3. Matriz de Roles y Control de Acceso (RBAC)

El sistema implementa 7 perfiles de usuario perfectamente segregados (cumpliendo con el requerimiento **RF-08** y la sección 5 del Business Case):

| Rol | Código del Sistema | Responsabilidad & Alcance Visual |
| :--- | :--- | :--- |
| **1. Cliente Inversionista** | `CLIENT` | Vista exclusiva de sus propias carteras, saldos consolidados en MXN/USD, gráfico de asignación por clase de activo, rendimiento histórico, movimientos y asistente IA. |
| **2. Asesor Financiero** | `ADVISOR` | Visión integral de los clientes que tiene asignados, estado de salud de carteras, evaluación de idoneidad pre-operación y aplicación de cuestionarios de perfil de riesgo. |
| **3. Operaciones / Back Office** | `OPERATIONS` | Ingesta batch de transacciones, precios de mercado y FX (CSV/JSON), disparador manual de valuación y ejecución de conciliaciones de saldos. |
| **4. Riesgos y Cumplimiento** | `RISK_COMPLIANCE` | Monitoreo transversal de límites de concentración (emisor, sector, divisa), registro de brechas de idoneidad, atención de alertas y control de SLAs. |
| **5. Administrador de Inversiones** | `PORTFOLIO_MANAGER` | Análisis de rendimiento multicartera, comparación contra benchmarks autorizados (ej. IPC / S&P 500) y desglose de instrumentos contribuyentes y detractores. |
| **6. Auditoría / Control Interno** | `AUDITOR` | Consulta de sólo lectura de la bitácora inmutable de eventos, inspección de diferencias JSON (estado anterior vs nuevo), insumos de cálculo y exportación a CSV/JSON. |
| **7. Administrador del Sistema** | `SYSTEM_ADMIN` | Gestión de catálogos maestros, divisas, calendarios bursátiles, instrumentos financieros, administración de usuarios y configuración de parámetros. |

### 3.1 Seguridad de Sesión y Cierre Automático por Inactividad
- **Temporizador de Inactividad (5 Minutos):** En cumplimiento con estándares de seguridad bancaria, el frontend monitorea eventos del usuario (`mousemove`, `keydown`, `scroll`, `touchstart`). Si transcurren 300 segundos sin actividad, la sesión se destruye en memoria y se redirige a `/login?reason=inactivity`.
- **Criptografía de Contraseñas:** Se utiliza `bcrypt` con factor de coste 12 y verificación en tiempo constante (protección contra ataques de temporización).
- **Cabeceras de Seguridad HTTP:** Middleware que inyecta automáticamente `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Strict-Transport-Security` y `Cache-Control: no-store`.

---

## 4. Módulos Funcionales y Formulación Cuantitativa

### 4.1 Módulo de Valuación Mark-to-Market (RF-03)
Calcula el valor de mercado de cada posición y de la cartera total para cualquier fecha y hora de corte $T$.

#### Formulación Matemática:
1. **Valor de Mercado de una Posición ($VM_i$):**
   $$VM_i(T) = Q_i(T) \times P_i(T) \times FX(C_i \to C_{base}, T) + I_{dev}(T)$$
   - $Q_i(T)$: Cantidad o títulos de la posición al corte $T$.
   - $P_i(T)$: Precio de cierre oficial en la moneda del instrumento $C_i$.
   - $FX(C_i \to C_{base}, T)$: Tipo de cambio oficial al corte $T$ (con soporte de triangulación/pivot si no existe par directo).
   - $I_{dev}(T)$: Intereses devengados no cobrados para instrumentos de deuda (Bonos M) calculados mediante convención **Act/365**:
     $$I_{dev}(T) = Q_i \times \text{Valor Nominal} \times \text{Tasa Cupón} \times \frac{T - T_{\text{último cupón}}}{365}$$

2. **Valor Total Consolidado del Portafolio ($V_{total}$):**
   $$V_{total}(T) = \sum_{i=1}^N VM_i(T) + \sum_{c} \text{Efectivo}_c(T) \times FX(c \to C_{base}, T)$$

3. **Ponderación de un Activo ($w_i$):**
   $$w_i(T) = \frac{VM_i(T)}{V_{total}(T)} \times 100\%$$

*Garantía de Reproducibilidad:* Cada corrida genera un registro inmutable en `valuation_snapshots` y `valuation_positions` con sello de versión metodológica (`v1.0.0-PRO-RATA`) y respaldo de los precios e insumos exactos utilizados.

---

### 4.2 Módulo de Rendimientos y Análisis de Periodos (RF-04, RF-09)

#### 1. Rendimiento Absoluto (P&L):
$$\text{P&L Absoluto}(T_0, T_1) = V_{total}(T_1) - V_{total}(T_0) - \text{Flujos Netos}(T_0, T_1)$$
Donde los Flujos Netos corresponden a aportaciones (depósitos) menos retiros externos. El sistema además desglosa:
$$\text{P&L Absoluto} = \text{P&L Realizado} + \text{Ingresos (Cupones/Dividendos)} + \text{Costos/Comisiones} + \Delta\text{P&L No Realizado}$$

#### 2. Time-Weighted Return (TWR) - Rendimiento Ponderado por Tiempo:
Mide la habilidad de gestión de inversiones eliminando el efecto distorsionador de las entradas y salidas de efectivo del cliente.
- Se divide el periodo en $M$ subperiodos delimitados por cada fecha en que ocurrió un flujo de caja $C_k$:
  $$R_k = \frac{V(t_k) - (V(t_{k-1}) + C_{k-1})}{V(t_{k-1}) + C_{k-1}}$$
- Se componen geométricamente los rendimientos de cada subperiodo:
  $$R_{TWR}(T_0, T_1) = \prod_{k=1}^M (1 + R_k) - 1$$
- **Anualización (para periodos $\ge 365$ días):**
  $$R_{TWR, \text{anualizado}} = (1 + R_{TWR})^{\frac{365}{\text{días}}} - 1$$

#### 3. Money-Weighted Return (MWR / XIRR) - Tasa Interna de Retorno:
Refleja el rendimiento financiero real experimentado por el cliente considerando el momento exacto en que ingresó o retiró dinero. Se calcula encontrando la tasa $r$ que hace cero el valor presente neto:
$$V(T_1) = \sum_{k=0}^{M} C_k \cdot (1 + r)^{\frac{T_1 - t_k}{365}}$$
Implementado en `finance_math.py` mediante solver numérico con límites de seguridad y tolerancia $10^{-7}$.

---

### 4.3 Módulo de Idoneidad (*Suitability*) y Perfilamiento de Riesgo (RF-05, RF-06)

#### 1. Cuestionario de Evaluación (0 a 100 Puntos):
Evalúa 5 dimensiones cuantitativas (objetivo, tolerancia a pérdidas, reacción a caídas, estabilidad de ingresos y experiencia previa) asignando una categoría de riesgo:
- **Conservador (1 - 20 pts):** Enfoque en preservación de capital y liquidez inmediata.
- **Moderado (21 - 40 pts):** Crecimiento estable con mínima volatilidad.
- **Balanceado (41 - 60 pts):** Equilibrio entre renta fija y renta variable.
- **Crecimiento (61 - 80 pts):** Mayor exposición a acciones y fondos indizados.
- **Agresivo (81 - 100 pts):** Alta tolerancia al riesgo, derivados y activos volátiles.

*Topes Prudenciales Automáticos:* Aunque la puntuación sea alta, el sistema degrada la categoría si el horizonte es menor a 3 años, la necesidad de liquidez es alta o el conocimiento es novato.

#### 2. Matriz de Elegibilidad y Reglas de Control Pre-Transacción:
| Perfil de Riesgo | Clases de Activo Permitidas | Máx. Renta Variable | Máx. Derivados / Alternativos | Máx. Ilíquidos |
| :--- | :--- | :---: | :---: | :---: |
| **Conservador** | Deuda Gub (CETES, Bonos M), Efectivo | 10% | 0% (Prohibido) | 0% |
| **Moderado** | Deuda Gub, Bonos Corp Calificados, Fondos Deuda | 25% | 0% (Prohibido) | 5% |
| **Balanceado** | Renta Fija, ETFs globales, Acciones alta capitalización | 50% | 5% | 10% |
| **Crecimiento** | Acciones locales/globales, ETFs sectoriales, Deuda | 80% | 15% | 20% |
| **Agresivo** | Todas las clases de activo incluyendo Derivados | 100% | 30% | 35% |

#### 3. Política de Bloqueos (*Hard Blocks*) vs Advertencias (*Soft Warnings*):
- **Bloqueo Duro (*Hard Block*):** Operación prohibida insalvable. Aplica si el activo está en la lista de activos restringidos del cliente, si un cliente Conservador intenta comprar derivados o si el perfil de riesgo no está registrado/activo.
- **Advertencia Superable (*Soft Warning*):** Aplica si una compra excede la asignación máxima de renta variable o el horizonte. Requiere que el asesor registre una justificación por escrito y adjunte el consentimiento firmado del cliente, detonando un evento de auditoría `SUITABILITY_OVERRIDE`.

---

### 4.4 Módulo de Monitoreo Proactivo de Riesgos y Alertas (RF-07, RF-11)
El motor de riesgos evalúa continuamente las carteras tras cada valuación o movimiento:
1. **Límite de Concentración por Emisor Privado:** Máximo $15\%$ del valor de la cartera en un solo emisor corporativo (la deuda gubernamental como CETES/Bonos M está exenta).
2. **Límite de Concentración Sectorial:** Máximo $35\%$ en un solo sector económico (tecnología, financiero, energía, etc.).
3. **Límite de Exposición a Divisa Extranjera:** Máximo $25\%$ en activos en moneda extranjera no cubierta para carteras en MXN.
4. **Alerta de Drawdown Crítico:** Se detona alerta `CRITICAL` si el valor actual cae $\ge 10\%$ respecto al máximo histórico (*Peak Value*) de la cartera.
5. **Avisos de Vencimiento de Bonos:** Notificaciones programadas a **30, 15 y 3 días** antes del vencimiento de títulos de deuda.
6. **Vigencia del Perfil de Riesgo:** Notificación de vencimiento anual a los 335 días (30 días antes del vencimiento formal de 365 días).

*Gestión de SLAs:* Cada alerta tiene un nivel de severidad y plazo máximo de atención (`CRITICAL`: 4 horas, `WARNING`: 24 horas, `INFO`: 72 horas).

---

### 4.5 Módulo de Asistente Financiero Inteligente (Chatbot IA) (Requerimiento 6)
- **Componente Visual (`AIChatDrawer.tsx`):** Drawer interactivo flotante accesible en todas las vistas con selector de prompts rápidos.
- **Consultas en Tiempo Real:** El asistente reconoce preguntas en lenguaje natural sobre:
  - Saldo y patrimonio consolidado (obtenido de las cifras reales de la cartera seleccionada).
  - Rendimientos YTD, TWR y P&L no realizado.
  - Explicación de conceptos financieros clave (CETES, Bonos M, TWR, MWR/XIRR, Idoneidad, Perfiles).
  - Canalización con el asesor humano asignado ante solicitudes de atención personalizada.
- **Arquitectura Segura y Modo Fallback:** Funciona con proveedores LLM externos (compatible con watsonx / OpenAI API) o en modo determinista local sin exponer jamás datos confidenciales (PII).

---

### 4.6 Módulo de Ingesta Batch y Conciliación (RF-02)
- **Ingesta Masiva:** Soporta archivos CSV (con autodetección de delimitadores `,`, `;`, `\t`, `|`, formato BOM y validación de tipos) y cargas directas en JSON.
- **Idempotencia:** Cada lote genera un hash SHA-256 del archivo; si un lote ya fue procesado, se rechaza con error 409 para evitar duplicidad de transacciones.
- **Actualización de Posiciones:** Aplica el método de **Costo Promedio Ponderado** bajo bloqueo de filas (`with_for_update`) con validación estricta para impedir saldos negativos (prohibición de ventas en corto no autorizadas).
- **Motor de Conciliación:** Reejecuta el historial de transacciones y compara la cantidad teórica contra las posiciones vivas, detectando discrepancias (`QUANTITY_MISMATCH`, `MISSING_POSITION`, `ORPHAN_POSITION` o `COST_MISMATCH`).

---

### 4.7 Módulo de Auditoría Inmutable (RF-10)
- **Cobertura:** Registra inicios de sesión (exitosos y fallidos con hash de correo para privacidad), creación/modificación/baja de registros, ejecuciones de valuación, cargas masivas y anulaciones de idoneidad (*overrides*).
- **Estructura del Registro:** Actor, Rol, Dirección IP, Acción, Entidad, Identificador, Snapshot de estado anterior, Snapshot de estado nuevo, Insumos de cálculo y Marca temporal UTC.
- **Exportación Segura:** Endpoint `/api/v1/audit-logs/export` compatible con CSV/JSON que sanitiza caracteres especiales (`=`, `+`, `-`, `@`) para neutralizar ataques de inyección de fórmulas en Microsoft Excel.

---

## 5. Estructura del Código y Organización de Archivos

```
.
├── backend/                             # API Backend en Python FastAPI
│   ├── alembic/                         # Migraciones de base de datos PostgreSQL
│   │   └── versions/                    # 0001_initial_schema, 0002_ingestion, 0003_weight
│   ├── app/
│   │   ├── api/v1/endpoints/            # Endpoints REST (auth, audit, clients, portfolios,
│   │   │                                # valuation, performance, risk, alerts, ai, etc.)
│   │   ├── core/                        # Configuración, seguridad bcrypt/JWT, auth RBAC, headers
│   │   ├── db/                          # Sesión asíncrona, Base declarativa y seed.py
│   │   ├── models/                      # Modelos SQLAlchemy 2.0 (20 enums, 15 tablas)
│   │   ├── schemas/                     # Validación de esquemas Pydantic v2
│   │   └── services/                    # Lógica de negocio (finance_math, valuation_engine,
│   │                                    # performance_service, risk_service, ai_service, etc.)
│   ├── tests/                           # Suite de 65 pruebas unitarias e integración (Pytest)
│   ├── requirements.txt                 # Dependencias productivas
│   └── requirements-dev.txt             # Dependencias de desarrollo y testing
│
├── frontend/                            # Portal Web en React 19 + TypeScript + Vite
│   ├── src/
│   │   ├── components/                  # Componentes UI (Navbar, Sidebar, KPICard, charts,
│   │   │                                # AIChatDrawer, RiskQuestionnaireModal, etc.)
│   │   ├── layouts/                     # AppLayout con temporizador de inactividad (5 min)
│   │   ├── lib/                         # Cliente API, formateadores de moneda/porcentaje, hooks
│   │   ├── pages/                       # 8 Vistas por rol (LoginPage, ClientPortal, AdvisorDashboard,
│   │   │                                # OperationsConsole, RiskComplianceDesk, AuditorConsole, etc.)
│   │   └── store/                       # Zustand Auth Store (gestión de sesión en memoria)
│   ├── package.json                     # Dependencias (Recharts, Lucide, Tailwind 4, etc.)
│   └── vite.config.ts                   # Configuración del servidor de desarrollo
│
├── docker/                              # Dockerfiles optimizados no-root
│   ├── backend.Dockerfile               # Python 3.12 (Red Hat UBI 9)
│   ├── frontend.Dockerfile              # Node.js 22 (Red Hat UBI 9)
│   └── db.Dockerfile                    # PostgreSQL 15 (Alpine)
│
├── docs/                                # Documentación de arquitectura y metodologías
├── docker-compose.yml                   # Orquestación de servicios en red privada
├── .env.example                         # Plantilla de variables de entorno seguras
└── README.md                            # Guía rápida de inicio y credenciales
```

---

## 6. Verificación de Calidad y Pruebas Automatizadas

El proyecto incluye **65 pruebas unitarias y de integración** en `backend/tests/` ejecutadas con `pytest`:
- **`test_finance_math.py` (22 tests):** Valida la resolución de tipos de cambio (directo, inverso, pivot), cálculo de intereses devengados Act/365, costo promedio ponderado de posiciones, TWR con flujos intermedios y convergencia de XIRR.
- **`test_auth_security.py` (16 tests):** Valida el hashing bcrypt, expiración y firma de tokens JWT, control de acceso de los 7 roles y middleware de cabeceras HTTP de seguridad.
- **`test_suitability_risk.py` (14 tests):** Valida el scoring del cuestionario (0-100), topes prudenciales, vigencia de 365 días, matriz de idoneidad, límites de concentración por emisor/sector y detección de drawdowns.
- **`test_ingestion_reconciliation.py` (13 tests):** Valida el parseo de CSV/JSON, autodetección de delimitadores, idempotencia de transacciones duplicadas y detección de excepciones de conciliación.

---

## 7. Guía de Ejecución Rápida

```bash
# 1. Configurar variables de entorno
cp .env.example .env

# 2. Levantar la plataforma completa en Docker
docker compose up -d --build

# 3. Aplicar migraciones y cargar catálogos / datos de prueba
docker compose exec backend alembic upgrade head
docker compose exec -e SEED_DEMO_PASSWORD="DemoPassword123!" backend python -m app.db.seed

# 4. Ejecutar la suite de pruebas
docker compose exec backend pytest -v -o cache_dir=/tmp/.pytest_cache
```

### URLs de Acceso:
- **Portal Web:** `http://localhost:5173`
- **Documentación Swagger API:** `http://localhost:8000/docs`
- **Contraseña para todos los usuarios demo:** `DemoPassword123!`
