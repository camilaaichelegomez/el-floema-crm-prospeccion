"""
Lee enviados.txt y actualiza el estado de los prospectos a 'Contactado',
usando la fecha mas reciente de envio registrada por numero.

Conexion: si existe DATABASE_URL en el entorno → PostgreSQL (Railway).
          Si no → SQLite local (crm.db).
"""

import os
import re
import sys
import sqlite3
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")

ENVIADOS_PATH = "enviados.txt"
SQLITE_PATH   = os.environ.get("DB_PATH", "crm.db")

_DATABASE_URL = os.environ.get("DATABASE_URL", "")
if _DATABASE_URL.startswith("postgres://"):
    _DATABASE_URL = _DATABASE_URL.replace("postgres://", "postgresql://", 1)

_USE_PG = False
if _DATABASE_URL:
    try:
        import psycopg2
        import psycopg2.extras
        _USE_PG = True
    except ImportError:
        print("[AVISO] psycopg2 no instalado, usando SQLite local.")


# ── helpers ──────────────────────────────────────────────────────────────────

def normalizar_telefono(raw: str) -> str:
    return re.sub(r"\D", "", raw.strip())


def parsear_fecha(raw: str) -> str:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d-%m-%Y, %H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return raw[:10]


def leer_enviados(path: str) -> dict:
    """Retorna {telefono_normalizado: (nombre, fecha_mas_reciente)}."""
    contactos = {}
    with open(path, encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip()
            if not linea:
                continue
            partes = [p.strip() for p in linea.split("|")]
            if len(partes) < 3:
                continue
            fecha_raw, nombre, telefono_raw = partes[0], partes[1], partes[2]
            fecha = parsear_fecha(fecha_raw)
            tel   = normalizar_telefono(telefono_raw)
            if not tel:
                continue
            if tel not in contactos or fecha > contactos[tel][1]:
                contactos[tel] = (nombre, fecha)
    return contactos


# ── conexión ─────────────────────────────────────────────────────────────────

def get_conn():
    if _USE_PG:
        conn = psycopg2.connect(_DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
        conn.autocommit = False
        return conn
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def buscar_por_tel(cur, tel9: str):
    if _USE_PG:
        cur.execute(
            """SELECT id, nombre, estado FROM prospectos
               WHERE length(regexp_replace(telefono, '[^0-9]', '', 'g')) >= 9
               AND right(regexp_replace(telefono, '[^0-9]', '', 'g'), 9) = %s""",
            (tel9,)
        )
        return cur.fetchone()
    else:
        return cur.execute(
            """SELECT id, nombre, estado FROM prospectos
               WHERE length(replace(replace(replace(telefono,'+',''),' ',''),'-','')) >= 9
               AND substr(replace(replace(replace(telefono,'+',''),' ',''),'-',''), -9) = ?""",
            (tel9,)
        ).fetchone()


def actualizar_estado(cur, pid, fecha: str):
    if _USE_PG:
        cur.execute(
            "UPDATE prospectos SET estado = 'Contactado', ultima_gestion = %s WHERE id = %s",
            (fecha, pid)
        )
    else:
        cur.execute(
            "UPDATE prospectos SET estado = 'Contactado', ultima_gestion = ? WHERE id = ?",
            (fecha, pid)
        )


# ── actualización ─────────────────────────────────────────────────────────────

def actualizar_db(contactos: dict) -> None:
    modo = "PostgreSQL (Railway)" if _USE_PG else f"SQLite ({SQLITE_PATH})"
    print(f"\n  Conectando a: {modo}")

    conn = get_conn()
    cur  = conn.cursor() if _USE_PG else conn

    actualizados   = []
    no_encontrados = []

    for tel, (nombre, fecha) in contactos.items():
        tel9 = tel[-9:] if len(tel) >= 9 else tel
        row  = buscar_por_tel(cur, tel9)

        if row:
            actualizar_estado(cur, row["id"], fecha)
            estado_prev = row["estado"] or "Pendiente"
            actualizados.append((row["id"], row["nombre"], estado_prev, fecha))
        else:
            no_encontrados.append((nombre, tel))

    conn.commit()
    if _USE_PG:
        cur.close()
    conn.close()

    sep = "-" * 58
    print(f"\n{sep}")
    print(f"  ACTUALIZACION COMPLETADA  [{modo}]")
    print(sep)
    print(f"  Prospectos unicos en enviados.txt : {len(contactos)}")
    print(f"  Actualizados a 'Contactado'       : {len(actualizados)}")
    print(f"  No encontrados en la DB           : {len(no_encontrados)}")
    print(sep)

    if actualizados:
        print("\n  Actualizados:")
        for pid, nombre, estado_prev, fecha in actualizados:
            cambio = f"{estado_prev} -> Contactado" if estado_prev != "Contactado" else "ya era Contactado (fecha actualizada)"
            print(f"    [{pid}] {nombre:<45} {cambio}  ({fecha})")

    if no_encontrados:
        print(f"\n  No encontrados en la DB ({len(no_encontrados)}):")
        for nombre, tel in no_encontrados:
            print(f"    {nombre:<45} +{tel}")

    print()


if __name__ == "__main__":
    contactos = leer_enviados(ENVIADOS_PATH)
    actualizar_db(contactos)
