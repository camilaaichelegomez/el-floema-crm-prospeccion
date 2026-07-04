#!/usr/bin/env python3
"""
buscar_productos.py — AliExpress Affiliate API (Open Platform)
Endpoint: aliexpress.affiliate.product.query
Exporta productos_ganadores.csv ordenados por ordenes desc.

Credenciales necesarias:
  APP_KEY    -> tu App Key del portal developers.aliexpress.com
  APP_SECRET -> tu App Secret

Uso:
  python buscar_productos.py
  o con credenciales directas:
  python buscar_productos.py --key TU_KEY --secret TU_SECRET
"""

import argparse
import csv
import hashlib
import hmac
import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlencode

import requests

# ---------------------------------------------------------------------------
# Configuracion
# ---------------------------------------------------------------------------

SEARCH_TERMS = [
    "kitchen gadget",
    "vegetable cutter",
    "baby carrier",
    "maternity pillow",
    "home organizer",
]

API_URL = "https://api-sg.aliexpress.com/sync"   # gateway global (Singapore)
# Alternativa para America Latina: "https://api-us.aliexpress.com/sync"

MAX_ITEMS_PER_TERM = 50      # max que devuelve el endpoint por llamada: 50
SORT_BY = "SALE_PRICE_ASC"   # opciones: SALE_PRICE_ASC, SALE_PRICE_DESC, LAST_VOLUME_DESC
FIELDS = (
    "product_id,product_title,sale_price,original_price,"
    "lastest_volume,evaluate_rate,product_detail_url,shop_url"
)


# ---------------------------------------------------------------------------
# Dataclass
# ---------------------------------------------------------------------------

@dataclass
class Producto:
    categoria: str
    nombre: str
    precio: float
    precio_original: float
    moneda: str
    ordenes: int
    rating: float
    url: str
    shop_url: str


# ---------------------------------------------------------------------------
# Firma HMAC-SHA256 (requisito del gateway AliExpress)
# ---------------------------------------------------------------------------

def _sign(secret: str, params: dict) -> str:
    """
    AliExpress Open Platform usa HMAC-SHA256.
    La cadena a firmar es: secret + concat(clave+valor ordenados) + secret
    """
    sorted_params = "".join(f"{k}{v}" for k, v in sorted(params.items()))
    msg = f"{secret}{sorted_params}{secret}"
    digest = hmac.new(
        secret.encode("utf-8"),
        msg.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest().upper()
    return digest


def build_request(app_key: str, app_secret: str, method: str, biz_params: dict) -> dict:
    """Arma el payload completo con firma incluida."""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    common = {
        "app_key": app_key,
        "timestamp": timestamp,
        "sign_method": "hmac-sha256",
        "method": method,
        "format": "json",
        "v": "2.0",
    }

    all_params = {**common, **biz_params}
    all_params["sign"] = _sign(app_secret, all_params)
    return all_params


# ---------------------------------------------------------------------------
# Llamada a la API
# ---------------------------------------------------------------------------

def query_products(
    app_key: str,
    app_secret: str,
    keyword: str,
    page: int = 1,
    page_size: int = MAX_ITEMS_PER_TERM,
) -> dict:
    """Llama a aliexpress.affiliate.product.query y devuelve el JSON crudo."""

    biz_params = {
        "keywords": keyword,
        "page_no": str(page),
        "page_size": str(page_size),
        "fields": FIELDS,
        "sort": SORT_BY,
        "target_currency": "USD",
        "target_language": "EN",
        "tracking_id": "default",           # requerido aunque no uses afiliados
    }

    payload = build_request(app_key, app_secret, "aliexpress.affiliate.product.query", biz_params)

    resp = requests.post(API_URL, data=payload, timeout=20)
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Parseo de respuesta
# ---------------------------------------------------------------------------

def parse_products(raw: dict, categoria: str) -> List[Producto]:
    productos: List[Producto] = []

    try:
        body = raw["aliexpress_affiliate_product_query_response"]["resp_result"]
        if str(body.get("resp_code", "")) != "200":
            msg = body.get("resp_msg", "error desconocido")
            print(f"    API error {body.get('resp_code')}: {msg}")
            return []

        items = body["result"]["products"]["product"]
    except (KeyError, TypeError) as e:
        print(f"    No se pudo parsear la respuesta: {e}")
        print(f"    Respuesta cruda: {json.dumps(raw, indent=2)[:800]}")
        return []

    for item in items:
        try:
            nombre = item.get("product_title", "").strip()
            if not nombre:
                continue

            precio = float(item.get("sale_price", 0) or 0)
            precio_original = float(item.get("original_price", 0) or 0)
            moneda = item.get("sale_price_currency", "USD")
            ordenes = int(item.get("lastest_volume", 0) or 0)
            rating_raw = item.get("evaluate_rate", "0%").replace("%", "")
            # evaluate_rate viene como porcentaje de satisfaccion (ej "97%")
            # Lo convertimos a escala 0-5 para comparacion estandar
            try:
                rating = round(float(rating_raw) / 20, 2)   # 100% -> 5.0
            except ValueError:
                rating = 0.0

            url = item.get("product_detail_url", "")
            shop_url = item.get("shop_url", "")

            productos.append(Producto(
                categoria=categoria,
                nombre=nombre[:300],
                precio=precio,
                precio_original=precio_original,
                moneda=moneda,
                ordenes=ordenes,
                rating=rating,
                url=url,
                shop_url=shop_url,
            ))
        except Exception as e:
            print(f"    Skipping item por error: {e}")
            continue

    return productos


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def get_credentials(args) -> tuple[str, str]:
    """Lee credenciales desde args > variables de entorno > input interactivo."""
    key = args.key or os.environ.get("ALI_APP_KEY", "")
    secret = args.secret or os.environ.get("ALI_APP_SECRET", "")

    if not key:
        print("\nNo se encontro ALI_APP_KEY.")
        print("Obtena tu App Key en: https://developers.aliexpress.com -> My Apps")
        key = input("  Pega tu App Key aqui: ").strip()

    if not secret:
        print("No se encontro ALI_APP_SECRET.")
        secret = input("  Pega tu App Secret aqui: ").strip()

    if not key or not secret:
        print("\nERROR: Se necesitan App Key y App Secret para continuar.")
        sys.exit(1)

    return key, secret


def main():
    parser = argparse.ArgumentParser(description="Scraper AliExpress via Open Platform API")
    parser.add_argument("--key", default="", help="App Key de AliExpress Open Platform")
    parser.add_argument("--secret", default="", help="App Secret de AliExpress Open Platform")
    args = parser.parse_args()

    app_key, app_secret = get_credentials(args)

    print("\n" + "=" * 65)
    print("  AliExpress Open Platform API — busqueda de productos")
    print("=" * 65)

    all_results: dict[str, List[Producto]] = {}

    for term in SEARCH_TERMS:
        print(f"\n{'-'*65}")
        print(f"  Buscando: \"{term}\"")
        print(f"{'-'*65}")

        try:
            raw = query_products(app_key, app_secret, term)
            productos = parse_products(raw, term)
        except requests.HTTPError as e:
            print(f"  HTTP error: {e}")
            productos = []
        except Exception as e:
            print(f"  Error inesperado: {e}")
            productos = []

        productos.sort(key=lambda p: p.ordenes, reverse=True)
        all_results[term] = productos

        print(f"  Productos obtenidos: {len(productos)}")

        if productos:
            print(f"\n  TOP 5 -- \"{term}\":")
            for i, p in enumerate(productos[:5], 1):
                print(f"  {i}. {p.nombre[:70]}")
                print(f"     Precio: ${p.precio:.2f} USD  |  Ordenes: {p.ordenes:,}  |  Rating: {p.rating:.2f}/5.0")
        else:
            print("  Sin resultados.")

        time.sleep(1)   # respetar rate limit

    # Exportar CSV
    csv_path = "productos_ganadores.csv"
    total = sum(len(v) for v in all_results.values())

    print(f"\n{'='*65}")
    print(f"  Exportando {total} productos -> {csv_path}")
    print(f"{'='*65}")

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Categoria", "Nombre", "Precio USD", "Precio Original USD",
            "Ordenes", "Rating (0-5)", "URL Producto", "URL Tienda"
        ])
        for term, productos in all_results.items():
            for p in sorted(productos, key=lambda x: x.ordenes, reverse=True):
                writer.writerow([
                    p.categoria,
                    p.nombre,
                    f"{p.precio:.2f}",
                    f"{p.precio_original:.2f}",
                    p.ordenes,
                    f"{p.rating:.2f}",
                    p.url,
                    p.shop_url,
                ])

    print(f"  Listo. Archivo: {csv_path}  |  Total filas: {total}")


if __name__ == "__main__":
    main()
