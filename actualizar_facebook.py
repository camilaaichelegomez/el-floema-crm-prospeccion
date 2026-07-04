#!/usr/bin/env python3
"""
actualizar_facebook.py
Lee el Excel existente y agrega Facebook_URL, Facebook_Estado
y Oportunidad_Venta a cada fila sin re-consultar Google Places.
"""

import re
import sys
import time
import requests
import openpyxl
from bs4 import BeautifulSoup
from urllib.parse import quote_plus, urlparse, parse_qs
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.utils import get_column_letter

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ARCHIVO = "prospectos_los_rios.xlsx"

PAUSA_FB_BUSQUEDA = 2.5
PAUSA_FB_ANALISIS = 1.5

HEADERS_BROWSER = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_FB_EXCLUIR = re.compile(
    r"facebook\.com/(?:login|sharer|share\.php|watch|hashtag|dialog|"
    r"groups/|events/|marketplace|gaming|stories|reel|help|privacy|"
    r"terms|ads|business/help|photo|video|permalink)",
    re.IGNORECASE,
)


# ── Facebook helpers ───────────────────────────────────────────────────────────

def _es_url_fb_valida(url: str) -> bool:
    if not url or "facebook.com" not in url.lower():
        return False
    if _FB_EXCLUIR.search(url):
        return False
    path = urlparse(url).path.strip("/")
    return len(path) >= 2


def buscar_facebook(nombre: str, ciudad: str) -> str:
    query = quote_plus(f"{nombre} {ciudad} facebook")
    ddg_url = f"https://html.duckduckgo.com/html/?q={query}"
    try:
        resp = requests.get(ddg_url, headers=HEADERS_BROWSER, timeout=15)
        if resp.status_code != 200:
            return ""
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "uddg=" in href:
                qs = parse_qs(urlparse(href).query)
                candidatos = qs.get("uddg", [])
                if candidatos and _es_url_fb_valida(candidatos[0]):
                    return candidatos[0].split("?")[0].rstrip("/")
            if _es_url_fb_valida(href):
                return href.split("?")[0].rstrip("/")
    except Exception:
        pass
    return ""


def _get_meta(soup: BeautifulSoup, prop: str) -> str:
    tag = (
        soup.find("meta", attrs={"property": prop}) or
        soup.find("meta", attrs={"name": prop})
    )
    return (tag.get("content") or "").strip() if tag else ""


def analizar_facebook(url: str) -> str:
    if not url:
        return "SIN FACEBOOK"
    try:
        resp = requests.get(url, headers=HEADERS_BROWSER, timeout=15, allow_redirects=True)
        if "login" in resp.url or "checkpoint" in resp.url or resp.status_code >= 400:
            return "SIN FACEBOOK"
        soup = BeautifulSoup(resp.text, "html.parser")
        html_lower = resp.text.lower()
        og_title  = _get_meta(soup, "og:title")
        og_desc   = _get_meta(soup, "og:description")
        og_image  = _get_meta(soup, "og:image")
        if not og_title:
            return "SIN FACEBOOK"
        tiene_imagen_custom = bool(
            og_image and
            "static.xx.fbcdn.net/rsrc.php" not in og_image and
            "facebook.com/rsrc.php" not in og_image
        )
        tiene_descripcion  = len(og_desc) > 30
        tiene_publicaciones = any(w in html_lower for w in [
            "publicaciones", "posts", "fotos", "photos", "reels", "hace ", "horas", "días"
        ])
        tiene_seguidores = bool(re.search(
            r'[\d][\d\s.,]+\s*(seguidores|followers|me gusta|likes|personas)',
            html_lower
        ))
        if tiene_seguidores and tiene_imagen_custom and tiene_descripcion:
            return "PROFESIONAL"
        elif tiene_imagen_custom and (tiene_descripcion or tiene_publicaciones):
            return "ACTIVO"
        else:
            return "BÁSICO"
    except Exception:
        return "SIN FACEBOOK"


def calcular_oportunidad(estado_web: str, facebook_estado: str) -> str:
    web_ok = estado_web == "WEB OK"
    fb_trabajado = facebook_estado in ("ACTIVO", "PROFESIONAL")
    if not web_ok and not fb_trabajado:
        return "WEB + REDES"
    elif fb_trabajado and not web_ok:
        return "SOLO WEB"
    elif web_ok and not fb_trabajado:
        return "GESTIÓN REDES"
    else:
        return "SOFTWARE/OTRO"


def color_fill(hex_color: str) -> PatternFill:
    return PatternFill(start_color=hex_color, end_color=hex_color, fill_type="solid")


# ── Colores para nuevas columnas según estado ──────────────────────────────────

FB_COLORES = {
    "SIN FACEBOOK": "FFCCCC",  # rojo suave
    "BÁSICO":       "FFE5CC",  # naranja suave
    "ACTIVO":       "FFFACC",  # amarillo suave
    "PROFESIONAL":  "CCFFCC",  # verde suave
}

OP_COLORES = {
    "WEB + REDES":   "FF6B6B",  # rojo — oportunidad máxima
    "SOLO WEB":      "FFA07A",  # salmón
    "GESTIÓN REDES": "FFD700",  # amarillo
    "SOFTWARE/OTRO": "90EE90",  # verde
}


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    print("=" * 65)
    print("  Actualizando Excel con datos de Facebook")
    print("=" * 65)

    try:
        wb = openpyxl.load_workbook(ARCHIVO)
    except FileNotFoundError:
        print(f"[ERROR] No se encontró {ARCHIVO}")
        return
    except PermissionError:
        print(f"[ERROR] {ARCHIVO} está abierto en otro programa. Ciérralo e intenta de nuevo.")
        return

    ws = wb.active

    # Detectar columnas existentes
    headers = {ws.cell(1, c).value: c for c in range(1, ws.max_column + 1)}
    print(f"Columnas actuales: {list(headers.keys())}")

    col_nombre    = headers.get("Nombre", 1)
    col_ciudad    = headers.get("Ciudad", 4)
    col_estado_web = headers.get("Estado Web", 8)

    # Determinar dónde van las columnas nuevas
    # Si ya existen las usamos; si no, las agregamos después de la última columna
    def get_or_create_col(nombre_col: str) -> int:
        if nombre_col in headers:
            return headers[nombre_col]
        nuevo_idx = ws.max_column + 1
        headers[nombre_col] = nuevo_idx
        celda = ws.cell(row=1, column=nuevo_idx, value=nombre_col)
        celda.fill = color_fill("2D2D2D")
        celda.font = Font(bold=True, color="FFFFFF", size=11)
        celda.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(nuevo_idx)].width = (
            38 if nombre_col == "Facebook_URL" else 18
        )
        return nuevo_idx

    col_fb_url    = get_or_create_col("Facebook_URL")
    col_fb_estado = get_or_create_col("Facebook_Estado")
    col_oportunidad = get_or_create_col("Oportunidad_Venta")

    total_filas = ws.max_row - 1  # sin encabezado
    print(f"Negocios a procesar: {total_filas}\n")

    for row in range(2, ws.max_row + 1):
        nombre    = ws.cell(row, col_nombre).value or ""
        ciudad    = ws.cell(row, col_ciudad).value or ""
        estado_web = ws.cell(row, col_estado_web).value or "SIN WEB"

        # Si ya tiene datos de Facebook, saltar para no re-procesar
        fb_url_existente = ws.cell(row, col_fb_url).value
        if fb_url_existente is not None:
            print(f"  [{row-1}/{total_filas}] {nombre[:40]} — ya procesado, omitiendo")
            continue

        print(f"  [{row-1}/{total_filas}] {nombre[:45]}")

        # Búsqueda Facebook
        fb_url = buscar_facebook(nombre, ciudad)
        time.sleep(PAUSA_FB_BUSQUEDA)

        if fb_url:
            print(f"    Facebook: {fb_url[:55]}")
            fb_estado = analizar_facebook(fb_url)
            time.sleep(PAUSA_FB_ANALISIS)
        else:
            fb_estado = "SIN FACEBOOK"
            print(f"    Facebook: no encontrado")

        oportunidad = calcular_oportunidad(estado_web, fb_estado)
        print(f"    Estado={fb_estado} | Oportunidad={oportunidad}")

        # Escribir celdas
        celda_url = ws.cell(row, col_fb_url, value=fb_url)
        if fb_url:
            celda_url.hyperlink = fb_url
            celda_url.font = Font(color="0563C1", underline="single")

        celda_fb = ws.cell(row, col_fb_estado, value=fb_estado)
        celda_fb.fill = color_fill(FB_COLORES.get(fb_estado, "FFFFFF"))
        celda_fb.alignment = Alignment(vertical="center")

        celda_op = ws.cell(row, col_oportunidad, value=oportunidad)
        celda_op.fill = color_fill(OP_COLORES.get(oportunidad, "FFFFFF"))
        celda_op.font = Font(bold=True)
        celda_op.alignment = Alignment(vertical="center")

        # Guardar cada 10 filas por seguridad
        if (row - 1) % 10 == 0:
            wb.save(ARCHIVO)
            print(f"    [guardado parcial en fila {row}]")

    # Actualizar hoja Resumen si existe
    if "Resumen" in wb.sheetnames:
        ws_res = wb["Resumen"]
        # Encontrar última fila con datos
        ultima = ws_res.max_row + 2

        datos_fb = {}
        datos_op = {}
        for row in range(2, ws.max_row + 1):
            fb_e = ws.cell(row, col_fb_estado).value or ""
            op_e = ws.cell(row, col_oportunidad).value or ""
            datos_fb[fb_e] = datos_fb.get(fb_e, 0) + 1
            datos_op[op_e] = datos_op.get(op_e, 0) + 1

        ws_res.cell(ultima, 1, "── FACEBOOK ──").font = Font(bold=True)
        for i, (k, v) in enumerate(datos_fb.items(), start=ultima + 1):
            ws_res.cell(i, 1, f"  {k}")
            ws_res.cell(i, 2, v)

        siguiente = ultima + len(datos_fb) + 2
        ws_res.cell(siguiente, 1, "── OPORTUNIDAD DE VENTA ──").font = Font(bold=True)
        for i, (k, v) in enumerate(datos_op.items(), start=siguiente + 1):
            ws_res.cell(i, 1, f"  {k}")
            ws_res.cell(i, 2, v)

    wb.save(ARCHIVO)
    print(f"\n[OK] {ARCHIVO} actualizado con columnas de Facebook.")

    # Resumen final en consola
    conteos = {}
    for row in range(2, ws.max_row + 1):
        op = ws.cell(row, col_oportunidad).value or "?"
        conteos[op] = conteos.get(op, 0) + 1

    print("\n── Oportunidades de venta ────────────────────────────────────")
    for op, c in sorted(conteos.items(), key=lambda x: -x[1]):
        print(f"  {op:<22}: {c}")
    print("-" * 60)


if __name__ == "__main__":
    main()
