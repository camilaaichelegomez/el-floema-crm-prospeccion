"""
buscar_emails_agtech.py
Busca emails para las empresas de la hoja AgTech LATAM en Base_Camila.xlsx.
Estrategia: Google Search → sitio web empresa → extrae email.
Sistema de checkpoint: guarda progreso cada 10 empresas.
"""

import os
import re
import json
import time
import random
import requests
from bs4 import BeautifulSoup
import openpyxl
from dotenv import load_dotenv

# ─── CONFIGURACIÓN ────────────────────────────────────────────────────────────
load_dotenv()
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")

EXCEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Base_Camila.xlsx")
CHECKPOINT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "progreso_emails.json")
SHEET_NAME = "AgTech LATAM"
GUARDAR_CADA = 10  # guarda el Excel cada N empresas procesadas

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
EXCLUIR_DOMINIOS = {"sentry.io", "wix.com", "example.com", "wordpress.com",
                    "google.com", "facebook.com", "instagram.com", "yourdomain.com",
                    "email.com", "correo.com", "mail.com", "dominio.com"}

# ─── FUNCIONES ────────────────────────────────────────────────────────────────

def cargar_checkpoint():
    if os.path.exists(CHECKPOINT_PATH):
        with open(CHECKPOINT_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"procesados": {}}  # {empresa: email_encontrado_o_null}

def guardar_checkpoint(cp):
    with open(CHECKPOINT_PATH, "w", encoding="utf-8") as f:
        json.dump(cp, f, ensure_ascii=False, indent=2)

def limpiar_email(email):
    email = email.lower().strip()
    dominio = email.split("@")[-1]
    if dominio in EXCLUIR_DOMINIOS:
        return None
    if any(x in email for x in ["ejemplo", "example", "domain", "correo@"]):
        return None
    return email

def extraer_emails_de_texto(texto):
    encontrados = EMAIL_REGEX.findall(texto)
    limpios = []
    for e in encontrados:
        e_limpio = limpiar_email(e)
        if e_limpio:
            limpios.append(e_limpio)
    return list(dict.fromkeys(limpios))  # deduplica manteniendo orden

def buscar_web_google(empresa, pais):
    """Busca el sitio web de la empresa via Google Custom Search o Places."""
    if not GOOGLE_API_KEY:
        return None
    try:
        url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
        params = {
            "query": f"{empresa} {pais}",
            "key": GOOGLE_API_KEY,
            "language": "es",
        }
        r = requests.get(url, params=params, timeout=8)
        data = r.json()
        if data.get("results"):
            place = data["results"][0]
            place_id = place.get("place_id")
            if place_id:
                det_url = "https://maps.googleapis.com/maps/api/place/details/json"
                det_params = {
                    "place_id": place_id,
                    "fields": "website",
                    "key": GOOGLE_API_KEY,
                }
                det_r = requests.get(det_url, params=det_params, timeout=8)
                det_data = det_r.json()
                return det_data.get("result", {}).get("website")
    except Exception:
        pass
    return None

def scrape_email_de_sitio(url):
    """Entra al sitio web y extrae emails de la homepage y página de contacto."""
    if not url:
        return None
    emails_encontrados = []

    def fetch(u):
        try:
            r = requests.get(u, headers=HEADERS, timeout=10, allow_redirects=True)
            if r.status_code == 200:
                return r.text
        except Exception:
            pass
        return None

    # Homepage
    html = fetch(url)
    if html:
        emails_encontrados += extraer_emails_de_texto(html)

    # Página de contacto
    if not emails_encontrados:
        for sufijo in ["/contacto", "/contact", "/contactanos", "/contactus", "/quienes-somos", "/about"]:
            base = url.rstrip("/")
            html2 = fetch(base + sufijo)
            if html2:
                emails_encontrados += extraer_emails_de_texto(html2)
            if emails_encontrados:
                break

    # Priorizar emails corporativos (no gmail/hotmail)
    corporativos = [e for e in emails_encontrados if not any(
        x in e for x in ["gmail", "hotmail", "yahoo", "outlook"]
    )]
    if corporativos:
        return corporativos[0]
    if emails_encontrados:
        return emails_encontrados[0]
    return None

def procesar_empresa(empresa, pais):
    """Pipeline completo: buscar web → scrape email."""
    web = buscar_web_google(empresa, pais)
    time.sleep(random.uniform(0.5, 1.2))
    email = scrape_email_de_sitio(web)
    return email

# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    print(f"📂 Cargando {EXCEL_PATH}...")
    wb = openpyxl.load_workbook(EXCEL_PATH)
    ws = wb[SHEET_NAME]

    # Detectar columnas
    headers = [cell.value for cell in ws[1]]
    col_empresa = headers.index("Empresa") + 1
    col_pais = headers.index("País") + 1
    col_email = headers.index("Email") + 1

    cp = cargar_checkpoint()
    procesados = cp["procesados"]

    total = ws.max_row - 1
    encontrados = 0
    guardados_desde_ultimo = 0

    print(f"📊 Total empresas: {total}")
    print(f"✅ Ya procesadas: {len(procesados)}")
    print(f"🔑 Google API Key: {'OK' if GOOGLE_API_KEY else '❌ NO ENCONTRADA'}\n")

    for row in ws.iter_rows(min_row=2):
        empresa = row[col_empresa - 1].value
        pais = row[col_pais - 1].value
        email_actual = row[col_email - 1].value

        if not empresa:
            continue
        if email_actual:  # ya tiene email, saltar
            continue
        if empresa in procesados:
            # ya intentamos antes, restaurar valor si existe
            if procesados[empresa]:
                row[col_email - 1].value = procesados[empresa]
                encontrados += 1
            continue

        print(f"🔍 {empresa} ({pais})...", end=" ", flush=True)

        email = procesar_empresa(str(empresa), str(pais) if pais else "")

        procesados[empresa] = email
        guardados_desde_ultimo += 1

        if email:
            row[col_email - 1].value = email
            encontrados += 1
            print(f"✉️  {email}")
        else:
            print("—")

        # Guardar checkpoint y Excel periódicamente
        if guardados_desde_ultimo >= GUARDAR_CADA:
            cp["procesados"] = procesados
            guardar_checkpoint(cp)
            wb.save(EXCEL_PATH)
            print(f"  💾 Guardado ({encontrados} emails encontrados hasta ahora)")
            guardados_desde_ultimo = 0

    # Guardar final
    cp["procesados"] = procesados
    guardar_checkpoint(cp)
    wb.save(EXCEL_PATH)

    print(f"\n✅ LISTO")
    print(f"   Empresas procesadas: {len(procesados)}")
    print(f"   Emails encontrados:  {encontrados}")
    print(f"   Sin email:           {len(procesados) - encontrados}")

if __name__ == "__main__":
    main()
