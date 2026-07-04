"""
Migra todos los datos de crm.db (SQLite) a la base PostgreSQL de Railway.

Uso:
    DATABASE_URL=postgresql://... python migrate_to_postgres.py

O en Windows (PowerShell):
    $env:DATABASE_URL="postgresql://..."; python migrate_to_postgres.py
"""
import sqlite3
import psycopg2
import psycopg2.extras
import os
import sys

SQLITE_PATH = os.environ.get("SQLITE_PATH", "crm.db")

DATABASE_URL = os.environ.get("DATABASE_URL", "")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

if not DATABASE_URL:
    print("ERROR: Define la variable DATABASE_URL antes de ejecutar este script.")
    print("Ejemplo: $env:DATABASE_URL='postgresql://user:pass@host:port/db'")
    sys.exit(1)

# ── Conectar ──────────────────────────────────────────────────────────────────

sqlite_conn = sqlite3.connect(SQLITE_PATH)
sqlite_conn.row_factory = sqlite3.Row

pg_conn = psycopg2.connect(DATABASE_URL)
pg_cur = pg_conn.cursor()

# ── Prospectos ────────────────────────────────────────────────────────────────

rows = sqlite_conn.execute("SELECT * FROM prospectos ORDER BY id ASC").fetchall()
print(f"Migrando {len(rows)} prospectos...")

for r in rows:
    pg_cur.execute("""
        INSERT INTO prospectos
            (id, nombre, telefono, email, ciudad, categoria, tiene_web, estado_web,
             url_web, estado, oportunidad, ultima_gestion, notas, fecha_creacion, fecha_cierre)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (id) DO NOTHING
    """, (
        r["id"], r["nombre"], r["telefono"], r["email"], r["ciudad"],
        r["categoria"], r["tiene_web"], r["estado_web"],
        r["url_web"] if "url_web" in r.keys() else None,
        r["estado"], r["oportunidad"], r["ultima_gestion"],
        r["notas"], r["fecha_creacion"], r["fecha_cierre"],
    ))

# Sincronizar la secuencia SERIAL con el id más alto importado
pg_cur.execute("SELECT setval('prospectos_id_seq', (SELECT MAX(id) FROM prospectos))")
print(f"  OK — secuencia prospectos_id_seq actualizada")

# ── Emails enviados ───────────────────────────────────────────────────────────

rows_e = sqlite_conn.execute("SELECT * FROM emails_enviados ORDER BY id ASC").fetchall()
print(f"Migrando {len(rows_e)} emails enviados...")

for r in rows_e:
    pg_cur.execute("""
        INSERT INTO emails_enviados
            (id, prospecto_id, destinatario, asunto, cuerpo, plantilla, fecha_hora, estado)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (id) DO NOTHING
    """, (
        r["id"], r["prospecto_id"], r["destinatario"], r["asunto"],
        r["cuerpo"], r["plantilla"], r["fecha_hora"], r["estado"],
    ))

if rows_e:
    pg_cur.execute("SELECT setval('emails_enviados_id_seq', (SELECT MAX(id) FROM emails_enviados))")
    print(f"  OK — secuencia emails_enviados_id_seq actualizada")

# ── Config ────────────────────────────────────────────────────────────────────

rows_c = sqlite_conn.execute("SELECT * FROM config").fetchall()
print(f"Migrando {len(rows_c)} entradas de config...")

for r in rows_c:
    pg_cur.execute("""
        INSERT INTO config (clave, valor)
        VALUES (%s, %s)
        ON CONFLICT (clave) DO UPDATE SET valor = EXCLUDED.valor
    """, (r["clave"], r["valor"]))

# ── Commit y cierre ───────────────────────────────────────────────────────────

pg_conn.commit()
pg_cur.close()
pg_conn.close()
sqlite_conn.close()

print("\nMigración completada.")
