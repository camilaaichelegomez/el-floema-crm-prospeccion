#!/usr/bin/env python3
"""
prospectos_chile.py
Prospección de negocios en la región de Los Lagos, Chile.
Ciudades: Puerto Montt, Osorno, Puerto Varas, Castro, Ancud, Calbuco, Frutillar.
Usa Google Places API (New) para encontrar negocios,
verifica su sitio web y busca + analiza su página de Facebook.
"""

import os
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

# ── Configuración ──────────────────────────────────────────────────────────────
API_KEY = os.environ.get("GOOGLE_PLACES_API_KEY")

PLACES_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"

FIELD_MASK = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.nationalPhoneNumber",
    "places.rating",
    "places.websiteUri",
    "places.addressComponents",
    "nextPageToken",
])

CATEGORIAS = {
    "Restaurante":     "restaurantes en región de Los Lagos Chile",
    "Clínica":         "clínicas médicas en región de Los Lagos Chile",
    "Dentista":        "dentistas en región de Los Lagos Chile",
    "Peluquería":      "peluquerías y salones de belleza en región de Los Lagos Chile",
    "Tienda":          "tiendas y comercios en región de Los Lagos Chile",
    "Taller Mecánico": "talleres mecánicos en región de Los Lagos Chile",
    "Hotel":           "hoteles en región de Los Lagos Chile",
    "Farmacia":        "farmacias en región de Los Lagos Chile",
    "Gimnasio":        "gimnasios en región de Los Lagos Chile",
    "Colegio Privado": "colegios privados en región de Los Lagos Chile",
}

LOCATION_RESTRICTION = {
    "rectangle": {
        "low":  {"latitude": -43.0, "longitude": -74.5},
        "high": {"latitude": -40.0, "longitude": -71.5},
    }
}

COLUMNAS = [
    "Nombre", "Teléfono", "Dirección", "Ciudad",
    "Categoría", "Calificación", "Tiene Web",
    "Estado Web", "Facebook_URL", "Facebook_Estado",
    "Oportunidad_Venta", "Prioridad",
]

PAUSA_ENTRE_LLAMADAS    = 1.2
PAUSA_ENTRE_CATEGORIAS  = 2.5
PAUSA_WEB_CHECK         = 0.8
PAUSA_FB_BUSQUEDA       = 2.5   # evitar bloqueo en DuckDuckGo
PAUSA_FB_ANALISIS       = 1.5

OUTPUT_FILE = "prospectos_los_lagos.xlsx"

# ── Colores Excel ──────────────────────────────────────────────────────────────
COLOR_ALTA      = "FF4C4C"
COLOR_MEDIA     = "FFD700"
COLOR_DESCARTAR = "A8D5A2"
COLOR_HEADER    = "2D2D2D"

# ── Headers para requests de páginas web ──────────────────────────────────────
HEADERS_BROWSER = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# Rutas de Facebook que NO corresponden a páginas de negocio
_FB_EXCLUIR = re.compile(
    r"facebook\.com/(?:login|sharer|share\.php|watch|hashtag|dialog|"
    r"groups/|events/|marketplace|gaming|stories|reel|help|privacy|"
    r"terms|ads|business/help|photo|video|permalink)",
    re.IGNORECASE,
)


# ── Helpers Google Places ──────────────────────────────────────────────────────

def extraer_ciudad(address_components: list) -> str:
    prioridad = ["locality", "sublocality", "administrative_area_level_3",
                 "administrative_area_level_2"]
    mapa = {}
    for comp in address_components:
        for tipo in comp.get("types", []):
            if tipo in prioridad:
                mapa[tipo] = comp.get("longText", "")
    for tipo in prioridad:
        if tipo in mapa:
            return mapa[tipo]
    return ""


def buscar_lugares(query: str, api_key: str, max_paginas: int = 3) -> list:
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": FIELD_MASK,
    }
    body = {
        "textQuery": query,
        "locationRestriction": LOCATION_RESTRICTION,
        "languageCode": "es",
        "regionCode": "CL",
        "pageSize": 20,
    }

    resultados = []
    pagina = 0

    while pagina < max_paginas:
        try:
            resp = requests.post(PLACES_SEARCH_URL, json=body, headers=headers, timeout=15)
            resp.raise_for_status()
        except requests.RequestException as e:
            print(f"  [ERROR API] {e}")
            break

        data = resp.json()
        if "error" in data:
            print(f"  [ERROR API] {data['error'].get('message', data['error'])}")
            break

        lugares = data.get("places", [])
        resultados.extend(lugares)
        print(f"  Página {pagina + 1}: {len(lugares)} resultados")

        token = data.get("nextPageToken")
        if not token or len(lugares) == 0:
            break

        body = {**body, "pageToken": token}
        pagina += 1
        time.sleep(PAUSA_ENTRE_LLAMADAS)

    return resultados


# ── Verificación web ───────────────────────────────────────────────────────────

def verificar_sitio_web(url: str) -> tuple:
    if not url:
        return "SIN WEB", ""

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 11; Pixel 5) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/90.0.4430.91 Mobile Safari/537.36"
        )
    }

    try:
        resp = requests.get(url, headers=headers, timeout=10, allow_redirects=True)
        if resp.status_code >= 400:
            return "WEB MALA", f"HTTP {resp.status_code}"

        html = resp.text[:50000]
        tiene_viewport = bool(
            re.search(r'<meta[^>]+name=["\']viewport["\']', html, re.IGNORECASE) or
            re.search(r'<meta[^>]+content=["\'][^"\']*width=device-width', html, re.IGNORECASE)
        )

        return ("WEB OK", "Responsive") if tiene_viewport else ("WEB MALA", "Sin viewport")

    except requests.exceptions.SSLError:
        return "WEB MALA", "Error SSL"
    except requests.exceptions.ConnectionError:
        return "WEB MALA", "Sin conexión"
    except requests.exceptions.Timeout:
        return "WEB MALA", "Timeout"
    except requests.RequestException as e:
        return "WEB MALA", str(e)[:60]


def determinar_prioridad(estado_web: str) -> str:
    return {"SIN WEB": "ALTA", "WEB MALA": "MEDIA", "WEB OK": "DESCARTAR"}.get(estado_web, "MEDIA")


# ── Búsqueda y análisis de Facebook ───────────────────────────────────────────

def _es_url_fb_valida(url: str) -> bool:
    """Descarta URLs de Facebook que no son páginas de negocio."""
    if not url or "facebook.com" not in url.lower():
        return False
    if _FB_EXCLUIR.search(url):
        return False
    path = urlparse(url).path.strip("/")
    return len(path) >= 2


def buscar_facebook(nombre: str, ciudad: str) -> str:
    """
    Busca la página de Facebook del negocio usando DuckDuckGo HTML.
    Devuelve la URL si la encuentra, cadena vacía si no.
    """
    query = quote_plus(f"{nombre} {ciudad} facebook")
    ddg_url = f"https://html.duckduckgo.com/html/?q={query}"

    try:
        resp = requests.get(ddg_url, headers=HEADERS_BROWSER, timeout=15)
        if resp.status_code != 200:
            return ""

        soup = BeautifulSoup(resp.text, "html.parser")

        for a in soup.find_all("a", href=True):
            href = a["href"]

            # DuckDuckGo a veces envuelve la URL real en el parámetro uddg=
            if "uddg=" in href:
                qs = parse_qs(urlparse(href).query)
                candidatos = qs.get("uddg", [])
                if candidatos and _es_url_fb_valida(candidatos[0]):
                    return candidatos[0].split("?")[0].rstrip("/")

            # O entrega directo el link de Facebook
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
    """
    Analiza el estado de la página de Facebook usando requests + BeautifulSoup.
    Devuelve: 'SIN FACEBOOK' | 'BÁSICO' | 'ACTIVO' | 'PROFESIONAL'
    """
    if not url:
        return "SIN FACEBOOK"

    try:
        resp = requests.get(url, headers=HEADERS_BROWSER, timeout=15, allow_redirects=True)

        # Redirigido a login → página no accesible o inexistente
        if "login" in resp.url or "checkpoint" in resp.url or resp.status_code >= 400:
            return "SIN FACEBOOK"

        soup = BeautifulSoup(resp.text, "html.parser")
        html_lower = resp.text.lower()

        og_title   = _get_meta(soup, "og:title")
        og_desc    = _get_meta(soup, "og:description")
        og_image   = _get_meta(soup, "og:image")

        # Si no hay og:title la página no tiene contenido indexable
        if not og_title:
            return "SIN FACEBOOK"

        # Imagen personalizada: descarta assets genéricos de Facebook
        tiene_imagen_custom = bool(
            og_image and
            "static.xx.fbcdn.net/rsrc.php" not in og_image and
            "facebook.com/rsrc.php" not in og_image
        )

        tiene_descripcion = len(og_desc) > 30

        # Indicadores de actividad reciente en el HTML
        tiene_publicaciones = any(w in html_lower for w in [
            "publicaciones", "posts", "fotos", "photos", "reels", "hace ", "horas", "días"
        ])

        # Seguidores o likes visibles (ej: "1.200 seguidores")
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
    """
    Cruza el estado web con el estado de Facebook para determinar
    qué servicio ofrecer al negocio.
    """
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


# ── Exportar Excel ─────────────────────────────────────────────────────────────

def color_fill(hex_color: str) -> PatternFill:
    return PatternFill(start_color=hex_color, end_color=hex_color, fill_type="solid")


def exportar_excel(filas: list, ruta: str) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Prospectos Los Lagos"

    header_fill = color_fill(COLOR_HEADER)
    header_font = Font(bold=True, color="FFFFFF", size=11)

    for col_idx, col_nombre in enumerate(COLUMNAS, start=1):
        celda = ws.cell(row=1, column=col_idx, value=col_nombre)
        celda.fill = header_fill
        celda.font = header_font
        celda.alignment = Alignment(horizontal="center", vertical="center")

    ws.row_dimensions[1].height = 20

    for row_idx, fila in enumerate(filas, start=2):
        prioridad = fila.get("Prioridad", "DESCARTAR")
        if prioridad == "ALTA":
            fila_fill = color_fill(COLOR_ALTA)
        elif prioridad == "MEDIA":
            fila_fill = color_fill(COLOR_MEDIA)
        else:
            fila_fill = color_fill(COLOR_DESCARTAR)

        for col_idx, col_nombre in enumerate(COLUMNAS, start=1):
            valor = fila.get(col_nombre, "")
            celda = ws.cell(row=row_idx, column=col_idx, value=valor)
            celda.fill = fila_fill
            celda.alignment = Alignment(vertical="center")

            # Facebook_URL como hiperlink si existe
            if col_nombre == "Facebook_URL" and valor:
                celda.hyperlink = valor
                celda.font = Font(color="0563C1", underline="single")

    anchos = {
        "Nombre": 32, "Teléfono": 15, "Dirección": 42, "Ciudad": 18,
        "Categoría": 18, "Calificación": 13, "Tiene Web": 10,
        "Estado Web": 13, "Facebook_URL": 38, "Facebook_Estado": 16,
        "Oportunidad_Venta": 18, "Prioridad": 12,
    }
    for col_idx, col_nombre in enumerate(COLUMNAS, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = anchos.get(col_nombre, 15)

    ws.freeze_panes = "A2"

    # ── Hoja Resumen ───────────────────────────────────────────────────────────
    ws_res = wb.create_sheet("Resumen")

    conteos_web = {
        "SIN WEB":  sum(1 for f in filas if f.get("Estado Web") == "SIN WEB"),
        "WEB MALA": sum(1 for f in filas if f.get("Estado Web") == "WEB MALA"),
        "WEB OK":   sum(1 for f in filas if f.get("Estado Web") == "WEB OK"),
    }
    conteos_fb = {
        "SIN FACEBOOK": sum(1 for f in filas if f.get("Facebook_Estado") == "SIN FACEBOOK"),
        "BÁSICO":        sum(1 for f in filas if f.get("Facebook_Estado") == "BÁSICO"),
        "ACTIVO":        sum(1 for f in filas if f.get("Facebook_Estado") == "ACTIVO"),
        "PROFESIONAL":   sum(1 for f in filas if f.get("Facebook_Estado") == "PROFESIONAL"),
    }
    conteos_op = {
        "WEB + REDES":   sum(1 for f in filas if f.get("Oportunidad_Venta") == "WEB + REDES"),
        "SOLO WEB":      sum(1 for f in filas if f.get("Oportunidad_Venta") == "SOLO WEB"),
        "GESTIÓN REDES": sum(1 for f in filas if f.get("Oportunidad_Venta") == "GESTIÓN REDES"),
        "SOFTWARE/OTRO": sum(1 for f in filas if f.get("Oportunidad_Venta") == "SOFTWARE/OTRO"),
    }

    resumen_datos = [
        ("── TOTAL ──", ""),
        ("Total negocios", len(filas)),
        ("", ""),
        ("── ESTADO WEB ──", ""),
        *[(f"  {k}", v) for k, v in conteos_web.items()],
        ("", ""),
        ("── FACEBOOK ──", ""),
        *[(f"  {k}", v) for k, v in conteos_fb.items()],
        ("", ""),
        ("── OPORTUNIDAD DE VENTA ──", ""),
        *[(f"  {k}", v) for k, v in conteos_op.items()],
    ]

    for r, (etiqueta, valor) in enumerate(resumen_datos, start=1):
        celda_e = ws_res.cell(row=r, column=1, value=etiqueta)
        if etiqueta.startswith("──"):
            celda_e.font = Font(bold=True)
        if valor != "":
            ws_res.cell(row=r, column=2, value=valor)

    ws_res.column_dimensions["A"].width = 30
    ws_res.column_dimensions["B"].width = 10

    wb.save(ruta)
    print(f"\n[OK] Archivo guardado: {ruta}")


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    if not API_KEY:
        raise EnvironmentError(
            "Variable de entorno GOOGLE_PLACES_API_KEY no encontrada.\n"
            "  set GOOGLE_PLACES_API_KEY=tu_clave   (Windows)\n"
            "  export GOOGLE_PLACES_API_KEY=tu_clave  (Linux/Mac)"
        )

    print("=" * 65)
    print("  Prospección Los Lagos — Google Places + Análisis Facebook")
    print("=" * 65)

    todos = []
    ids_vistos = set()

    for categoria, query in CATEGORIAS.items():
        print(f"\n[{categoria.upper()}] {query}")
        lugares = buscar_lugares(query, API_KEY)

        nuevos = 0
        for lugar in lugares:
            lugar_id = lugar.get("id", "")
            if lugar_id in ids_vistos:
                continue
            ids_vistos.add(lugar_id)

            nombre      = lugar.get("displayName", {}).get("text", "Sin nombre")
            telefono    = lugar.get("nationalPhoneNumber", "")
            direccion   = lugar.get("formattedAddress", "")
            ciudad      = extraer_ciudad(lugar.get("addressComponents", []))
            calificacion = lugar.get("rating", "")
            website     = lugar.get("websiteUri", "")

            tiene_web = "Sí" if website else "No"

            if website:
                print(f"  [WEB] {nombre[:40]} -> {website[:50]}...")
                estado_web, _ = verificar_sitio_web(website)
                time.sleep(PAUSA_WEB_CHECK)
            else:
                estado_web = "SIN WEB"

            # Búsqueda Facebook
            print(f"  [FB ] Buscando Facebook de: {nombre[:45]}...")
            fb_url = buscar_facebook(nombre, ciudad)
            time.sleep(PAUSA_FB_BUSQUEDA)

            if fb_url:
                print(f"        Encontrado: {fb_url[:55]}")
                fb_estado = analizar_facebook(fb_url)
                time.sleep(PAUSA_FB_ANALISIS)
            else:
                fb_estado = "SIN FACEBOOK"

            oportunidad = calcular_oportunidad(estado_web, fb_estado)
            prioridad   = determinar_prioridad(estado_web)

            print(f"        Web={estado_web} | FB={fb_estado} | Oportunidad={oportunidad}")

            todos.append({
                "Nombre":           nombre,
                "Teléfono":         telefono,
                "Dirección":        direccion,
                "Ciudad":           ciudad,
                "Categoría":        categoria,
                "Calificación":     calificacion,
                "Tiene Web":        tiene_web,
                "Estado Web":       estado_web,
                "Facebook_URL":     fb_url,
                "Facebook_Estado":  fb_estado,
                "Oportunidad_Venta": oportunidad,
                "Prioridad":        prioridad,
            })
            nuevos += 1

        print(f"  -> {nuevos} nuevos (total: {len(todos)})")
        time.sleep(PAUSA_ENTRE_CATEGORIAS)

    if not todos:
        print("\n[AVISO] Sin resultados. Verifica la API key y permisos.")
        return

    orden = {"ALTA": 0, "MEDIA": 1, "DESCARTAR": 2}
    todos.sort(key=lambda x: orden.get(x["Prioridad"], 3))

    exportar_excel(todos, OUTPUT_FILE)

    # Resumen consola
    print("\n── Resumen ────────────────────────────────────────────────────")
    print(f"  Total negocios          : {len(todos)}")
    for op in ("WEB + REDES", "SOLO WEB", "GESTIÓN REDES", "SOFTWARE/OTRO"):
        c = sum(1 for n in todos if n["Oportunidad_Venta"] == op)
        print(f"  {op:<22}: {c}")
    print("-" * 60)


if __name__ == "__main__":
    main()
