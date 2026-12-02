import sys
import os

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, HRFlowable
)
from reportlab.pdfgen import canvas

class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(num_pages)
            super().showPage()
        super().save()

    def draw_page_number(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748b"))
        
        # Header (pages > 1)
        if self._pageNumber > 1:
            self.drawString(36, 11 * inch - 30, "Plataforma de Cartera de Inversión — Dátil Solutions")
            self.drawRightString(8.5 * inch - 36, 11 * inch - 30, "Documentación Técnica Integral")
            self.setStrokeColor(colors.HexColor("#e2e8f0"))
            self.setLineWidth(0.5)
            self.line(36, 11 * inch - 34, 8.5 * inch - 36, 11 * inch - 34)

        # Footer
        self.setStrokeColor(colors.HexColor("#e2e8f0"))
        self.setLineWidth(0.5)
        self.line(36, 40, 8.5 * inch - 36, 40)
        self.drawString(36, 28, "Confidencial · Arquitectura & Especificación Técnica v1.0")
        page_text = f"Página {self._pageNumber} de {page_count}"
        self.drawRightString(8.5 * inch - 36, 28, page_text)
        self.restoreState()

def create_pdf(output_path):
    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=46,
        bottomMargin=48
    )

    styles = getSampleStyleSheet()
    
    primary_color = colors.HexColor("#1e3a8a")
    secondary_color = colors.HexColor("#2563eb")
    text_color = colors.HexColor("#1e293b")
    
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=20,
        leading=24,
        textColor=primary_color,
        spaceAfter=4
    )
    
    subtitle_style = ParagraphStyle(
        'DocSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=11,
        leading=15,
        textColor=secondary_color,
        spaceAfter=10
    )

    h1_style = ParagraphStyle(
        'H1',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=12,
        leading=16,
        textColor=primary_color,
        spaceBefore=10,
        spaceAfter=5,
        keepWithNext=True
    )

    h2_style = ParagraphStyle(
        'H2',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10,
        leading=14,
        textColor=secondary_color,
        spaceBefore=7,
        spaceAfter=3,
        keepWithNext=True
    )

    body_style = ParagraphStyle(
        'Body',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=12,
        textColor=text_color,
        spaceAfter=5
    )

    callout_style = ParagraphStyle(
        'Callout',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#0f172a")
    )

    table_header_style = ParagraphStyle(
        'TH',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        leading=10,
        textColor=colors.white
    )

    table_cell_style = ParagraphStyle(
        'TD',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=10,
        textColor=text_color
    )

    story = []

    # Title Banner
    story.append(Paragraph("Plataforma de Cartera de Inversión", title_style))
    story.append(Paragraph("Documentación Técnica Integral & Arquitectura de Solución · Dátil Solutions", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=primary_color, spaceBefore=0, spaceAfter=8))

    # Section 1
    story.append(Paragraph("1. Resumen Ejecutivo y Propósito del Sistema", h1_style))
    story.append(Paragraph(
        "El presente documento detalla la arquitectura, decisiones tecnológicas, formulaciones cuantitativas y "
        "justificación funcional de la <b>Plataforma Integral de Cartera de Inversión</b> desarrollada para <b>Dátil Solutions</b>, "
        "en estricto apego a los requerimientos del Business Case (<i>EjemploClase_cartera_inversion.pdf</i>).",
        body_style
    ))
    story.append(Paragraph(
        "<b>Problema bancario resuelto:</b> Centraliza posiciones dispersas entre sistemas bancarios, custodios y proveedores de mercado (Banxico, BMV, Yahoo Finance), "
        "elimina retrasos en valoraciones, aplica reglas automáticas de idoneidad (<i>Suitability</i>), previene excesos de concentración y registra una bitácora "
        "inmutable en base de datos para auditoría regulatoria.",
        body_style
    ))

    # Section 2
    story.append(Paragraph("2. Decisiones de Arquitectura y Selección Tecnológica (El Por Qué)", h1_style))
    story.append(Paragraph(
        "<b>Backend (Python 3.12 + FastAPI + Pandas + SQLAlchemy 2.0 Async + Pydantic v2):</b><br/>"
        "• <i>¿Por qué Python y Pandas?</i> Es el estándar de la industria cuantitativa para procesamiento vectorial de series de tiempo, valuación de deuda y resolución de TIR/XIRR.<br/>"
        "• <i>¿Por qué FastAPI?</i> Ofrece rendimiento asíncrono no bloqueante, contratos estrictos con Pydantic v2 y especificación OpenAPI (Swagger) nativa.<br/>"
        "• <i>¿Por qué SQLAlchemy 2.0 Async & AsyncPG?</i> Garantiza transaccionalidad ACID y bloqueos pesimistas (<i>with_for_update</i>) contra condiciones de carrera.",
        body_style
    ))
    story.append(Paragraph(
        "<b>Frontend (React 19 + TypeScript + Vite + Tailwind CSS + Recharts + Zustand):</b><br/>"
        "• <i>¿Por qué React 19 y TypeScript?</i> Tipado estático de extremo a extremo que elimina inconsistencias entre contratos API y componentes visuales.<br/>"
        "• <i>¿Por qué Recharts?</i> Gráficos interactivos SVG de alta fidelidad (donas de asignación, evolución histórica y barras comparativas vs Benchmark).<br/>"
        "• <i>¿Por qué Zustand (Auth en memoria)?</i> Los tokens JWT nunca se guardan en localStorage ni cookies para proteger la sesión bancaria contra ataques XSS.",
        body_style
    ))
    story.append(Paragraph(
        "<b>Base de Datos (PostgreSQL 15 con Precisión Numérica e Inmutabilidad):</b><br/>"
        "• <i>¿Por qué NUMERIC(18, 6) y (18, 4)?</i> Elimina por completo los errores de redondeo de punto flotante binario en saldos y precios.<br/>"
        "• <i>¿Por qué Trigger Nativo PL/pgSQL?</i> Bloquea físicamente cualquier UPDATE, DELETE o TRUNCATE en <code>audit_logs</code> garantizando inmutabilidad legal.<br/>"
        "• <i>¿Por qué Claves Foráneas con política RESTRICT?</i> Prohíbe borrados en cascada para preservar el historial financiero de los clientes.",
        body_style
    ))

    # Section 3: Roles
    story.append(Paragraph("3. Matriz de Roles y Control de Acceso (RBAC)", h1_style))
    story.append(Paragraph(
        "El sistema segrega funciones en 7 perfiles de usuario con permisos y pantallas diferenciadas:",
        body_style
    ))

    roles_data = [
        [Paragraph("Rol", table_header_style), Paragraph("Código", table_header_style), Paragraph("Responsabilidad & Alcance Visual", table_header_style)],
        [Paragraph("1. Cliente Inversionista", table_cell_style), Paragraph("CLIENT", table_cell_style), Paragraph("Consulta exclusiva de sus propias carteras, saldos en MXN/USD, asignación por activo, rendimientos históricos y Chatbot IA.", table_cell_style)],
        [Paragraph("2. Asesor Financiero", table_cell_style), Paragraph("ADVISOR", table_cell_style), Paragraph("Gestión integral de clientes asignados, evaluación de idoneidad pre-orden, cuestionarios de riesgo y rebalanceo.", table_cell_style)],
        [Paragraph("3. Operaciones / Back Office", table_cell_style), Paragraph("OPERATIONS", table_cell_style), Paragraph("Ingesta batch (CSV/JSON) de movimientos y precios, disparador de valuación y conciliación de saldos.", table_cell_style)],
        [Paragraph("4. Riesgos y Cumplimiento", table_cell_style), Paragraph("RISK_COMPLIANCE", table_cell_style), Paragraph("Monitoreo transversal de límites de concentración, brechas de idoneidad, atención de alertas y SLAs.", table_cell_style)],
        [Paragraph("5. Gestor de Portafolio", table_cell_style), Paragraph("PORTFOLIO_MANAGER", table_cell_style), Paragraph("Analítica multicartera, desempeño vs Benchmark (IPC/S&P) e instrumentos contribuidores y detractores.", table_cell_style)],
        [Paragraph("6. Auditor Interno", table_cell_style), Paragraph("AUDITOR", table_cell_style), Paragraph("Consulta de sólo lectura de bitácora inmutable, inspección de diffs JSON antes/después y exportación CSV/JSON.", table_cell_style)],
        [Paragraph("7. Administrador Sistema", table_cell_style), Paragraph("SYSTEM_ADMIN", table_cell_style), Paragraph("Administración de catálogos maestros, divisas, calendarios, instrumentos y gestión de usuarios.", table_cell_style)],
    ]
    t_roles = Table(roles_data, colWidths=[1.5*inch, 1.2*inch, 4.7*inch])
    t_roles.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), primary_color),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
    ]))
    story.append(t_roles)
    story.append(Spacer(1, 6))

    story.append(Paragraph(
        "<b>Seguridad de Sesión:</b> Cierre automático bancario tras <b>5 minutos de inactividad</b>, contraseñas hasheadas con <code>bcrypt</code> (coste 12) y protección contra enumeración de usuarios.",
        body_style
    ))

    # Section 4: Quantitative Methodologies
    story.append(Paragraph("4. Formulación Cuantitativa y Reglas de Negocio", h1_style))
    
    story.append(Paragraph("4.1 Valuación Mark-to-Market (RF-03)", h2_style))
    story.append(Paragraph(
        "• <b>Valor de Mercado de una Posición:</b> <code>VM_i(T) = Cantidad_i(T) × Precio_i(T) × FX(C_i → Base, T) + Intereses_Devengados(T)</code><br/>"
        "• <b>Intereses Devengados (Act/365 para Bonos M):</b> <code>I_dev = Cantidad × ValorNominal × TasaCupón × (Días_Transcurridos / 365)</code><br/>"
        "• <b>Valor Consolidado del Portafolio:</b> Sumatoria de valor de posiciones valoradas más saldo en efectivo multimoneda.",
        body_style
    ))

    story.append(Paragraph("4.2 Rendimientos TWR y MWR/XIRR (RF-04, RF-09)", h2_style))
    story.append(Paragraph(
        "• <b>Time-Weighted Return (TWR):</b> Elimina el sesgo de depósitos/retiros dividiendo el horizonte en subperiodos en cada flujo externo: <code>R_TWR = ∏(1 + R_k) - 1</code>. Anualizado para periodos ≥ 365 días.<br/>"
        "• <b>Money-Weighted Return (MWR / XIRR):</b> Resuelve la tasa interna de retorno <i>r</i> exacta que iguala los flujos de caja descontados con el valor final de la cartera.<br/>"
        "• <b>Desglose P&L:</b> P&L Absoluto = Ganancia Realizada + Ingresos (Cupones/Dividendos) + Costos + Variación No Realizada.",
        body_style
    ))

    story.append(Paragraph("4.3 Matriz de Idoneidad (Suitability) y Perfil de Riesgo (RF-05, RF-06)", h2_style))
    suit_data = [
        [Paragraph("Perfil de Riesgo", table_header_style), Paragraph("Score", table_header_style), Paragraph("Activos Permitidos", table_header_style), Paragraph("Máx. Renta Var.", table_header_style), Paragraph("Máx. Derivados", table_header_style)],
        [Paragraph("Conservador", table_cell_style), Paragraph("1 - 20", table_cell_style), Paragraph("Deuda Gub (CETES, Bonos M), Efectivo", table_cell_style), Paragraph("10%", table_cell_style), Paragraph("0% (Prohibido)", table_cell_style)],
        [Paragraph("Moderado", table_cell_style), Paragraph("21 - 40", table_cell_style), Paragraph("Deuda Gub, Bonos Corp, Fondos Deuda", table_cell_style), Paragraph("25%", table_cell_style), Paragraph("0% (Prohibido)", table_cell_style)],
        [Paragraph("Balanceado", table_cell_style), Paragraph("41 - 60", table_cell_style), Paragraph("Renta Fija, ETFs globales, Acciones", table_cell_style), Paragraph("50%", table_cell_style), Paragraph("5%", table_cell_style)],
        [Paragraph("Crecimiento", table_cell_style), Paragraph("61 - 80", table_cell_style), Paragraph("Acciones locales/globales, ETFs sectoriales", table_cell_style), Paragraph("80%", table_cell_style), Paragraph("15%", table_cell_style)],
        [Paragraph("Agresivo", table_cell_style), Paragraph("81 - 100", table_cell_style), Paragraph("Todas las clases incluyendo Derivados", table_cell_style), Paragraph("100%", table_cell_style), Paragraph("30%", table_cell_style)],
    ]
    t_suit = Table(suit_data, colWidths=[1.3*inch, 0.8*inch, 2.7*inch, 1.3*inch, 1.3*inch])
    t_suit.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), secondary_color),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
    ]))
    story.append(t_suit)
    story.append(Spacer(1, 5))

    story.append(Paragraph(
        "• <b>Hard Block (Bloqueo Duro):</b> Rechaza órdenes de derivados para Conservadores o activos explícitamente restringidos.<br/>"
        "• <b>Soft Warning (Advertencia):</b> Permite override documentado con justificación del asesor y consentimiento firmado del cliente.",
        body_style
    ))

    story.append(Paragraph("4.4 Monitoreo Proactivo de Riesgos y Alertas (RF-07, RF-11)", h2_style))
    story.append(Paragraph(
        "• <b>Límites de Concentración:</b> Máximo 15% en un solo emisor privado, 35% por sector y 25% en moneda extranjera no cubierta.<br/>"
        "• <b>Alerta de Drawdown:</b> Severidad CRITICAL si el portafolio cae ≥ 10% respecto a su valor máximo histórico.<br/>"
        "• <b>Vencimiento de Bonos:</b> Avisos automáticos a 30, 15 y 3 días antes de la fecha de amortización.",
        body_style
    ))

    story.append(Paragraph("4.5 Asistente Financiero Inteligente (Chatbot IA) (Requerimiento 6)", h2_style))
    story.append(Paragraph(
        "• Drawer interactivo flotante (<code>AIChatDrawer.tsx</code>) que responde preguntas en lenguaje natural sobre saldos reales, métricas TWR, conceptos financieros (CETES, Bonos M, Idoneidad) y canaliza automáticamente solicitudes con el asesor humano asignado.",
        body_style
    ))

    # Section 5: Testing
    story.append(Paragraph("5. Estrategia de Pruebas y Validación (65 Tests Automatizados)", h1_style))
    story.append(Paragraph(
        "Se implementaron 65 pruebas unitarias e integración en Pytest que corren en contenedor aislado:<br/>"
        "• <b>test_finance_math.py (22 tests):</b> Precisión de tipos de cambio pivot, cálculo de intereses devengados Act/365, costo promedio ponderado, TWR y XIRR.<br/>"
        "• <b>test_auth_security.py (16 tests):</b> Criptografía bcrypt, expiración de JWT, segregación de los 7 roles y cabeceras de seguridad.<br/>"
        "• <b>test_suitability_risk.py (14 tests):</b> Scoring de cuestionario, matriz de idoneidad, límites de concentración y detección de drawdowns.<br/>"
        "• <b>test_ingestion_reconciliation.py (13 tests):</b> Parseo de archivos CSV/JSON, idempotencia SHA-256 y detección de diferencias de saldos.",
        body_style
    ))

    # Section 6: Quickstart
    story.append(Paragraph("6. Guía de Ejecución y Despliegue con Docker", h1_style))
    story.append(Paragraph(
        "<code>cp .env.example .env<br/>"
        "docker compose up -d --build<br/>"
        "docker compose exec backend alembic upgrade head<br/>"
        "docker compose exec -e SEED_DEMO_PASSWORD=\"DemoPassword123!\" backend python -m app.db.seed<br/>"
        "docker compose exec backend pytest -v -o cache_dir=/tmp/.pytest_cache</code>",
        callout_style
    ))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "<b>Acceso al Sistema:</b> Frontend en <code>http://localhost:5173</code> | Documentación Swagger API en <code>http://localhost:8000/docs</code>.<br/>"
        "<b>Contraseña para todos los usuarios demo:</b> <code>DemoPassword123!</code>",
        body_style
    ))

    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"PDF generated successfully at {output_path}")

if __name__ == "__main__":
    out_file = sys.argv[1] if len(sys.argv) > 1 else "./docs/DOCUMENTACION_COMPLETA_PROYECTO.pdf"
    create_pdf(out_file)
