"""
Busca la URL de cada negocio via DuckDuckGo y clasifica el sitio encontrado.
- Guarda progreso en el Excel cada 5 filas (reanudable si se interrumpe).
- Solo busca los que no tengan Sitio_Web ya guardado.
- Verifica HTTPS y meta viewport para clasificar Web ok / Web mala.
"""

import warnings, urllib3, sys
warnings.filterwarnings("ignore")
urllib3.disable_warnings()

# Forzar UTF-8 en stdout para evitar errores con caracteres especiales en Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import pandas as pd
import requests
import time
import unicodedata
import re
from urllib.parse import urlparse
from ddgs import DDGS

EXCEL_PATH = "prospectos_los_rios.xlsx"

SKIP_DOMAINS = {
    "facebook.com", "fb.com", "instagram.com", "twitter.com", "x.com",
    "tiktok.com", "youtube.com", "linkedin.com", "pinterest.com",
    "google.com", "google.cl", "maps.google.com", "maps.app.goo.gl",
    "goo.gl", "waze.com", "apple.com", "snapchat.com",
    "tripadvisor.com", "tripadvisor.cl",
    "yelp.com", "yelp.cl", "zomato.com",
    "foursquare.com",
    "paginas.cl", "amarillas.cl", "guialocal.cl", "guia.cl",
    "infobel.com", "cylex.cl", "cylex.com", "hotfrog.cl",
    "empresite.cl", "dondeesta.cl", "kompass.com",
    "enlineadirecta.cl", "directorioempresaschile.cl", "feriachile.cl",
    "wikipedia.org", "wikimedia.org",
    "booking.com", "airbnb.com", "despegar.com", "trivago.cl",
    "ifood.cl", "rappi.com", "pedidosya.com", "ubereats.com",
    "mercadolibre.cl", "yapo.cl",
    "junaeb.cl", "sii.cl", "registrocivil.cl",
}

# Palabras que si aparecen en el dominio lo descartan (captura tripadvisor.es, ubereats.com.ar, etc.)
SKIP_KEYWORDS = {
    "tripadvisor", "ubereats", "rappi", "pedidosya", "ifood",
    "doordash", "grubhub", "foursquare", "yellowpages", "yelp",
    "knowyourmobile", "allmenus", "menupix", "zomato",
    "tomocerveza", "cervezas.cl", "dondeir.cl",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    )
}


def norm_texto(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower().strip()


def dominio_valido(url: str) -> bool:
    try:
        parsed = urlparse(url)
        netloc = parsed.netloc.lower()
        domain = netloc.lstrip("www.")
        if parsed.scheme not in ("http", "https") or not netloc:
            return False
        for skip in SKIP_DOMAINS:
            if domain == skip or domain.endswith("." + skip):
                return False
        for kw in SKIP_KEYWORDS:
            if kw in domain:
                return False
        return True
    except Exception:
        return False


def url_relevante(url: str, nombre: str, ciudad: str) -> bool:
    """Descarta URLs donde el dominio no tiene nada que ver con el negocio."""
    try:
        domain = urlparse(url).netloc.lower().lstrip("www.")
        domain_limpio = re.sub(r"\.(cl|com|net|org|co)$", "", domain)
        palabras_negocio = set(norm_texto(nombre).split()) | set(norm_texto(ciudad).split())
        palabras_cortas = {"de", "la", "el", "los", "las", "del", "en", "y", "a", "con"}
        palabras_negocio -= palabras_cortas
        # Aceptar si alguna palabra del nombre aparece en el dominio
        for p in palabras_negocio:
            if len(p) >= 4 and p in norm_texto(domain_limpio):
                return True
        # Aceptar igual si el dominio es muy específico (no genérico)
        # Rechazar dominios genéricos no relacionados
        dominios_genericos = {"knowyourmobile", "yellowpages", "bing", "yahoo",
                              "allmenus", "menupix", "grubhub", "doordash"}
        for g in dominios_genericos:
            if g in domain:
                return False
        # Si no encontramos palabras pero el resultado no es genérico conocido, aceptar
        return True
    except Exception:
        return True


def buscar_url(nombre: str, ciudad: str) -> str | None:
    queries = [
        f'"{nombre}" {ciudad} sitio web Chile',
        f"{nombre} {ciudad} Chile web",
    ]
    for q in queries:
        try:
            with DDGS() as ddgs:
                resultados = list(ddgs.text(q, max_results=8))
            for r in resultados:
                url = r.get("href", "")
                if dominio_valido(url) and url_relevante(url, nombre, ciudad):
                    return url
            time.sleep(0.4)
        except Exception as e:
            print(f"  [ddgs error] {e}")
            time.sleep(3)
    return None


def verificar_url(url: str) -> tuple[str, str]:
    """Retorna (estado_web, url_final)."""
    try:
        resp = requests.get(url, timeout=10, headers=HEADERS,
                            allow_redirects=True, verify=False)
        url_final = resp.url

        if resp.status_code >= 400:
            return "Web mala", url_final

        tiene_https = url_final.lower().startswith("https://")
        html = resp.text.lower()
        tiene_viewport = (
            'name="viewport"' in html or
            "name='viewport'" in html or
            "width=device-width" in html
        )

        if tiene_https and tiene_viewport:
            return "Web ok", url_final
        else:
            return "Web mala", url_final

    except requests.exceptions.SSLError:
        return "Web mala", url
    except requests.exceptions.ConnectionError:
        return "Web mala", url
    except Exception:
        return "Web mala", url


def main():
    df = pd.read_excel(EXCEL_PATH, engine="openpyxl")

    if "Sitio_Web" not in df.columns:
        df["Sitio_Web"] = pd.array([None] * len(df), dtype=object)
    else:
        df["Sitio_Web"] = df["Sitio_Web"].astype(object)

    total = len(df)
    procesados = 0
    encontrados = 0
    saltados = 0

    print(f"\n{'='*65}")
    print(f"  Buscando URLs — {total} negocios en total")
    print(f"  Guardado automatico cada 5 filas | Ctrl+C para pausar")
    print(f"{'='*65}\n")

    for i, row in df.iterrows():
        nombre = str(row["Nombre"]).strip()
        ciudad = str(row["Ciudad"]).strip() if pd.notna(row.get("Ciudad", "")) else ""

        # Reanudar: saltar filas ya procesadas
        sitio_actual = df.at[i, "Sitio_Web"]
        if pd.notna(sitio_actual) and str(sitio_actual).strip():
            saltados += 1
            continue

        # También saltar los que ya están clasificados como Sin web
        # a menos que queramos re-verificarlos (opcional)
        estado_actual = str(row.get("Estado Web", "")).strip().upper()
        if estado_actual in ("SIN WEB", "NO TIENE") and saltados < total:
            df.at[i, "Estado Web"] = "Sin web"
            procesados += 1
            pct = (procesados + saltados) * 100 // total
            print(f"[{procesados+saltados:3}/{total}] ({pct:2}%) {nombre[:42]:<42} -> Sin web (ya clasificado)")
            if procesados % 5 == 0:
                df.to_excel(EXCEL_PATH, index=False, engine="openpyxl")
            continue

        procesados += 1
        pct = (procesados + saltados) * 100 // total
        print(f"[{procesados+saltados:3}/{total}] ({pct:2}%) {nombre[:42]:<42}", end=" ", flush=True)

        url = buscar_url(nombre, ciudad)

        if url:
            estado, url_final = verificar_url(url)
            df.at[i, "Sitio_Web"] = url_final
            df.at[i, "Estado Web"] = estado
            encontrados += 1
            dominio = urlparse(url_final).netloc.lstrip("www.")[:35]
            print(f"-> {estado:<8} {dominio}")
        else:
            df.at[i, "Estado Web"] = "Sin web"
            print("-> Sin web")

        if procesados % 5 == 0:
            df.to_excel(EXCEL_PATH, index=False, engine="openpyxl")

        time.sleep(1.5)

    df.to_excel(EXCEL_PATH, index=False, engine="openpyxl")

    print(f"\n{'='*65}")
    print(f"  Procesados nuevos : {procesados}")
    print(f"  URLs encontradas  : {encontrados} ({encontrados*100//max(procesados,1)}%)")
    print(f"  Sin URL           : {procesados - encontrados}")
    print(f"  Ya tenian URL     : {saltados}")
    print(f"\n  Distribucion final Estado Web:")
    for estado, n in df["Estado Web"].value_counts().items():
        print(f"    {estado:<12}: {n:>4}")
    print(f"{'='*65}")
    print(f"\n  Archivo guardado: {EXCEL_PATH}\n")


if __name__ == "__main__":
    main()
