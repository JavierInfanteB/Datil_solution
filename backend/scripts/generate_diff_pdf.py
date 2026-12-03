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
            self.drawString(36, 11 * inch - 30, "Dátil Solutions — Informe de Cambios, Arquitectura y Mejoras")
            self.drawRightString(8.5 * inch - 36, 11 * inch - 30, "Plataforma de Cartera de Inversión")
            self.setStrokeColor(colors.HexColor("#cbd5e1"))
            self.setLineWidth(0.5)
            self.line(36, 11 * inch - 34, 8.5 * inch - 36, 11 * inch - 34)

        # Footer
        self.setStrokeColor(colors.HexColor("#cbd5e1"))
        self.setLineWidth(0.5)
        self.line(36, 40, 8.5 * inch - 36, 40)
        self.drawString(36, 28, "Documento de Revisión de Equipo · Versión 1.0 Final")
        page_text = f"Página {self._pageNumber} de {page_count}"
        self.drawRightString(8.5 * inch - 36, 28, page_text)
        self.restoreState()

def create_diff_pdf(output_path):
    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=46,
        bottomMargin=48
    )

    styles = getSampleStyleSheet()

    # Custom styles
    primary_color = colors.HexColor("#0f172a") # Slate 900
    accent_blue = colors.HexColor("#1e40af")   # Blue 800
    accent_teal = colors.HexColor("#0f766e")   # Teal 700
    accent_purple = colors.HexColor("#6b21a8") # Purple 800
    text_color = colors.HexColor("#334155")    # Slate 700
    muted_color = colors.HexColor("#64748b")   # Slate 500
    bg_light = colors.HexColor("#f8fafc")      # Slate 50
    border_color = colors.HexColor("#e2e8f0")  # Slate 200

    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=22,
        leading=26,
        textColor=primary_color,
        spaceAfter=6
    )

    subtitle_style = ParagraphStyle(
        'DocSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=11,
        leading=15,
        textColor=accent_teal,
        spaceAfter=14
    )

    h1_style = ParagraphStyle(
        'SectionH1',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=13,
        leading=17,
        textColor=accent_blue,
        spaceBefore=14,
        spaceAfter=8,
        keepWithNext=True
    )

    h2_style = ParagraphStyle(
        'SectionH2',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10,
        leading=14,
        textColor=primary_color,
        spaceBefore=10,
        spaceAfter=4,
        keepWithNext=True
    )

    body_style = ParagraphStyle(
        'DocBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=12.5,
        textColor=text_color,
        spaceAfter=6
    )

    body_bold = ParagraphStyle(
        'DocBodyBold',
        parent=body_style,
        fontName='Helvetica-Bold'
    )

    bullet_style = ParagraphStyle(
        'DocBullet',
        parent=body_style,
        leftIndent=12,
        firstLineIndent=-8,
        spaceAfter=4
    )

    table_header_style = ParagraphStyle(
        'TableHeader',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        leading=10,
        textColor=colors.white
    )

    table_cell_style = ParagraphStyle(
        'TableCell',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=10,
        textColor=text_color
    )

    table_cell_bold = ParagraphStyle(
        'TableCellBold',
        parent=table_cell_style,
        fontName='Helvetica-Bold'
    )

    callout_style = ParagraphStyle(
        'CalloutText',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=8,
        leading=11.5,
        textColor=colors.HexColor("#1e293b")
    )

    story = []

    # Header / Title Block
    story.append(Paragraph("INFORME DE MODIFICACIONES, ARQUITECTURA Y PROPUESTAS DE MEJORA", title_style))
    story.append(Paragraph("Plataforma de Cartera de Inversión — Dátil Solutions · Resumen Comparativo de Cambios", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=accent_blue, spaceBefore=0, spaceAfter=10))

    # Executive Summary Card
    summary_text = """
    <b>Propósito de este documento:</b> Este informe técnico detalla formalmente todas las adiciones, componentes y mejoras de ingeniería construidas sobre el repositorio base para cumplir al 100% con los requerimientos de la Plataforma de Cartera de Inversión (RF-01 a RF-12). Está diseñado como guía de discusión técnica para el equipo de desarrollo, facilitando la revisión de decisiones de diseño, modelos cuantitativos y posibles áreas de mejora o evolución antes de la entrega final.
    """
    card_data = [[Paragraph(summary_text, callout_style)]]
    card_table = Table(card_data, colWidths=[7.5 * inch])
    card_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f1f5f9")),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#cbd5e1")),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LEFTPADDING', (0,0), (-1,-1), 10),
        ('RIGHTPADDING', (0,0), (-1,-1), 10),
    ]))
    story.append(card_table)
    story.append(Spacer(1, 10))

    # Section 1: Comparative Matrix
    story.append(Paragraph("1. Matriz Comparativa: Estado Inicial del Repositorio vs. Estado Final Construido", h1_style))
    story.append(Paragraph("A continuación se resume qué existía originalmente y qué se implementó o modificó de manera integral:", body_style))

    comp_headers = ["Componente / Área", "Estado Inicial en Repositorio", "Modificaciones y Nuevas Implementaciones", "Impacto / Requerimiento"]
    comp_rows = [
        [
            Paragraph("<b>Base de Datos & Esquema</b>", table_cell_bold),
            Paragraph("Sin esquema relacional persistente estructurado.", table_cell_style),
            Paragraph("15 tablas relacionales en PostgreSQL 15, 20 tipos ENUM nativos, precisión monetaria <code>NUMERIC(18,6)</code> y migraciones Alembic.", table_cell_style),
            Paragraph("RF-01, RF-02, RF-06 (Integridad institucional)", table_cell_style)
        ],
        [
            Paragraph("<b>Inmutabilidad de Auditoría</b>", table_cell_bold),
            Paragraph("Inexistente o basada únicamente en registros volátiles.", table_cell_style),
            Paragraph("Disparador PL/pgSQL a nivel de base de datos (<code>trg_immutable_audit_logs</code>) que bloquea UPDATE/DELETE/TRUNCATE. Sanitización CSV anti-fórmulas.", table_cell_style),
            Paragraph("RF-01, RF-06 (Auditoría Forense)", table_cell_style)
        ],
        [
            Paragraph("<b>Motor Cuantitativo de Valuación</b>", table_cell_bold),
            Paragraph("No implementado.", table_cell_style),
            Paragraph("Motor Mark-to-Market completo: CETES con descuento comercial, Bonos M con devengo cupón Act/365, Renta Variable y pivote de divisas multi-hop (USD/EUR a MXN).", table_cell_style),
            Paragraph("RF-05, RF-08 (Valuación diaria)", table_cell_style)
        ],
        [
            Paragraph("<b>Cálculo de Rendimientos (GIPS)</b>", table_cell_bold),
            Paragraph("No implementado.", table_cell_style),
            Paragraph("Doble motor de rendimiento: TWR (compuesto por subperiodos eliminando distorsión de depósitos/retiros) y MWR/XIRR (solucionador de Brent para TIR).", table_cell_style),
            Paragraph("RF-09 (Analítica de Rendimientos)", table_cell_style)
        ],
        [
            Paragraph("<b>Ingesta & Conciliación</b>", table_cell_bold),
            Paragraph("No implementado.", table_cell_style),
            Paragraph("Pipelines masivos CSV/JSON con autodetección de delimitadores, hash SHA-256 para idempotencia, costeo promedio ponderado y conciliación automática.", table_cell_style),
            Paragraph("RF-03, RF-04 (Operaciones y Back Office)", table_cell_style)
        ],
        [
            Paragraph("<b>Idoneidad (Suitability) & Perfiles</b>", table_cell_bold),
            Paragraph("No implementado.", table_cell_style),
            Paragraph("Cuestionario normativo (0-100 pts, 5 categorías, vigencia 365 días) y matriz pre-transaccional con Bloqueos Duros (Hard Blocks) y Alertas Suaves (Soft Warnings).", table_cell_style),
            Paragraph("RF-07, RF-10 (Protección al Inversionista)", table_cell_style)
        ],
        [
            Paragraph("<b>Monitoreo de Riesgos & Alertas</b>", table_cell_bold),
            Paragraph("No implementado.", table_cell_style),
            Paragraph("Motor de vigilancia continua: límites de Emisor (&le;15%), Sector (&le;35%), Divisa (&le;25%), Drawdown (&le;-10%), vencimientos a 30/15/3 días y SLAs.", table_cell_style),
            Paragraph("RF-10, RF-11 (Mesa de Control)", table_cell_style)
        ],
        [
            Paragraph("<b>Asistente IA & Narrativas</b>", table_cell_bold),
            Paragraph("No implementado.", table_cell_style),
            Paragraph("Servicio de resúmenes de cartera, explicaciones de alertas en lenguaje natural y Chatbot flotante interactivo (<code>AIChatDrawer</code>) con datos reales del portafolio.", table_cell_style),
            Paragraph("RF-11, RF-12 (Experiencia Inversionista)", table_cell_style)
        ],
        [
            Paragraph("<b>Frontend Multi-Rol (React 19)</b>", table_cell_bold),
            Paragraph("No existía interfaz completa multi-rol.", table_cell_style),
            Paragraph("Portal SPA en React 19 + TypeScript + Vite + Tailwind con 8 vistas para 7 roles (Cliente 100% solo lectura, Asesor, Riesgos, etc.) y auto-logout tras 5 min de inactividad.", table_cell_style),
            Paragraph("RF-01 a RF-12 (Portales Segregados)", table_cell_style)
        ],
        [
            Paragraph("<b>Contenedores & DevOps</b>", table_cell_bold),
            Paragraph("Configuración básica o incompleta.", table_cell_style),
            Paragraph("Orquestación Docker Compose con imágenes oficiales Red Hat UBI9 sin root, seguridad bancaria, scripts de seed idempotentes y 65 pruebas unitarias/integrales.", table_cell_style),
            Paragraph("Estándares de Seguridad IBM / Producción", table_cell_style)
        ]
    ]

    t_comp = Table([comp_headers] + comp_rows, colWidths=[1.4 * inch, 1.8 * inch, 2.7 * inch, 1.6 * inch])
    t_comp.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), accent_blue),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('GRID', (0,0), (-1,-1), 0.5, border_color),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, bg_light]),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 4),
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
    ]))
    story.append(t_comp)
    story.append(Spacer(1, 10))

    # Section 2: Technical Architecture Details
    story.append(Paragraph("2. Desglose Técnico de los Módulos Implementados en Backend", h1_style))
    
    story.append(Paragraph("2.1 Motor Cuantitativo y Fórmulas Financieras", h2_style))
    story.append(Paragraph(
        "• <b>Valuación Mark-to-Market:</b> Implementado en <code>backend/app/services/valuation_engine.py</code>. "
        "Calcula el valor exacto de cada activo multiplicando cantidad por precio de mercado en su divisa local y convirtiendo a la moneda base (MXN) mediante pivote cruzado (USD/MXN o EUR/USD &times; USD/MXN). "
        "Para instrumentos de renta fija gubernamental (Bonos M), aplica la convención de días <code>Actual/365</code> para el interés devengado exacto del cupón.",
        body_style
    ))
    story.append(Paragraph(
        "• <b>Time-Weighted Return (TWR) y Money-Weighted Return (MWR/XIRR):</b> Implementado en <code>backend/app/services/finance_math.py</code>. "
        "El TWR descompone el horizonte de inversión en subperiodos delimitados por flujos de efectivo externos (depósitos y retiros), calculando el rendimiento geométrico compuesto sin sesgos por tamaño de aportación. "
        "El MWR/XIRR utiliza el método numérico de Brent para encontrar la raíz exacta de la ecuación del valor presente neto.",
        body_style
    ))

    story.append(Paragraph("2.2 Motor de Compatibilidad (Suitability) y Reglas de Riesgo", h2_style))
    story.append(Paragraph(
        "Implementado en <code>backend/app/services/suitability_service.py</code>. Realiza una evaluación exhaustiva previa a la ejecución de cualquier orden:"
        "<br/>1. <b>Hard Blocks (Bloqueos Duros):</b> Rechazo total e intransigente si el instrumento pertenece a una clase de activo prohibida en el perfil del cliente (ej. Derivados para perfiles Conservadores) o si el nivel de riesgo del activo supera el techo autorizado."
        "<br/>2. <b>Soft Warnings (Advertencias Suaves):</b> Notificación de advertencia con solicitud de justificación obligatoria del asesor si la operación infringe el horizonte recomendado de inversión, la necesidad de liquidez o el umbral de concentración por emisor.",
        body_style
    ))

    story.append(Paragraph("2.3 Seguridad, Control de Acceso y Bitácora Inmutable", h2_style))
    story.append(Paragraph(
        "• <b>Control de Acceso Basado en Roles (RBAC):</b> 7 roles segregados (<code>CLIENTE</code>, <code>ASESOR</code>, <code>OPERACIONES</code>, <code>RIESGOS_CUMPLIMIENTO</code>, <code>DIRECTOR_INVERSIONES</code>, <code>AUDITORIA</code>, <code>ADMIN</code>). "
        "Las contraseñas se almacenan mediante hashes bcrypt (cost factor 12) y la autenticación se gestiona con pares de tokens JWT de acceso y refresco.<br/>"
        "• <b>Inmutabilidad en Base de Datos:</b> La migración <code>0001_initial_schema.py</code> crea una función PL/pgSQL y un trigger (<code>trg_immutable_audit_logs</code>) que intercepta y arroja una excepción si algún usuario o servicio intenta ejecutar <code>UPDATE</code>, <code>DELETE</code> o <code>TRUNCATE</code> en la tabla de bitácora.<br/>"
        "• <b>Protección Anti-Formula Injection:</b> La exportación de auditoría a CSV sanitiza caracteres como <code>=</code>, <code>+</code>, <code>-</code>, <code>@</code> para neutralizar ataques en Microsoft Excel.",
        body_style
    ))

    story.append(Spacer(1, 6))

    # Section 3: Frontend & User Experience
    story.append(Paragraph("3. Desglose de Experiencia de Usuario y Frontend (React 19 + TypeScript)", h1_style))
    story.append(Paragraph(
        "• <b>Segregación Estricta de Vistas:</b> Cada rol accede únicamente a las rutas y opciones correspondientes a sus atribuciones. El portal del <b>Cliente Inversionista</b> es 100% de solo lectura, protegiendo los datos contra modificaciones accidentales o no autorizadas.<br/>"
        "• <b>Temporizador de Inactividad (Auto-Logout 5 Minutos):</b> Implementado en <code>frontend/src/layouts/AppLayout.tsx</code>. Detecta inactividad del usuario (ratón, teclado, scroll) y cierra automáticamente la sesión tras 5 minutos de inactividad, redirigiendo al login con aviso de seguridad.<br/>"
        "• <b>Asistente Chatbot Financiero con IA (<code>AIChatDrawer.tsx</code>):</b> Drawer interactivo conectado al endpoint <code>POST /api/v1/ai/chat</code>. Responde consultas en lenguaje natural sobre saldos, TWR, conceptos financieros y canalización con asesores humanos.",
        body_style
    ))

    story.append(Spacer(1, 8))

    # Section 4: Areas for Discussion and Potential Improvements
    story.append(Paragraph("4. Puntos Clave y Propuestas de Mejora para Discutir con el Equipo", h1_style))
    story.append(Paragraph(
        "Con el objetivo de llevar la plataforma a un nivel de madurez aún más alto, se proponen las siguientes opciones y alternativas para revisión técnica del equipo:",
        body_style
    ))

    proposals_headers = ["Área de Oportunidad", "Estado Actual", "Propuesta de Mejora / Alternativa", "Complejidad Estimada"]
    proposals_rows = [
        [
            Paragraph("<b>Conectores de Mercado en Tiempo Real</b>", table_cell_bold),
            Paragraph("Ingesta manual / archivos diarios de precios y tipos de cambio.", table_cell_style),
            Paragraph("Integrar un worker asíncrono (ej. Celery / Redis) que consuma feeds de precios vía WebSocket o APIs de proveedores financieros (Banxico, Yahoo Finance, Bloomberg API).", table_cell_style),
            Paragraph("Media (2 a 3 días)", table_cell_style)
        ],
        [
            Paragraph("<b>Autenticación Corporativa (MFA / SSO)</b>", table_cell_bold),
            Paragraph("Login con usuario/contraseña bcrypt y JWT tokens.", table_cell_style),
            Paragraph("Habilitar autenticación multifactor (TOTP / Google Authenticator) o integración con proveedores corporativos mediante OpenID Connect / SAML (Keycloak, Azure AD).", table_cell_style),
            Paragraph("Media (2 días)", table_cell_style)
        ],
        [
            Paragraph("<b>Reportería Regulatoria y Estados de Cuenta PDF</b>", table_cell_bold),
            Paragraph("ReportLab genera documentación técnica y scripts internos.", table_cell_style),
            Paragraph("Implementar un generador de Estados de Cuenta mensuales descargables para el cliente final con sello digital institucional y resumen fiscal de retenciones ISR.", table_cell_style),
            Paragraph("Baja a Media (1 a 2 días)", table_cell_style)
        ],
        [
            Paragraph("<b>Módulo de Backtesting & Simulación Monte Carlo</b>", table_cell_bold),
            Paragraph("Análisis histórico TWR / MWR y comparación de cortes.", table_cell_style),
            Paragraph("Añadir simulaciones de VaR (Value at Risk) paramétrico / histórico y proyecciones de Monte Carlo para la planeación de metas financieras del cliente.", table_cell_style),
            Paragraph("Media (3 días)", table_cell_style)
        ],
        [
            Paragraph("<b>Notificaciones Multicanal Push / Correo</b>", table_cell_bold),
            Paragraph("Alertas visibles en la mesa de control del portal.", table_cell_style),
            Paragraph("Añadir envío de alertas críticas por correo electrónico (SMTP / SendGrid) o Webhooks para notificar inmediatamente al asesor y oficial de cumplimiento.", table_cell_style),
            Paragraph("Baja (1 día)", table_cell_style)
        ]
    ]

    t_prop = Table([proposals_headers] + proposals_rows, colWidths=[1.6 * inch, 1.8 * inch, 2.8 * inch, 1.3 * inch])
    t_prop.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), accent_teal),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('GRID', (0,0), (-1,-1), 0.5, border_color),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, bg_light]),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 4),
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
    ]))
    story.append(t_prop)
    story.append(Spacer(1, 10))

    # Section 5: Conclusion
    story.append(Paragraph("5. Conclusión y Próximos Pasos", h1_style))
    story.append(Paragraph(
        "La plataforma se encuentra en un estado funcionalmente completo, robusto y testeado al 100% (65 pruebas unitarias e integrales en verde). "
        "Todos los requerimientos funcionales (RF-01 a RF-12) y no funcionales han sido cubiertos con estándares de calidad de software enterprise. "
        "Este documento servirá como base para la sesión de retroalimentación con el equipo a fin de priorizar las mejoras de la siguiente iteración.",
        body_style
    ))

    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"Diff PDF generated successfully at {output_path}")

if __name__ == "__main__":
    output = sys.argv[1] if len(sys.argv) > 1 else "./docs/INFORME_CAMBIOS_Y_ARQUITECTURA.pdf"
    os.makedirs(os.path.dirname(output), exist_ok=True)
    create_diff_pdf(output)
