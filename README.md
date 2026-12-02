# Plataforma de Cartera de Inversión (Dátil Solutions)

Una plataforma integral y segura para la administración, valuación a mercado (Mark-to-Market), cálculo de rendimientos (TWR / MWR / XIRR), monitoreo de límites de riesgo e idoneidad normativa, y generación de pistas de auditoría inmutables para carteras de inversión multiactivo.

---

## 1. Visión General del Sistema

La **Plataforma de Cartera de Inversión** está diseñada bajo estándares institucionales para dar servicio a **7 perfiles de usuario** diferenciados mediante un portal web moderno y una API RESTful de alto rendimiento en FastAPI:

- **Motor Financiero Vectorizado**: Valuación Mark-to-Market diaria e histórica, devengo de cupones (Act/365), conversión multimoneda (FX directos, inversos y pivote), y cálculo de P&L realizado/no realizado.
- **Métricas de Rendimiento Compuestas**: Time-Weighted Return (TWR) con corte exacto en flujos de efectivo y Money-Weighted Return (MWR / XIRR) mediante resolución híbrida Newton-Raphson / Bisección.
- **Motor de Idoneidad y Perfilamiento de Riesgo (RF-05, RF-06)**: Cuestionario ponderado 0-100, topes prudenciales automáticos, y validación pre-transaccional (Bloqueos Duros vs Advertencias con Override de Asesor).
- **Monitoreo Continuo de Límites y Alertas (RF-07, RF-11)**: Detección de concentración por emisor privado, sector, divisa e ilíquidos; alertas de drawdown (>10%) y vencimientos de bonos (30, 15, 3 días).
- **Ingesta y Conciliación Automatizada (RF-02)**: Carga por lotes (CSV/JSON) idempotente (SHA-256) y conciliación cronológica de posiciones teóricas vs reales.
- **Pista de Auditoría Inmutable (RF-10)**: Registro criptográfico e inalterable de cada evento, cambio de estado (diffs antes/después) y parámetros de cálculo.
- **Asistente de Inteligencia Artificial**: Generación de resúmenes ejecutivos de desempeño y explicaciones en lenguaje natural de alertas de riesgo.

---

## 2. Pila Tecnológica

| Componente | Tecnología | Propósito |
| :--- | :--- | :--- |
| **Backend API** | Python 3.11+, FastAPI, Pydantic v2 | Endpoints REST, validación estricta y schemas OpenAPI. |
| **Motor Cuantitativo** | Python, Pandas, NumPy | Matemáticas financieras, TWR sub-period compounding, XIRR solver. |
| **Persistencia** | PostgreSQL 15, SQLAlchemy 2.0 (Async), Alembic | Esquema relacional con precisión `NUMERIC(18,6)` e índices time-series. |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS | Portal multirrol interactivo y componentes UI accesibles. |
| **Visualización** | Recharts / Lucide Icons | Gráficos de distribución de activos, evolución temporal y TWR vs Benchmark. |
| **Contenedores** | Docker, Docker Compose | Orquestación reproducible sin privilegios de root (`cap_drop: ALL`). |
| **Seguridad** | Bcrypt (cost 12), PyJWT, OWASP Hardening | Autenticación Bearer, RBAC estricto, headers de seguridad HTTP. |

---

## 3. Inicio Rápido con Docker Compose

### Prerrequisitos
- Docker Engine 24.0+ y Docker Compose v2.20+
- Puerto host `8000` (Backend API), `5173` (Frontend Web), y `5432` (PostgreSQL) disponibles en `127.0.0.1`.

### Paso 1: Configuración de Variables de Entorno
Copia el archivo de ejemplo y genera una clave secreta JWT segura:
```bash
cp .env.example .env
```

### Paso 2: Construcción y Despliegue de Contenedores
Ejecuta Docker Compose para levantar la base de datos, backend y frontend:
```bash
docker compose up -d --build
```

### Paso 3: Inicialización de Esquema y Datos Semilla (Demo)
Aplica las migraciones de Alembic y corre el script de seed para inicializar catálogos maestros y los 7 usuarios demo:
```bash
# Ejecutar migraciones de base de datos
docker compose exec backend alembic upgrade head

# Poblar catálogos y cuentas demo con contraseña institucional (>= 12 caracteres)
docker compose exec -e SEED_DEMO_PASSWORD="DemoPassword123!" backend python -m app.db.seed
```

### Paso 4: Acceso a la Plataforma
- **Frontend Web Portal**: [http://127.0.0.1:5173](http://127.0.0.1:5173)
- **Documentación Interactiva Swagger / OpenAPI**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **Especificación OpenAPI JSON**: [http://127.0.0.1:8000/api/v1/openapi.json](http://127.0.0.1:8000/api/v1/openapi.json)
- **Health Check**: [http://127.0.0.1:8000/api/v1/health](http://127.0.0.1:8000/api/v1/health)

---

## 4. Credenciales de Demostración (7 Perfiles)

El script de inicialización (`seed.py`) y la pantalla de inicio de sesión (`LoginPage`) cuentan con botones de acceso rápido para cada uno de los 7 roles con la contraseña asignada en `SEED_DEMO_PASSWORD` (por defecto `DemoPassword123!`):

| Rol / Persona | Correo Electrónico | Descripción del Workspace |
| :--- | :--- | :--- |
| **1. Cliente Inversionista** | `cliente.demo@datil.example` | Vista consolidada de patrimonio, distribución por clase/sector, rendimiento y movimientos. |
| **2. Asesor Financiero** | `asesor.demo@datil.example` | Gestión de clientes asignados, evaluación de idoneidad, simulador de rebalanceo y alertas. |
| **3. Operaciones / Back Office** | `operaciones.demo@datil.example` | Carga de lotes CSV/JSON, ejecución de valuaciones, corrida de conciliación de saldos. |
| **4. Riesgos y Cumplimiento** | `riesgos.demo@datil.example` | Monitoreo de límites de concentración, alertas de idoneidad y resolución de eventos. |
| **5. Portafolio Manager** | `inversiones.demo@datil.example` | Análisis de rendimiento multiactivo, tracking vs benchmark y atribución de P&L. |
| **6. Auditoría / Control Interno** | `auditor.demo@datil.example` | Explorador inmutable de auditoría con visor de diffs (antes/después) y exportación CSV. |
| **7. Administrador del Sistema** | `admin.demo@datil.example` | Administración de usuarios, catálogo de instrumentos, divisas, sectores y reglas de riesgo. |

---

## 5. Matriz de Cobertura de Requerimientos (RF-01 a RF-12)

| Req. | Nombre del Requerimiento | Módulos / Servicios Backend | Endpoints Clave API | Vista Frontend |
| :--- | :--- | :--- | :--- | :--- |
| **RF-01** | Gestión de Cuentas, Clientes y Portafolios | `models/clients.py`, `models/accounts.py`, `models/portfolios.py` | `/api/v1/clients`, `/api/v1/accounts`, `/api/v1/portfolios` | `ClientPortal`, `AdvisorDashboard`, `AdminSettings` |
| **RF-02** | Ingesta de Datos y Transacciones | `ingestion_service.py`, `reconciliation_service.py` | `/api/v1/ingestion/*`, `/api/v1/reconciliation/run` | `OperationsConsole` |
| **RF-03** | Motor de Valuación Mark-to-Market | `valuation_engine.py`, `valuation_service.py`, `finance_math.py` | `/api/v1/valuation/run`, `/api/v1/valuation/portfolio/{id}/summary` | `ClientPortal`, `PortfolioManagerView` |
| **RF-04** | Rendimientos TWR y MWR (XIRR) | `performance_service.py`, `finance_math.py` | `/api/v1/performance/portfolio/{id}` | `ClientPortal`, `PortfolioManagerView` |
| **RF-05** | Perfilamiento de Riesgo del Inversionista | `risk_service.py`, `models/risk_profiles.py` | `/api/v1/risk/clients/{id}/profile`, `/api/v1/risk/questionnaire/score` | `AdvisorDashboard`, `RiskComplianceDesk` |
| **RF-06** | Verificación de Idoneidad Pre-Transaccional | `suitability_service.py`, `risk_exposure.py` | `/api/v1/risk/suitability/check`, `/api/v1/risk/suitability/override` | `AdvisorDashboard`, `RiskComplianceDesk` |
| **RF-07** | Monitoreo de Límites de Concentración | `risk_monitoring_service.py`, `risk_exposure.py` | `/api/v1/risk/portfolios/{id}/evaluate` | `RiskComplianceDesk` |
| **RF-08** | Portal Multirrol y Tableros Interactivos | `portal.py`, `components/*` | `/api/v1/portal/*` | 7 Workspaces dedicados en `frontend/src/pages/` |
| **RF-09** | Análisis Histórico y Comparativa | `valuation_service.py`, `performance_service.py` | `/api/v1/valuation/portfolio/{id}/comparison` | `PortfolioManagerView`, `ClientPortal` |
| **RF-10** | Pista de Auditoría Inmutable | `audit_service.py`, `core/security.py`, `models/audit.py` | `/api/v1/audit/logs`, `/api/v1/audit/logs/export` | `AuditorConsole` |
| **RF-11** | Centro de Alertas y Notificaciones | `models/alerts.py`, `endpoints/alerts.py` | `/api/v1/alerts`, `/api/v1/alerts/{id}/resolve` | `RiskComplianceDesk`, `AdvisorDashboard` |
| **RF-12** | Catálogos Maestros y Parámetros | `endpoints/catalogs.py`, `endpoints/users.py` | `/api/v1/catalogs/*`, `/api/v1/admin/users` | `AdminSettings` |

---

## 6. Estructura del Repositorio

```text
.
├── backend/
│   ├── alembic/                # Migraciones de base de datos SQLAlchemy
│   ├── app/
│   │   ├── api/v1/             # Enrutadores y endpoints FastAPI RESTful
│   │   ├── core/               # Seguridad, autenticación JWT, RBAC, configuración
│   │   ├── db/                 # Sesión async SQLAlchemy y scripts de seed
│   │   ├── models/             # Modelos ORM relacionales
│   │   ├── schemas/            # Esquemas Pydantic v2 (I/O)
│   │   └── services/           # Motores de cálculo financiero, riesgo y auditoría
│   └── tests/                  # Suite integral de pruebas Pytest
├── docs/
│   ├── architecture.md         # Arquitectura detallada, modelo de datos y ERD
│   └── methodologies.md        # Documentación de metodologías cuantitativas
├── docker/                     # Dockerfiles seguros y configuraciones de red
├── frontend/                   # Aplicación React 18, TypeScript y Tailwind CSS
│   └── src/
│       ├── api/                # Cliente HTTP Axios y endpoints
│       ├── components/         # Componentes UI reutilizables y gráficos
│       ├── context/            # Estado global de autenticación y sesión
│       └── pages/              # Tableros dedicados para los 7 roles
├── docker-compose.yml          # Orquestación de servicios en localhost
└── README.md                   # Este documento
```

---

## 7. Ejecución de la Suite de Pruebas Automatizadas

La suite de pruebas en `backend/tests/` cubre la totalidad de la lógica cuantitativa, criptografía, reglas de negocio y mecanismos de defensa:

```bash
# Ejecutar todas las pruebas con Pytest
docker compose exec backend pytest -v

# Ejecutar una categoría específica de pruebas
docker compose exec backend pytest backend/tests/test_finance_math.py -v
docker compose exec backend pytest backend/tests/test_auth_security.py -v
docker compose exec backend pytest backend/tests/test_suitability_risk.py -v
docker compose exec backend pytest backend/tests/test_ingestion_reconciliation.py -v
```

---

## 8. Seguridad y Estándares de Cumplimiento

1. **Defensa en Profundidad**: Bindings de servicios exclusivamente en direcciones locales/internas (`127.0.0.1`), contenedores sin privilegios (`USER non-root`, `cap_drop: ALL`).
2. **Criptografía**: Salteo y hashing de contraseñas con `bcrypt` (factor de costo 12), tokens JWT firmados con clave simétrica robusta (`HS256`).
3. **Inmutabilidad y Trazabilidad**: Las tablas `audit_logs` y `valuation_snapshots` son estrictamente append-only; cada cálculo de valuación y desempeño registra los inputs utilizados y el número de versión metodológica.
4. **Prevención de Inyección**: Uso estricto de consultas parametrizadas mediante SQLAlchemy 2.0 Async ORM sin ensamblado manual de cadenas SQL.
