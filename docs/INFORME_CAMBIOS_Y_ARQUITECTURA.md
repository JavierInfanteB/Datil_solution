# Informe de Modificaciones, Arquitectura y Propuestas de Mejora
## Plataforma de Cartera de Inversión — Dátil Solutions

**Fecha:** Diciembre 2026  
**Versión:** 1.0 (Entrega Integral)  
**Documento PDF generado:** [`docs/INFORME_CAMBIOS_Y_ARQUITECTURA.pdf`](INFORME_CAMBIOS_Y_ARQUITECTURA.pdf)  

---

## 1. Resumen Ejecutivo y Propósito

Este informe técnico documenta formalmente todas las adiciones, modificaciones y decisiones de diseño implementadas sobre el repositorio de la **Plataforma de Cartera de Inversión** para cumplir con la totalidad de los requerimientos de negocio y técnicos (**RF-01 a RF-12**).

El objetivo es proporcionarle al equipo de desarrollo una guía clara y estructurada de qué se construyó, por qué se diseñó de esta manera y qué aspectos están abiertos a debate, mejora o evolución futura.

---

## 2. Matriz Comparativa: Repositorio Inicial vs. Estado Actual

| Módulo / Capa | Estado Inicial del Repositorio | Modificaciones y Nuevas Implementaciones | Requerimientos Asociados |
| :--- | :--- | :--- | :---: |
| **Base de Datos & Esquema** | Sin esquema relacional estructurado. | • **15 tablas relacionales** en PostgreSQL 15.<br>• **20 tipos ENUM nativos**.<br>• Precisión contable `NUMERIC(18,6)` en precios y `NUMERIC(18,4)` en cantidades.<br>• Migraciones reproducibles con Alembic. | **RF-01, RF-02, RF-06** |
| **Inmutabilidad de Auditoría** | Inexistente o basada solo en registros volátiles. | • **Trigger PL/pgSQL** (`trg_immutable_audit_logs`) que bloquea `UPDATE`, `DELETE` y `TRUNCATE` en base de datos.<br>• Sanitización de inyección de fórmulas (`=`, `+`, `-`, `@`) en exportación CSV. | **RF-01, RF-06** |
| **Motor de Valuación (MtM)** | No implementado. | • **Mark-to-Market** para CETES (descuento comercial), Bonos M (devengo de cupón exacto Act/365), Acciones y Fondos.<br>• **Pivote multimoneda** multi-hop (USD/EUR a MXN). | **RF-05, RF-08** |
| **Rendimientos (GIPS)** | No implementado. | • **TWR (Time-Weighted Return)** geométrico compuesto por subperiodos, eliminando sesgo de aportaciones/retiros.<br>• **MWR / XIRR** mediante el algoritmo de Brent para la Tasa Interna de Retorno real. | **RF-09** |
| **Ingesta & Conciliación** | No implementado. | • Parsers CSV y JSON masivos con autodetección de delimitadores.<br>• Idempotencia con hash **SHA-256**.<br>• Libro mayor de costeo promedio ponderado.<br>• Motor de conciliación diaria con detección de descuadres. | **RF-03, RF-04** |
| **Perfilamiento & Idoneidad** | No implementado. | • Cuestionario normativo 0–100 pts (5 categorías de riesgo, vigencia 365 días).<br>• Matriz de idoneidad con **Hard Blocks** (bloqueo automático) y **Soft Warnings** (justificación requerida). | **RF-07, RF-10** |
| **Vigilancia de Riesgos & Alertas** | No implementado. | • Monitoreo continuo de Emisor ($\le 15\%$), Sector ($\le 35\%$), Divisa ($\le 25\%$) y Drawdown ($\le -10\%$).<br>• Alertas preventivas de vencimiento de bonos a 30, 15 y 3 días con SLAs. | **RF-10, RF-11** |
| **Asistente IA & Narrativas** | No implementado. | • Resúmenes ejecutivos de cartera y explicaciones de alertas en lenguaje natural.<br>• **Chatbot interactivo** (`AIChatDrawer`) con respuestas ancladas a datos reales del portafolio. | **RF-11, RF-12** |
| **Frontend Multi-Rol (React 19)** | Sin interfaz multi-rol completa. | • Portal SPA (React 19 + TypeScript + Vite + Tailwind + Recharts).<br>• **8 vistas segregadas para 7 roles**.<br>• Portal del **Cliente 100% solo lectura**.<br>• **Auto-logout tras 5 minutos de inactividad**. | **RF-01 a RF-12** |
| **Infraestructura & Pruebas** | Configuración básica. | • Docker Compose con imágenes oficiales **Red Hat UBI9** sin root.<br>• Batería de **65 pruebas automatizadas** en `pytest` (100% aprobadas).<br>• Script de seed demo con ciclo de vida completo. | **Estándares IBM & QA** |

---

## 3. Desglose Detallado de Módulos Construidos

### 3.1 Backend & Motores Cuantitativos (`backend/app/services/`)
1. **Motor de Valuación (`valuation_engine.py`):**
   * Convención `Actual/365` para devengo de cupones de Bonos M:
     $$\text{Cupón Devengado} = \text{VN} \times \left(\frac{\text{Tasa}}{100}\right) \times \left(\frac{\text{Días Transcurridos}}{365}\right)$$
   * Valuación de CETES bajo la fórmula de descuento por plazo a vencimiento.
   * Conversión cambiaria mediante pivotes cruzados en caso de pares indirectos.
2. **Motor de Rendimiento (`finance_math.py`):**
   * **TWR:** Divide el periodo en sub-intervalos ante cada flujo de caja ($C_t$):
     $$R_{\text{sub}} = \frac{V_t - C_t - V_{t-1}}{V_{t-1}}, \quad \text{TWR} = \prod (1 + R_{\text{sub}}) - 1$$
   * **MWR / XIRR:** Resuelve por aproximación de Brent la tasa $r$ tal que:
     $$\sum_{i=1}^n \frac{C_i}{(1 + r)^{\frac{d_i - d_0}{365}}} = 0$$
3. **Motor de Idoneidad (`suitability_service.py`):**
   * Reglas de validación previas a la orden:
     * *Hard Block:* Bloquea instrumentos derivados para perfiles no autorizados o activos cuyo nivel de riesgo exceda el perfil del inversionista.
     * *Soft Warning:* Alerta excesos de horizonte de inversión, iliquidez o concentración con requerimiento de justificación del asesor.
4. **Vigilancia de Riesgos (`risk_monitoring_service.py`):**
   * Inspección diaria de límites por segmento y emisor.
   * Detección de caídas de valor relativo respecto al pico histórico (*Drawdown*).
5. **Auditoría Forense (`audit_service.py`):**
   * Registro estructurado de eventos críticos con actor, rol, timestamp UTC, entidad modificada, dirección IP y hash de verificación.

---

### 3.2 Frontend & Experiencia de Usuario (`frontend/src/`)
1. **Segregación de Vistas por Rol:**
   * **Cliente Inversionista (`/cliente`):** Vista de **solo consulta** con desglose de posiciones, balance de efectivo y rendimiento sin controles transaccionales.
   * **Asesor Financiero (`/asesor`):** Gestión de clientes asignados, aplicación de cuestionario de riesgo y matriz de compatibilidad.
   * **Operaciones (`/operaciones`):** Ingesta de archivos, conciliación de posiciones y ejecución de cortes de valuación.
   * **Riesgos y Cumplimiento (`/riesgos`):** Mesa de control de alertas y seguimiento de límites.
   * **Director de Inversiones (`/inversiones`):** Tableros analíticos de TWR/MWR, comparador de periodos y atribución.
   * **Auditoría (`/auditoria`):** Visor de bitácora forense y exportación de evidencias sanitizadas.
   * **Administrador (`/admin`):** Catálogos de monedas, clases de activos, usuarios y parámetros del sistema.
2. **Control de Inactividad Bancaria:**
   * Temporizador en [`AppLayout.tsx`](frontend/src/layouts/AppLayout.tsx) que monitorea eventos de teclado, ratón y toque. A los 5 minutos de inactividad, cierra la sesión en memoria y redirige a la pantalla de login con advertencia informativa.
3. **Asistente Financiero IA (`AIChatDrawer.tsx`):**
   * Drawer flotante en la interfaz del cliente que consulta `POST /api/v1/ai/chat` para explicar saldos reales, responder dudas sobre CETES/Bonos y canalizar con asesores.

---

## 4. Opciones y Propuestas de Mejora para Revisión con el Equipo

Para la sesión de revisión con el equipo, se proponen los siguientes puntos de debate y posibles ampliaciones:

| Área de Oportunidad | Estado Actual | Propuesta de Mejora / Alternativa | Complejidad Estimada |
| :--- | :--- | :--- | :---: |
| **1. Conexión de Precios en Tiempo Real** | Carga manual / archivos de mercado diarios. | Integrar un worker asíncrono (Celery / Redis) que consuma feeds de precios en tiempo real vía WebSocket o API de Banxico / Yahoo Finance / Bloomberg. | Media (2 a 3 días) |
| **2. Autenticación Corporativa (MFA / SSO)** | Login con usuario/contraseña bcrypt y JWT. | Habilitar autenticación multifactor (TOTP / Google Authenticator) o SSO mediante OpenID Connect / SAML (Keycloak, Azure AD). | Media (2 días) |
| **3. Estados de Cuenta en PDF** | ReportLab genera documentación interna. | Crear un generador de Estados de Cuenta mensuales descargables para el cliente final con sello institucional y retenciones ISR. | Baja a Media (1 a 2 días) |
| **4. Backtesting & Métricas VaR** | Rendimientos históricos TWR/MWR. | Añadir simulaciones de VaR (Value at Risk) paramétrico/histórico y proyecciones de Monte Carlo para metas patrimoniales. | Media (3 días) |
| **5. Notificaciones Push / Correo** | Alertas en pantalla del portal. | Integrar envío de alertas críticas por correo electrónico (SendGrid / SMTP) o Webhooks para notificar al oficial de cumplimiento. | Baja (1 día) |

---

## 5. Instrucciones de Ejecución y Validación

1. **Levantar el entorno:**
   ```bash
   docker compose up -d
   ```
2. **Cargar el escenario demo completo:**
   ```bash
   docker compose exec -e SEED_DEMO_PASSWORD=123 backend python -m app.db.seed
   ```
3. **Ejecutar la suite de pruebas:**
   ```bash
   docker compose exec backend pytest -v -o cache_dir=/tmp/.pytest_cache
   # 65 tests pasando al 100%
   ```
4. **Acceder a los portales:**
   * **Frontend:** `http://localhost:5173` (Contraseña: `123`)
   * **Documentación Swagger API:** `http://localhost:8000/docs`
