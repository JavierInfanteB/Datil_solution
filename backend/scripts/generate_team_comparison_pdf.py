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
            self.drawString(36, 11 * inch - 30, "Dátil Solutions — Comparativa de Ramas y Evolución de Arquitectura")
            self.drawRightString(8.5 * inch - 36, 11 * inch - 30, "Reporte Técnico de Integración")
            self.setStrokeColor(colors.HexColor("#cbd5e1"))
            self.setLineWidth(0.5)
            self.line(36, 11 * inch - 34, 8.5 * inch - 36, 11 * inch - 34)

        # Footer
        self.setStrokeColor(colors.HexColor("#cbd5e1"))
        self.setLineWidth(0.5)
        self.line(36, 40, 8.5 * inch - 36, 40)
        self.drawString(36, 28, "Confidencial · Comparativa Multi-Rama vs feature/plataforma-cartera")
        page_text = f"Página {self._pageNumber} de {page_count}"
        self.drawRightString(8.5 * inch - 36, 28, page_text)
        self.restoreState()

def build_pdf(output_pdf_path):
    doc = SimpleDocTemplate(
        output_pdf_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=46,
        bottomMargin=48
    )

    styles = getSampleStyleSheet()

    primary_color = colors.HexColor("#0f172a") # Slate 900
    accent_blue = colors.HexColor("#1e40af")   # Blue 800
    accent_teal = colors.HexColor("#0f766e")   # Teal 700
    text_color = colors.HexColor("#334155")    # Slate 700
    muted_color = colors.HexColor("#64748b")   # Slate 500
    bg_light = colors.HexColor("#f8fafc")      # Slate 50
    border_color = colors.HexColor("#e2e8f0")  # Slate 200

    title_style = ParagraphStyle(
        'DocTitle', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=20, leading=24,
        textColor=primary_color, spaceAfter=4
    )

    subtitle_style = ParagraphStyle(
        'DocSubtitle', parent=styles['Normal'],
        fontName='Helvetica', fontSize=10, leading=14,
        textColor=accent_teal, spaceAfter=10
    )

    h1_style = ParagraphStyle(
        'SectionH1', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=12, leading=16,
        textColor=accent_blue, spaceBefore=12, spaceAfter=6,
        keepWithNext=True
    )

    h2_style = ParagraphStyle(
        'SectionH2', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=9.5, leading=13,
        textColor=primary_color, spaceBefore=8, spaceAfter=3,
        keepWithNext=True
    )

    body_style = ParagraphStyle(
        'DocBody', parent=styles['Normal'],
        fontName='Helvetica', fontSize=8, leading=11.5,
        textColor=text_color, spaceAfter=4
    )

    table_header_style = ParagraphStyle(
        'TableHeader', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=7.5, leading=9.5,
        textColor=colors.white
    )

    table_cell_style = ParagraphStyle(
        'TableCell', parent=styles['Normal'],
        fontName='Helvetica', fontSize=7, leading=9.5,
        textColor=text_color
    )

    table_cell_bold = ParagraphStyle(
        'TableCellBold', parent=table_cell_style,
        fontName='Helvetica-Bold'
    )

    callout_style = ParagraphStyle(
        'CalloutText', parent=styles['Normal'],
        fontName='Helvetica-Oblique', fontSize=7.5, leading=11,
        textColor=colors.HexColor("#1e293b")
    )

    tag_conserved = "<font color='#047857'><b>[CONSERVADO]</b></font>"
    tag_adapted = "<font color='#1d4ed8'><b>[ADAPTADO]</b></font>"
    tag_new = "<font color='#7c3aed'><b>[NUEVO]</b></font>"
    tag_refactored = "<font color='#b45309'><b>[REFACTORIZADO]</b></font>"

    story = []

    # Title Block
    story.append(Paragraph("REPORTE COMPARATIVO: RAMAS ORIGINALES VS. RAMA PRINCIPAL", title_style))
    story.append(Paragraph("Plataforma de Cartera de Inversión — Dátil Solutions · Análisis de Integración Técnica", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=accent_blue, spaceBefore=0, spaceAfter=8))

    # Executive Summary Box
    summary_text = """
    <b>Resumen Ejecutivo:</b> Este informe técnico compara el trabajo distribuido en las 12 ramas del repositorio (<code>main</code>, <code>dev</code>, <code>Backend</code>, <code>datil-seguridad</code>, <code>docs/modelo-er-27-tablas</code>, <code>feature/postgresql-datil</code>, <code>fix/calculos-banxico</code>, <code>ia/agente-con-pruebas</code>, <code>luna/frontend-auditoria</code>, <code>Estilisacion-de-cartera</code>, <code>pruebas</code>) contra la rama consolidada <b><code>feature/plataforma-cartera</code></b>. Se detalla cómo los aportes originales del equipo fueron integrados, normalizados y robustecidos para garantizar el 100% de los requerimientos funcionales (RF-01 a RF-12), la segregación de 7 roles, la precisión matemática de valuación y los estándares de seguridad bancaria.
    """
    card_table = Table([[Paragraph(summary_text, callout_style)]], colWidths=[7.5 * inch])
    card_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f1f5f9")),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#cbd5e1")),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(card_table)
    story.append(Spacer(1, 8))

    # Section 1: Comparative Table by Module
    story.append(Paragraph("1. Tabla Comparativa por Módulo y Estado de Integración", h1_style))
    
    t1_headers = ["Área / Módulo", "Estado de Integración", "Aporte Original del Equipo", "Evolución en feature/plataforma-cartera"]
    t1_rows = [
        [
            Paragraph("<b>Base de Datos & Esquema</b>", table_cell_bold),
            Paragraph(f"{tag_adapted}<br/>{tag_new}", table_cell_style),
            Paragraph("Ramas <code>docs/modelo-er-27-tablas</code> y <code>feature/postgresql-datil</code> proponían un esquema de 27 tablas con scripts SQL aislados.", table_cell_style),
            Paragraph("Se consolidó un modelo de datos óptimo de <b>15 tablas</b> con tipos ENUM nativos, precisión monetaria <code>NUMERIC(18,6)</code> y migraciones reproducibles con Alembic.", table_cell_style)
        ],
        [
            Paragraph("<b>Auditoría Forense</b>", table_cell_bold),
            Paragraph(f"{tag_new}<br/>{tag_adapted}", table_cell_style),
            Paragraph("Registros en tablas estándar sin protección estricta contra manipulación interna.", table_cell_style),
            Paragraph("Se creó un <b>Trigger PL/pgSQL</b> (<code>trg_immutable_audit_logs</code>) en PostgreSQL que bloquea UPDATE/DELETE/TRUNCATE. Exportación CSV sanitizada anti-fórmulas.", table_cell_style)
        ],
        [
            Paragraph("<b>Motor de Valuación (MtM)</b>", table_cell_bold),
            Paragraph(f"{tag_refactored}<br/>{tag_adapted}", table_cell_style),
            Paragraph("Rama <code>fix/calculos-banxico</code> implementaba caché de 15s para llamadas a Yahoo y cálculos básicos de precios.", table_cell_style),
            Paragraph("Se implementó un motor completo Mark-to-Market con convención de cupones Act/365 para Bonos M, descuento de CETES y pivotes de divisas (USD/EUR a MXN).", table_cell_style)
        ],
        [
            Paragraph("<b>Rendimientos GIPS (TWR / MWR)</b>", table_cell_bold),
            Paragraph(f"{tag_new}", table_cell_style),
            Paragraph("Métricas parciales o no estandarizadas sin ponderación temporal estricta.", table_cell_style),
            Paragraph("Implementación formal de TWR por subperiodos (eliminando sesgo por depósitos/retiros) y MWR/XIRR mediante método numérico de Brent.", table_cell_style)
        ],
        [
            Paragraph("<b>Ingesta y Conciliación</b>", table_cell_bold),
            Paragraph(f"{tag_new}", table_cell_style),
            Paragraph("No existía pipeline automatizado con validación de integridad.", table_cell_style),
            Paragraph("Parsers CSV/JSON con autodetección de delimitadores, hash SHA-256 para evitar duplicidad, costeo promedio ponderado y conciliación diaria.", table_cell_style)
        ],
        [
            Paragraph("<b>Idoneidad & Perfiles</b>", table_cell_bold),
            Paragraph(f"{tag_adapted}<br/>{tag_new}", table_cell_style),
            Paragraph("Ramas <code>dev</code> y <code>main</code> mostraban nivel de riesgo simplificado (bajo, medio, alto).", table_cell_style),
            Paragraph("Cuestionario normativo formal (0–100 pts, 5 categorías, vigencia 365 días) y matriz pre-transaccional de <b>Hard Blocks</b> (bloqueo total) vs <b>Soft Warnings</b>.", table_cell_style)
        ],
        [
            Paragraph("<b>Vigilancia & Alertas</b>", table_cell_bold),
            Paragraph(f"{tag_adapted}<br/>{tag_new}", table_cell_style),
            Paragraph("Rama <code>Estilisacion-de-cartera</code> exploraba botones visuales de aviso a clientes.", table_cell_style),
            Paragraph("Mesa de control integral de alertas: Emisor (&le;15%), Sector (&le;35%), FX (&le;25%), Drawdown (&le;-10%), vencimiento de bonos (30, 15, 3 días) y SLAs.", table_cell_style)
        ],
        [
            Paragraph("<b>Seguridad & Sesiones</b>", table_cell_bold),
            Paragraph(f"{tag_conserved}<br/>{tag_adapted}", table_cell_style),
            Paragraph("Rama <code>datil-seguridad</code> introdujo buenas prácticas de seguridad de cuenta.", table_cell_style),
            Paragraph("Se estandarizó autenticación JWT (access/refresh), hashing bcrypt (cost 12), cabeceras HTTP seguras y <b>auto-logout bancario a los 5 min de inactividad</b>.", table_cell_style)
        ],
        [
            Paragraph("<b>Agente Asistente IA</b>", table_cell_bold),
            Paragraph(f"{tag_adapted}<br/>{tag_new}", table_cell_style),
            Paragraph("Ramas <code>feature/ai-agent</code> e <code>ia/agente-con-pruebas</code> crearon prototipos con límites de tasa (429).", table_cell_style),
            Paragraph("Se construyó un servicio robusto con fallback determinístico (resúmenes de cartera, explicación de alertas) y un Chatbot interactivo (<code>AIChatDrawer</code>).", table_cell_style)
        ],
        [
            Paragraph("<b>Frontend Multi-Rol</b>", table_cell_bold),
            Paragraph(f"{tag_adapted}<br/>{tag_new}", table_cell_style),
            Paragraph("Rama <code>luna/frontend-auditoria</code> auditó pantallas, mapas de navegación y capturas.", table_cell_style),
            Paragraph("Se implementó una SPA en React 19 + TypeScript con 8 vistas para 7 roles, garantizando que el portal del Cliente sea <b>100% de solo lectura</b>.", table_cell_style)
        ],
        [
            Paragraph("<b>Pruebas Automatizadas</b>", table_cell_bold),
            Paragraph(f"{tag_adapted}<br/>{tag_new}", table_cell_style),
            Paragraph("Rama <code>pruebas</code> incluía pruebas iniciales exploratorias por rol.", table_cell_style),
            Paragraph("Suite exhaustiva de <b>65 pruebas unitarias e integrales</b> con <code>pytest</code> cubriendo matemáticas, seguridad, idoneidad, ingesta y conciliación.", table_cell_style)
        ]
    ]

    t1 = Table([t1_headers] + t1_rows, colWidths=[1.3 * inch, 1.1 * inch, 2.4 * inch, 2.7 * inch])
    t1.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), accent_blue),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('GRID', (0,0), (-1,-1), 0.5, border_color),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, bg_light]),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
        ('LEFTPADDING', (0,0), (-1,-1), 4),
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
    ]))
    story.append(t1)
    story.append(Spacer(1, 8))

    # Section 2: Detailed Changes per Branch
    story.append(Paragraph("2. Detalle de Integración y Adaptación por Rama Original", h1_style))

    branches_details = [
        ("Rama origin/docs/modelo-er-27-tablas & feature/postgresql-datil",
         "El equipo propuso un modelo conceptual de 27 entidades. En la rama activa se optimizó a 15 tablas para evitar sobrecarga relacional y bloqueos en transacciones concurrentes, manteniendo el 100% de la semántica de cuentas, portafolios, órdenes, valuaciones y bitácora. Archivos: backend/app/models/*.py, backend/alembic/versions/0001_initial_schema.py."),
        
        ("Rama origin/fix/calculos-banxico",
         "La idea de almacenar en caché precios y consultar cotizaciones se integró formalmente dentro del servicio MarketPrice / ExchangeRate con fuentes históricas manuales y automáticas, agregando el soporte de devengo de intereses de bonos cupón cero (CETES) y bonos con tasa fija (Bonos M). Archivos: backend/app/services/valuation_engine.py, backend/app/services/finance_math.py."),
        
        ("Rama origin/datil-seguridad & origin/Backend",
         "Los controles de seguridad y permisos de menú se tradujeron en un sistema estricto de Role-Based Access Control (RBAC) con dependencias require_roles(...) en FastAPI y Guards en React Router. Se agregó el logout automático por inactividad a los 5 minutos. Archivos: backend/app/core/auth.py, backend/app/core/security.py, frontend/src/layouts/AppLayout.tsx."),
        
        ("Rama origin/ia/agente-con-pruebas & feature/ai-agent",
         "La arquitectura del agente fue desacoplada para evitar dependencias obligatorias de API keys externas en producción. Se implementó una arquitectura de doble vía: llamada a LLM cuando existe clave, y fallback determinístico inmediato si no hay conexión o se superan límites. Archivos: backend/app/services/ai_service.py, frontend/src/components/AIChatDrawer.tsx."),
        
        ("Rama origin/luna/frontend-auditoria & Estilisacion-de-cartera",
         "Los hallazgos de diseño y requerimientos de visualización se implementaron con Tailwind CSS y componentes modulares accesibles. Se aseguró que el Cliente Inversionista no tenga botones de edición ni accesos a funciones operativas. Archivos: frontend/src/pages/ClientPortal.tsx, AdvisorDashboard.tsx, OperationsConsole.tsx, etc.")
    ]

    for title, desc in branches_details:
        story.append(Paragraph(f"• <b>{title}</b>", h2_style))
        story.append(Paragraph(desc, body_style))

    story.append(Spacer(1, 6))

    # Section 3: Recommendations for the Team
    story.append(Paragraph("3. Recomendaciones y Siguientes Pasos para el Equipo", h1_style))
    recs = [
        "<b>Frontend & UX:</b> Revisar que los nuevos componentes (<code>AIChatDrawer</code>, modal de idoneidad y alertas) se ajusten a las guías de estilo institucionales de Dátil Solutions.",
        "<b>Backend & Datos:</b> Trabajar siempre sobre las migraciones de Alembic (<code>alembic upgrade head</code>) en lugar de crear tablas manuales, para mantener la coherencia del disparador de auditoría.",
        "<b>Riesgos & Negocio:</b> Validar las ponderaciones del cuestionario de 0 a 100 puntos y ajustar los porcentajes de concentración por segmento si el comité de inversión así lo determina.",
        "<b>QA & CI/CD:</b> Ejecutar <code>docker compose exec backend pytest</code> antes de cualquier merge para garantizar que las 65 pruebas automatizadas sigan pasando al 100%."
    ]
    for r in recs:
        story.append(Paragraph(f"✓ {r}", body_style))

    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"PDF generated successfully at {output_pdf_path}")

def build_html(output_html_path):
    html_content = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>Comparativa de Ramas y Evolución del Proyecto — Dátil Solutions</title>
<style>
  @page { size: letter; margin: 15mm; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; color: #334155; line-height: 1.45; font-size: 12px; margin: 0; padding: 20px; background: #fff; }
  h1 { font-size: 20px; color: #0f172a; margin-bottom: 4px; }
  .subtitle { font-size: 13px; color: #0f766e; margin-bottom: 12px; font-weight: 500; }
  hr { border: none; border-top: 2px solid #1e40af; margin: 10px 0 16px 0; }
  .callout { background: #f1f5f9; border-left: 4px solid #1e40af; padding: 10px 14px; border-radius: 4px; margin-bottom: 16px; font-size: 11.5px; }
  h2 { font-size: 14px; color: #1e40af; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; margin-top: 18px; margin-bottom: 8px; }
  h3 { font-size: 12px; color: #0f172a; margin-top: 10px; margin-bottom: 4px; }
  table { width: 100%; border-collapse: collapse; margin-bottom: 16px; font-size: 11px; }
  th { background: #1e40af; color: #fff; text-align: left; padding: 6px 8px; font-weight: 600; }
  td { padding: 6px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }
  tr:nth-child(even) td { background: #f8fafc; }
  .badge { display: inline-block; padding: 2px 6px; border-radius: 3px; font-size: 10px; font-weight: bold; }
  .badge-conserved { background: #d1fae5; color: #065f46; }
  .badge-adapted { background: #dbeafe; color: #1e40af; }
  .badge-new { background: #ede9fe; color: #6b21a8; }
  .badge-refactored { background: #fef3c7; color: #92400e; }
  ul { padding-left: 18px; margin-top: 4px; margin-bottom: 10px; }
  li { margin-bottom: 4px; }
  @media print {
    body { padding: 0; }
    .page-break { page-break-before: always; }
  }
</style>
</head>
<body>
  <h1>REPORTE COMPARATIVO: RAMAS ORIGINALES VS. RAMA PRINCIPAL</h1>
  <div class="subtitle">Plataforma de Cartera de Inversión — Dátil Solutions · Análisis de Integración Técnica</div>
  <hr/>

  <div class="callout">
    <strong>Resumen Ejecutivo:</strong> Este informe compara las ramas del repositorio (<code>main</code>, <code>dev</code>, <code>Backend</code>, <code>datil-seguridad</code>, <code>docs/modelo-er-27-tablas</code>, <code>feature/postgresql-datil</code>, <code>fix/calculos-banxico</code>, <code>ia/agente-con-pruebas</code>, <code>luna/frontend-auditoria</code>, <code>Estilisacion-de-cartera</code>, <code>pruebas</code>) contra la rama consolidada <strong><code>feature/plataforma-cartera</code></strong>. Explica cómo se integraron y normalizaron las contribuciones del equipo para cumplir al 100% con los requerimientos (RF-01 a RF-12).
  </div>

  <h2>1. Tabla Comparativa por Módulo y Estado de Integración</h2>
  <table>
    <thead>
      <tr>
        <th style="width: 18%;">Módulo / Área</th>
        <th style="width: 15%;">Estado</th>
        <th style="width: 32%;">Aporte Original del Equipo</th>
        <th style="width: 35%;">Evolución en feature/plataforma-cartera</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td><strong>Base de Datos</strong></td>
        <td><span class="badge badge-adapted">ADAPTADO</span> <span class="badge badge-new">NUEVO</span></td>
        <td>Ramas <code>modelo-er-27-tablas</code> y <code>postgresql-datil</code> proponían 27 tablas en scripts SQL sueltos.</td>
        <td>Consolidación en <strong>15 tablas optimizadas</strong> con tipos ENUM nativos, precisión <code>NUMERIC(18,6)</code> y migraciones Alembic.</td>
      </tr>
      <tr>
        <td><strong>Auditoría Forense</strong></td>
        <td><span class="badge badge-new">NUEVO</span> <span class="badge badge-adapted">ADAPTADO</span></td>
        <td>Registros estándar sin protección a nivel de motor de base de datos.</td>
        <td><strong>Trigger PL/pgSQL</strong> inmutable (bloquea UPDATE/DELETE/TRUNCATE) y sanitización anti-fórmulas en CSV.</td>
      </tr>
      <tr>
        <td><strong>Valuación (MtM)</strong></td>
        <td><span class="badge badge-refactored">REFACTORIZADO</span></td>
        <td>Rama <code>fix/calculos-banxico</code> implementaba caché de 15s para precios Yahoo.</td>
        <td>Motor Mark-to-Market institucional: cupones Act/365 en Bonos M, descuento CETES y pivote multimoneda.</td>
      </tr>
      <tr>
        <td><strong>Rendimientos (GIPS)</strong></td>
        <td><span class="badge badge-new">NUEVO</span></td>
        <td>No existía cálculo estandarizado de rendimientos.</td>
        <td>Doble motor: <strong>TWR</strong> ponderado en el tiempo y <strong>MWR/XIRR</strong> mediante aproximación de Brent.</td>
      </tr>
      <tr>
        <td><strong>Ingesta & Conciliación</strong></td>
        <td><span class="badge badge-new">NUEVO</span></td>
        <td>Sin pipeline de ingesta automatizado.</td>
        <td>Parsers CSV/JSON masivos con hash SHA-256 (idempotencia), costo promedio ponderado y conciliación diaria.</td>
      </tr>
      <tr>
        <td><strong>Idoneidad & Riesgo</strong></td>
        <td><span class="badge badge-adapted">ADAPTADO</span> <span class="badge badge-new">NUEVO</span></td>
        <td>Ramas <code>dev</code> y <code>main</code> clasificaban riesgo simplificado (bajo, medio, alto).</td>
        <td>Cuestionario normativo 0–100 pts (5 perfiles, vigencia 365 d) y matriz de <strong>Hard Blocks</strong> vs <strong>Soft Warnings</strong>.</td>
      </tr>
      <tr>
        <td><strong>Vigilancia & Alertas</strong></td>
        <td><span class="badge badge-adapted">ADAPTADO</span> <span class="badge badge-new">NUEVO</span></td>
        <td>Rama <code>Estilisacion-de-cartera</code> exploraba avisos visuales para consultores.</td>
        <td>Mesa de alertas: Emisor (&le;15%), Sector (&le;35%), FX (&le;25%), Drawdown (&le;-10%), vencimiento de bonos y SLAs.</td>
      </tr>
      <tr>
        <td><strong>Seguridad & Sesiones</strong></td>
        <td><span class="badge badge-conserved">CONSERVADO</span> <span class="badge badge-adapted">ADAPTADO</span></td>
        <td>Rama <code>datil-seguridad</code> introdujo buenas prácticas de cuenta.</td>
        <td>JWT access/refresh, bcrypt cost 12, cabeceras seguras y <strong>auto-logout tras 5 min de inactividad</strong>.</td>
      </tr>
      <tr>
        <td><strong>Agente Asistente IA</strong></td>
        <td><span class="badge badge-adapted">ADAPTADO</span> <span class="badge badge-new">NUEVO</span></td>
        <td>Ramas <code>ai-agent</code> e <code>ia/agente-con-pruebas</code> crearon prototipos con límites (429).</td>
        <td>Servicio de narrativas de cartera con fallback determinístico y Chatbot interactivo (<code>AIChatDrawer</code>).</td>
      </tr>
      <tr>
        <td><strong>Frontend Multi-Rol</strong></td>
        <td><span class="badge badge-adapted">ADAPTADO</span> <span class="badge badge-new">NUEVO</span></td>
        <td>Rama <code>luna/frontend-auditoria</code> analizó mapas de navegación y capturas.</td>
        <td>SPA en React 19 + TypeScript con 8 vistas para 7 roles (Cliente 100% solo lectura, Asesor, Operaciones, etc.).</td>
      </tr>
      <tr>
        <td><strong>Pruebas Automatizadas</strong></td>
        <td><span class="badge badge-adapted">ADAPTADO</span> <span class="badge badge-new">NUEVO</span></td>
        <td>Rama <code>pruebas</code> incluía pruebas exploratorias iniciales.</td>
        <td>Suite de <strong>65 pruebas unitarias e integrales</strong> con pytest pasando al 100%.</td>
      </tr>
    </tbody>
  </table>

  <h2>2. Detalle de Cambios por Rama Original</h2>
  <ul>
    <li><strong>origin/docs/modelo-er-27-tablas & feature/postgresql-datil:</strong> Se integró el modelo relacional reduciendo la sobrecarga a 15 tablas maestras para evitar cuellos de botella en PostgreSQL.</li>
    <li><strong>origin/fix/calculos-banxico:</strong> Se consolidó la ingesta de precios dentro del motor Mark-to-Market incorporando devengo Act/365 en Bonos M y descuento en CETES.</li>
    <li><strong>origin/datil-seguridad & origin/Backend:</strong> Se integró la segregación de 7 roles (RBAC) y se añadió el temporizador de inactividad bancaria a los 5 minutos.</li>
    <li><strong>origin/ia/agente-con-pruebas:</strong> Se implementó la arquitectura resiliente con fallback para que el asistente funcione incluso sin API key de terceros.</li>
    <li><strong>origin/luna/frontend-auditoria & Estilisacion-de-cartera:</strong> Se refinaron las 8 vistas en React 19 asegurando la segregación estricta y el modo solo lectura del inversionista.</li>
  </ul>

  <h2>3. Recomendaciones para el Equipo</h2>
  <ul>
    <li><strong>Frontend:</strong> Mantener la segregación de vistas y validar la experiencia en pantallas móviles y de escritorio.</li>
    <li><strong>Backend:</strong> Realizar cualquier cambio en la estructura de base de datos a través de migraciones de Alembic.</li>
    <li><strong>QA:</strong> Ejecutar <code>docker compose exec backend pytest</code> antes de realizar nuevos merges a la rama.</li>
  </ul>
</body>
</html>
"""
    with open(output_html_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    print(f"HTML generated successfully at {output_html_path}")

if __name__ == "__main__":
    pdf_out = "./docs/comparativa_cambios_proyecto.pdf"
    html_out = "./docs/comparativa_cambios_proyecto.html"
    os.makedirs(os.path.dirname(pdf_out), exist_ok=True)
    build_pdf(pdf_out)
    build_html(html_out)
