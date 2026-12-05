# Cómo calcula Datil: valoración, bonos y rendimiento

Actualizado: 5 de diciembre de 2026 · Metodologías vigentes: **valoración v1.0.1** y **rendimiento v1.1.0** (tabla
`metodologias`; cada corte y cada cálculo de rendimiento dice con qué versión se hizo).

Todo el cálculo es Python puro, sin base de datos ni red, y por eso se prueba con números conocidos:
`backend/utils/bond_math.py` (bonos), `backend/utils/bond_engine.py` (cupones, vencimientos y reinversión),
`backend/utils/cortes.py` (corte de valoración) y `backend/utils/rendimiento.py` (TWR, TIR y resumen de un periodo).

## 1. Valoración de la cartera (RF-03)

Un **corte** es la foto de la cartera a una fecha, en pesos:

| Activo | Cómo se valúa |
|---|---|
| Acciones | último precio de mercado × tipo de cambio del día. Un precio con más de 7 días deja el corte como incompleto |
| CETES y bonos | a mercado con el vector de precios de Banxico del día; si no hay curva, a su valor devengado |
| Efectivo | el saldo del libro de movimientos |

El corte es de solo inserción: guarda cada posición con sus insumos (precio, tipo de cambio, tasa), el desglose por
portafolio y la metodología con la que se calculó. Recalcular con otra metodología crea otro corte; no pisa el anterior.

## 2. Bonos gubernamentales (convenciones de Banxico)

Tasas en porcentaje anual y días reales sobre 360 (Act/360, la convención del mercado de dinero en México).

| Instrumento | Fórmula |
|---|---|
| **CETES** (cero cupón, VN = 10) | precio = VN / (1 + r · t/360), a 7 decimales. Al vencer paga el nominal |
| CETES devengado | sube en línea recta a la tasa de compra: costo × (1 + r · días transcurridos/360) |
| CETES a mercado | VN / (1 + y · días por vencer/360), con y interpolada de la curva del día |
| **Bono M** (tasa fija, VN = 100) | cupón = VN × tasa × días reales del periodo / 360, cada 182 días; al vencer, el nominal con el último cupón |
| Bono M a mercado (precio sucio) | cada pago se descuenta periodo por periodo: ∏(1 + y · Nᵢ/360)⁻¹, por (1 + y · N₁/360)^(d/N₁) de los días corridos. Con periodos iguales es la fórmula de Banxico (1 + R)^−(j − d/N) con R = y · 182/360 |
| Precio limpio | precio sucio − intereses devengados del cupón vigente (VN × tasa × d/360) |
| **Udibono** | como el Bono M, pero en UDIS (VN = 100 UDIS) y con tasa real; cada pago se convierte a pesos con la UDI de ese día |
| **BPA** (tasa variable) | tasa del periodo = la mayor entre CETES del plazo y TPFG (BPAG28, BPAG91), o entre CETES 182 y el cambio de la UDI llevado a tasa anual, 36000 × (UDI final/UDI inicial − 1)/días (BPA182). Redondeo a 2 decimales. Valor = precio limpio del título en circulación, que converge a la par, más intereses corridos |

Reglas de operación que se simulan, como en cetesdirecto: se compra por monto y se asignan títulos enteros (truncado,
como Banxico); el mínimo es de 100 pesos; Banxico subasta los martes y liquida el jueves; un pago que cae en día inhábil
se hace el día hábil anterior; se puede vender o cambiar la reinversión hasta 3 días hábiles antes del vencimiento; la
reinversión automática va a CETES a 28 días si alcanza para 10 títulos o más.

Simplificaciones declaradas (en el código están marcadas como `shortcut`):
- Cada compra de Bono M o Udibono se simula como un bono nuevo a la par: el cupón es la tasa del día de compra.
- En los BPA el primer periodo arranca en la compra (sin intereses corridos de la emisión real).
- Para sacar el rendimiento de un precio del vector de Banxico se usa la fórmula reducida (periodos de 182 días).

## 3. Rendimiento (RF-04 y RF-09)

Entradas: la serie de patrimonio de los cortes (un valor por día) y los **flujos externos**: depósitos (+) y retiros (−).
Comprar, vender, cobrar un cupón o una caída del mercado **no** son flujos externos: son resultado. Dentro de un portafolio
también cuentan los traspasos (para él son dinero que entra o sale); en el total del cliente se anulan entre sí.

| Medida | Fórmula | Para qué sirve |
|---|---|---|
| Ganancia o pérdida | valor final − valor inicial − aportaciones + retiros | lo que el mercado hizo con el dinero, sin contar lo que se puso o sacó |
| TWR (rendimiento ponderado por tiempo) | se corta el periodo en cada flujo: Rₖ = (Vₖ − Cₖ)/Vₖ₋₁ − 1 y TWR = ∏(1 + Rₖ) − 1 | mide la gestión, sin importar cuándo entró el dinero. Es el que se compara contra otros |
| MWR (TIR ponderada por dinero) | tasa anual (Act/365) que hace cero el valor presente de lo que puso y recibió el inversionista | mide lo que vivió el cliente con sus fechas de depósito |

- Un flujo ocurre al cierre de su día: el corte de ese día ya lo incluye.
- **Un día sin corte** vale el último corte más los depósitos y menos los retiros posteriores (desde la v1.1.0): se supone
  que el mercado no se movió, pero el dinero que entró o salió sí cuenta. Sin corte, el rendimiento solo ve los flujos;
  para medir el mercado hay que generar un corte.
- Solo se anualiza desde 365 días. Un subperiodo que arranca en cero no tiene rendimiento y se omite (si no queda ninguno: N/D).
- La TIR se busca con Newton acotado y bisección; si no hay flujos de los dos signos no existe y se muestra N/D.

Ejemplo (es una de las pruebas): el 1 de enero de 2024 la cartera vale 100,000. El 1 de julio vale 110,000 y ese día se
depositan 50,000 (cierre: 160,000). El 1 de enero de 2025 vale 176,000.
- Ganancia: 176,000 − 100,000 − 50,000 = **26,000**.
- TWR: (160,000 − 50,000)/100,000 = 1.10 y 176,000/160,000 = 1.10, así que 1.10 × 1.10 − 1 = **21 %**.
- TIR: **20.9 %**, menor que el TWR porque los 50,000 solo estuvieron medio año.

## 4. Cómo se validó (5 de diciembre de 2026)

| Qué | Cómo | Resultado |
|---|---|---|
| Bonos | `test_banxico_rules` (44 pruebas): ejemplos de las notas técnicas de Banxico (precio del CETE, precio sucio del Bono MS, Udibono, Bondes D), vector de precios del 6 de noviembre de 2026, calendario e inhábiles | se reproducen exactos |
| Bono M con un pago recorrido | comparación contra el descuento compuesto calculado aparte | diferencia 0.000000 tras la corrección |
| Rendimiento | `test_rendimiento` (28 pruebas con respuesta a mano) y 300 escenarios al azar contra un cálculo independiente (TWR encadenado a mano y TIR por bisección) | peor diferencia: 8×10⁻¹⁶ en el TWR, 5×10⁻¹⁵ en la TIR, 9×10⁻¹¹ pesos en la ganancia |
| API | `test_valoracion_api`, `test_comparacion_api`, `test_tablero_api`, `test_portafolios_api` contra PostgreSQL | en verde |

Dos correcciones salieron de esta validación:
1. **Rendimiento v1.1.0.** Un día sin corte valía el último corte (0 si no había). Un depósito hecho después del último
   corte se reportaba como pérdida: un cliente que depositó 500 sin generar un corte veía "−500" en su tablero, y el TWR
   lo contaba como caída (1,000 → depósito de 500 → 1,500 daba −25 % en vez de 0 %).
2. **Valoración v1.0.1.** Si el vencimiento de un Bono M caía en jueves inhábil y se pagaba un día antes, el principal se
   descontaba con el plazo del último periodo en todos los periodos: un bono a 10 años salía 0.2 % caro.

## 5. Límites conocidos

- El rendimiento se mide entre cortes: lo que el mercado movió después del último corte no aparece hasta el siguiente.
- Los costos de transacción no se separan del rendimiento (pendiente 4 de `auditoria-mvp.md`).
- Las simplificaciones de bonos de la sección 2.
