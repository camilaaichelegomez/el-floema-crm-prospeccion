"""
clasificar_empresas.py
Clasifica y ordena las empresas de la hoja AgTech LATAM por categoría.
Trabaja sobre una COPIA del Excel para no interferir con buscar_emails_agtech.py.
"""

import os
import re
import openpyxl
from openpyxl.styles import PatternFill, Font
from copy import copy

# ─── CONFIGURACIÓN ────────────────────────────────────────────────────────────
CARPETA = os.path.dirname(os.path.abspath(__file__))
EXCEL_ORIGEN = os.path.join(CARPETA, "Base_Camila.xlsx")
EXCEL_SALIDA = os.path.join(CARPETA, "Base_Camila_clasificada.xlsx")
SHEET_NAME = "AgTech LATAM"

# ─── CATEGORÍAS Y PALABRAS CLAVE ──────────────────────────────────────────────
CATEGORIAS = {
    "🔥 AgTech": [
        "tech", "tecnolog", "precision", "precis", "drone", "robot", "iot",
        "software", "digital", "data", "satelit", "sensor", "automati",
        "inteligencia", "artificial", "machine", "smart", "agrotech",
        "agtech", "biotech", "biotecnolog", "genomic", "genómic",
        "innovaci", "soluciones tecnol", "plataforma", "app ", "sistema",
        "monitoreo", "trazabil", "laboratorio", "análisis", "analisis",
        "fotogrametr", "mapeo", "gis", "teledetecc",
    ],
    "✅ Agroinsumos": [
        "insumo", "fertiliz", "agroquim", "agroquím", "fitosanit",
        "pesticid", "herbicid", "fungicid", "insecticid", "semilla",
        "semillero", "bioinsumo", "bioestimul", "nutricion", "nutrición",
        "abono", "compost", "sustrato", "riego", "irrigac",
        "tattersall", "anasac", "basf", "syngenta", "bayer", "dow",
        "corteva", "yara", "haifa", "stoller",
    ],
    "🚜 Maquinaria Agrícola": [
        "maquinaria", "maquinar", "implement", "tractor", "cosechadora",
        "pulverizador", "equipo agr", "repuesto", "parts", "eirl",
        "maq ", " maq", "mecaniz",
    ],
    "🌿 Agrícola / Ganadero": [
        "agricol", "agrícol", "ganadero", "ganadería", "ganadera",
        "pecuario", "fundo", "hacienda", "campo", "plantines", "plantin",
        "vivero", "forestal", "fruticola", "frutícola", "viñedo",
        "vitivinicola", "apicola", "apícola", "acuicola", "acuícola",
        "porcino", "avicola", "avícola",
    ],
    "🏛️ Institucional": [
        "universidad", "instituto", "fundacion", "fundación", "odepa",
        "ministerio", "gobierno", "municipio", "municipalidad", "seremi",
        "indap", "corfo", "sag ", "inia ", "ciren", "gtt",
        "asociacion", "asociación", "corporacion", "corporación",
        "camara ", "cámara ", "federacion", "federación", "cooperativa",
        "colegios", "colegio", "escuela", "academia",
    ],
    "🌳 Jardinería / Paisajismo": [
        "jardin", "jardín", "paisaj", "ornament", "flores", "floral",
        "vivero ornament", "grass", "césped", "cesped", "parque",
        "verde urbano",
    ],
    "🏢 Comercial / Distribución": [
        "comercial", "distribu", "importadora", "exportadora",
        "proveedor", "suministro", "logistic", "transporte", "almacen",
        "bodega",
    ],
    "🔬 Consultoría / Servicios": [
        "consultora", "consultor", "asesoria", "asesoría", "servicio",
        "gestion", "gestión", "administr", "capacitacion", "capacitación",
        "extension", "extensión",
    ],
}

ORDEN_CATEGORIAS = [
    "🔥 AgTech",
    "✅ Agroinsumos",
    "🚜 Maquinaria Agrícola",
    "🌿 Agrícola / Ganadero",
    "🏢 Comercial / Distribución",
    "🔬 Consultoría / Servicios",
    "🏛️ Institucional",
    "🌳 Jardinería / Paisajismo",
    "❓ Revisar",
]

COLORES = {
    "🔥 AgTech":                "FF4CAF50",  # verde
    "✅ Agroinsumos":           "FF8BC34A",  # verde claro
    "🚜 Maquinaria Agrícola":   "FFFFC107",  # amarillo
    "🌿 Agrícola / Ganadero":   "FFA5D6A7",  # verde pálido
    "🏢 Comercial / Distribución": "FF90CAF9",  # azul claro
    "🔬 Consultoría / Servicios":  "FFCE93D8",  # lila
    "🏛️ Institucional":         "FFFFCC80",  # naranja pálido
    "🌳 Jardinería / Paisajismo":  "FF80CBC4",  # turquesa
    "❓ Revisar":               "FFEEEEEE",  # gris
}

# ─── FUNCIONES ────────────────────────────────────────────────────────────────

def clasificar(nombre):
    if not nombre:
        return "❓ Revisar"
    n = str(nombre).lower()
    for categoria, palabras in CATEGORIAS.items():
        for palabra in palabras:
            if palabra in n:
                return categoria
    return "❓ Revisar"

def main():
    print(f"📂 Cargando {EXCEL_ORIGEN}...")
    wb = openpyxl.load_workbook(EXCEL_ORIGEN)
    ws = wb[SHEET_NAME]

    headers = [cell.value for cell in ws[1]]
    col_empresa = headers.index("Empresa") + 1

    # Agregar columna Categoría si no existe
    if "Categoría" not in headers:
        col_cat = len(headers) + 1
        ws.cell(row=1, column=col_cat, value="Categoría")
        ws.cell(row=1, column=col_cat).font = Font(bold=True)
    else:
        col_cat = headers.index("Categoría") + 1

    print("🏷️  Clasificando empresas...")

    # Leer todas las filas
    filas = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        filas.append(list(row))

    # Clasificar
    conteo = {cat: 0 for cat in ORDEN_CATEGORIAS}
    for fila in filas:
        empresa = fila[col_empresa - 1] if len(fila) >= col_empresa else None
        categoria = clasificar(empresa)
        # Asegurar que la fila tenga espacio para la columna categoría
        while len(fila) < col_cat:
            fila.append(None)
        fila[col_cat - 1] = categoria
        conteo[categoria] = conteo.get(categoria, 0) + 1

    # Ordenar por categoría
    orden_map = {cat: i for i, cat in enumerate(ORDEN_CATEGORIAS)}
    filas.sort(key=lambda f: orden_map.get(f[col_cat - 1] if len(f) >= col_cat else "❓ Revisar", 99))

    print("📝 Escribiendo Excel ordenado...")

    # Limpiar filas existentes
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.value = None

    # Escribir filas ordenadas con color
    for i, fila in enumerate(filas, start=2):
        categoria = fila[col_cat - 1] if len(fila) >= col_cat else "❓ Revisar"
        color_hex = COLORES.get(categoria, "FFEEEEEE")
        fill = PatternFill(start_color=color_hex, end_color=color_hex, fill_type="solid")
        for j, valor in enumerate(fila, start=1):
            cell = ws.cell(row=i, column=j, value=valor)
            cell.fill = fill

    wb.save(EXCEL_SALIDA)

    print(f"\n✅ LISTO → {EXCEL_SALIDA}")
    print("\n📊 Resumen por categoría:")
    for cat in ORDEN_CATEGORIAS:
        print(f"   {cat}: {conteo.get(cat, 0)} empresas")

if __name__ == "__main__":
    main()
