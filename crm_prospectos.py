from flask import Flask, request, jsonify, render_template_string
import sqlite3
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, date
import re
import json
import os

try:
    import psycopg2
    import psycopg2.extras
    _PSYCOPG2 = True
except ImportError:
    _PSYCOPG2 = False

app = Flask(__name__)

_DATABASE_URL = os.environ.get("DATABASE_URL", "")
if _DATABASE_URL.startswith("postgres://"):
    _DATABASE_URL = _DATABASE_URL.replace("postgres://", "postgresql://", 1)

# Si hay DATABASE_URL y psycopg2 disponible → PostgreSQL (Railway)
# Si no → SQLite local
_USE_PG = bool(_DATABASE_URL) and _PSYCOPG2
_SQLITE_PATH = os.environ.get("DB_PATH", "crm.db")


class DBConn:
    """API uniforme sobre sqlite3 o psycopg2 según el entorno."""

    def __init__(self, conn, pg=False):
        self._conn = conn
        self._pg = pg

    def execute(self, sql, params=()):
        if self._pg:
            sql = sql.replace("?", "%s")
            cur = self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(sql, params)
            return cur
        return self._conn.execute(sql, params)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def get_db():
    if _USE_PG:
        conn = psycopg2.connect(_DATABASE_URL)
    else:
        conn = sqlite3.connect(_SQLITE_PATH)
        conn.row_factory = sqlite3.Row
    return DBConn(conn, _USE_PG)


def init_db():
    conn = get_db()
    if _USE_PG:
        id_col = "SERIAL PRIMARY KEY"
        date_default = "DEFAULT to_char(CURRENT_DATE, 'YYYY-MM-DD')"
    else:
        id_col = "INTEGER PRIMARY KEY AUTOINCREMENT"
        date_default = "DEFAULT (date('now'))"

    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS prospectos (
            id {id_col},
            nombre TEXT NOT NULL,
            telefono TEXT,
            email TEXT,
            ciudad TEXT,
            categoria TEXT,
            tiene_web TEXT,
            estado_web TEXT,
            url_web TEXT,
            estado TEXT DEFAULT 'Pendiente',
            oportunidad TEXT,
            ultima_gestion TEXT,
            notas TEXT,
            fecha_creacion TEXT {date_default},
            fecha_cierre TEXT
        )
    """)
    if _USE_PG:
        for col in [("tiene_web", "TEXT"), ("estado_web", "TEXT"), ("url_web", "TEXT")]:
            conn.execute(f"ALTER TABLE prospectos ADD COLUMN IF NOT EXISTS {col[0]} {col[1]}")
    else:
        for col in [("tiene_web", "TEXT"), ("estado_web", "TEXT"), ("url_web", "TEXT")]:
            try:
                conn.execute(f"ALTER TABLE prospectos ADD COLUMN {col[0]} {col[1]}")
            except Exception:
                pass
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS emails_enviados (
            id {id_col},
            prospecto_id INTEGER NOT NULL,
            destinatario TEXT,
            asunto TEXT,
            cuerpo TEXT,
            plantilla TEXT,
            fecha_hora TEXT NOT NULL,
            estado TEXT DEFAULT 'enviado',
            FOREIGN KEY (prospecto_id) REFERENCES prospectos(id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS config (
            clave TEXT PRIMARY KEY,
            valor TEXT
        )
    """)
    conn.commit()
    conn.close()

ESTADOS = ['Pendiente', 'Contactado', 'Interesado', 'Negociando', 'Cerrado', 'Descartado']
OPORTUNIDADES = ['Web', 'Redes', 'Software']

ESTADO_COLOR = {
    'Pendiente': '#6b8a55',
    'Contactado': '#4a8a2a',
    'Interesado': '#6b2d7a',
    'Negociando': '#c8a050',
    'Cerrado': '#3d7a22',
    'Descartado': '#8b3030'
}

PLANTILLAS = {
    'sin_web': {
        'nombre': 'Negocio sin sitio web',
        'icono': '🌐',
        'asunto': 'Tu negocio merece estar en internet — {nombre}',
        'cuerpo': """Estimado/a equipo de {nombre},

Me comunico desde [Tu Agencia], una agencia digital especializada en negocios de {ciudad}.

Estuve buscando información sobre {categoria} en la zona y noté que {nombre} aún no cuenta con presencia en internet. Hoy más del 80% de las personas busca en Google antes de visitar un negocio o tomar una decisión de compra.

Sin un sitio web, cada día estás perdiendo clientes potenciales frente a la competencia que sí aparece en los resultados de búsqueda.

Lo que podemos hacer por {nombre}:
✓ Sitio web profesional y moderno
✓ Adaptado a celular (donde está el 90% de las búsquedas)
✓ Optimizado para aparecer en Google
✓ Con formulario de contacto e integración a WhatsApp
✓ Dominio y hosting incluidos el primer año

¿Le gustaría recibir una propuesta sin costo ni compromiso?

Quedo a su disposición para coordinar una llamada o reunión cuando le resulte conveniente.

Saludos cordiales,
[Tu nombre]
[Tu agencia]
[Teléfono / WhatsApp]"""
    },
    'web_mala': {
        'nombre': 'Negocio con web desactualizada',
        'icono': '🔧',
        'asunto': 'Encontramos oportunidades de mejora en el sitio de {nombre}',
        'cuerpo': """Estimado/a equipo de {nombre},

Mi nombre es [Tu nombre], soy parte del equipo de [Tu Agencia], una agencia digital con base en {ciudad}.

Visité el sitio web de {nombre} y, con toda sinceridad, me surgieron varias ideas para mejorar la experiencia de sus clientes y aumentar las consultas que reciben a través de internet.

Algunos puntos que podríamos optimizar:
✗ Velocidad de carga (afecta el posicionamiento en Google)
✗ Diseño adaptado a celular
✗ Claridad en los llamados a la acción
✗ SEO local para aparecer cuando buscan {categoria} en {ciudad}
✗ Integración con WhatsApp y redes sociales

Un sitio web bien optimizado puede duplicar o triplicar la cantidad de clientes que te contactan por internet. Y el rediseño tarda mucho menos de lo que imaginas.

¿Tienen 15 minutos esta semana para una llamada? Nos gustaría mostrarles exactamente qué cambiaríamos y por qué.

Saludos,
[Tu nombre]
[Tu agencia]
[Teléfono / WhatsApp]"""
    },
    'sin_redes': {
        'nombre': 'Negocio sin redes sociales',
        'icono': '📱',
        'asunto': 'Tus clientes te están buscando en Instagram, {nombre}',
        'cuerpo': """Estimado/a equipo de {nombre},

Te escribo desde [Tu Agencia], especialistas en marketing digital para negocios de {ciudad} y la región.

Noté que {nombre} aún no tiene presencia activa en redes sociales, o que su actividad podría potenciarse mucho más. Instagram y Facebook son hoy las principales vitrinas digitales para negocios de {categoria}, y la mayoría de tus potenciales clientes pasa horas ahí cada día.

Con una gestión profesional de redes sociales podrías:
✓ Llegar a miles de personas en {ciudad} y alrededores
✓ Mostrar tu trabajo, productos o servicios con contenido atractivo
✓ Generar confianza con reseñas y testimonios reales
✓ Conseguir clientes nuevos de forma constante y predecible
✓ Diferenciarte de la competencia local

Ofrecemos planes de gestión de redes desde [precio]/mes que incluyen estrategia, diseño de contenido, publicaciones y reportes mensuales.

¿Quieres ver ejemplos de lo que hemos logrado para negocios similares en la región?

Saludos,
[Tu nombre]
[Tu agencia]
[Teléfono / WhatsApp]"""
    }
}

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CRM Prospectos</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', sans-serif; background: #0d0d0d; color: #ffffff; min-height: 100vh; }
  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-track { background: #1a1a1a; }
  ::-webkit-scrollbar-thumb { background: #6b2d7a; border-radius: 3px; }

  .header { background: linear-gradient(135deg, #1a0d1e 0%, #0d0d0d 60%, #0d1a0d 100%); border-bottom: 1px solid #2d5a1b40; padding: 16px 24px; display: flex; align-items: center; gap: 16px; }
  .header h1 { font-size: 22px; font-weight: 700; color: #c8a050; letter-spacing: 1px; text-shadow: 0 0 20px #c8a05040; }
  .header-right { margin-left: auto; display: flex; align-items: center; gap: 14px; }
  .btn-config-email { background: #1a0d1e; border: 1px solid #6b2d7a50; color: #b07ac8; padding: 7px 14px; border-radius: 7px; font-size: 12px; cursor: pointer; display: flex; align-items: center; gap: 6px; transition: all 0.2s; }
  .btn-config-email:hover { border-color: #6b2d7a; background: #220d2c; color: #d4a0e0; }
  .status-dot { width: 8px; height: 8px; border-radius: 50%; background: #4a8a2a; display: inline-block; box-shadow: 0 0 6px #4a8a2a; }

  .container { padding: 20px 24px; }

  /* DASHBOARD */
  .dashboard { display: grid; grid-template-columns: repeat(6, 1fr); gap: 14px; margin-bottom: 20px; }
  .card { background: linear-gradient(145deg, #2d5a1b, #1e3d12); border: 1px solid #3d7a25; border-radius: 10px; padding: 16px; position: relative; overflow: hidden; transition: transform 0.2s, box-shadow 0.2s; }
  .card:hover { transform: translateY(-2px); box-shadow: 0 8px 24px rgba(74,138,42,0.2); }
  .card::before { content: ''; position: absolute; top: 0; left: 0; right: 0; height: 3px; }
  .card.total::before { background: #c8a050; }
  .card.hoy::before { background: #6b2d7a; }
  .card.interesados::before { background: #4a8a2a; }
  .card.cerrados::before { background: #c8a050; }
  .card.conversion::before { background: #8b4fa0; }
  .card.emails::before { background: #c8a050; }
  .card-label { font-size: 11px; color: #a0c878; text-transform: uppercase; letter-spacing: 0.8px; margin-bottom: 8px; }
  .card-value { font-size: 28px; font-weight: 700; color: #c8a050; text-shadow: 0 0 12px #c8a05050; }
  .card-sub { font-size: 11px; color: #6b8a55; margin-top: 4px; }

  /* FILTROS */
  .filters { background: #111811; border: 1px solid #2d5a1b50; border-radius: 10px; padding: 14px 18px; margin-bottom: 20px; display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
  .filters input, .filters select { background: #0d0d0d; border: 1px solid #2d5a1b; color: #ffffff; padding: 7px 12px; border-radius: 6px; font-size: 13px; outline: none; transition: border-color 0.2s; }
  .filters input:focus, .filters select:focus { border-color: #c8a050; box-shadow: 0 0 0 2px #c8a05020; }
  .filters input { width: 200px; }
  .filters select { min-width: 130px; }
  .filters label { font-size: 12px; color: #a0c878; margin-right: 4px; font-weight: 500; }
  .filter-group { display: flex; align-items: center; gap: 6px; }
  .btn-clear { background: transparent; border: 1px solid #2d5a1b; color: #6b8a55; padding: 7px 14px; border-radius: 6px; font-size: 12px; cursor: pointer; transition: all 0.2s; }
  .btn-clear:hover { border-color: #c8a050; color: #c8a050; }

  /* BARRA ACCIONES */
  .actions-bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
  .actions-bar-left { display: flex; gap: 10px; }
  .btn { padding: 8px 16px; border-radius: 7px; font-size: 13px; font-weight: 600; cursor: pointer; border: none; transition: all 0.2s; display: inline-flex; align-items: center; gap: 6px; letter-spacing: 0.3px; }
  .btn-primary { background: linear-gradient(135deg, #4a8a2a, #3d7a22); color: #ffffff; box-shadow: 0 2px 8px rgba(74,138,42,0.35); }
  .btn-primary:hover { background: linear-gradient(135deg, #5aa033, #4a8a2a); box-shadow: 0 4px 14px rgba(74,138,42,0.5); }
  .btn-import { background: #1a0d1e; border: 1px solid #6b2d7a50; color: #b07ac8; }
  .btn-import:hover { border-color: #6b2d7a; color: #d4a0e0; background: #220d2c; }
  .btn-dedup { background: #1e1a0d; border: 1px solid #c8a05050; color: #c8a050; }
  .btn-dedup:hover { border-color: #c8a050; background: #2a2210; box-shadow: 0 0 8px #c8a05030; }
  .count-label { color: #6b8a55; font-size: 13px; }
  .url-link { color: #6b8a55; font-size: 11px; text-decoration: none; display: inline-flex; align-items: center; gap: 3px; padding: 2px 6px; border-radius: 4px; border: 1px solid #2d5a1b30; transition: all 0.2s; max-width: 140px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .url-link:hover { color: #c8a050; border-color: #c8a05050; background: #1e1a0d; }

  /* TABLA */
  .table-wrap { background: #0f1a0f; border: 1px solid #2d5a1b40; border-radius: 10px; overflow: hidden; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  thead { background: linear-gradient(90deg, #0d150d, #111811); }
  th { padding: 11px 14px; text-align: left; color: #c8a050; font-weight: 700; font-size: 11px; text-transform: uppercase; letter-spacing: 0.8px; border-bottom: 1px solid #2d5a1b40; white-space: nowrap; }
  td { padding: 10px 14px; border-bottom: 1px solid #1a2a1a; vertical-align: middle; }
  tr:hover td { background: #142014; }
  tr:last-child td { border-bottom: none; }

  .badge-estado { display: inline-flex; align-items: center; padding: 4px 10px; border-radius: 20px; font-size: 11px; font-weight: 600; cursor: pointer; transition: opacity 0.2s; border: none; white-space: nowrap; }
  .badge-op { display: inline-flex; align-items: center; padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; }
  .badge-op.web { background: #1a0d1e; color: #b07ac8; border: 1px solid #6b2d7a50; }
  .badge-op.redes { background: #1e2d0d; color: #a0c878; border: 1px solid #4a8a2a50; }
  .badge-op.software { background: #1e1a0d; color: #c8a050; border: 1px solid #c8a05050; }

  /* BADGES WEB */
  .badge-web { display: inline-flex; align-items: center; gap: 4px; padding: 3px 9px; border-radius: 20px; font-size: 11px; font-weight: 600; white-space: nowrap; }
  .badge-web.si { background: #1e3d12; color: #a0c878; border: 1px solid #4a8a2a50; }
  .badge-web.no { background: #1a0d0d; color: #8b5555; border: 1px solid #8b303040; }
  .badge-web.none { color: #2d5a1b; font-style: italic; font-size: 11px; }
  .select-web { background: transparent; border: 1px solid transparent; cursor: pointer; font-size: 11px; font-weight: 600; padding: 3px 6px; border-radius: 5px; color: #a0c878; transition: all 0.2s; }
  .select-web:hover { border-color: #2d5a1b; background: #0d0d0d; }
  .select-web:focus { outline: none; border-color: #c8a050; }
  .badge-ew { display: inline-block; padding: 3px 9px; border-radius: 4px; font-size: 11px; font-weight: 600; white-space: nowrap; }
  .badge-ew.sinweb  { background: #1a0d0d; color: #c87070; border: 1px solid #8b303040; }
  .badge-ew.webmala { background: #1e1a0d; color: #c8a050; border: 1px solid #c8a05040; }
  .badge-ew.webok   { background: #1e3d12; color: #a0c878; border: 1px solid #4a8a2a40; }

  .notas-input { background: transparent; border: 1px solid transparent; color: #a0c878; padding: 4px 8px; border-radius: 5px; font-size: 12px; width: 160px; transition: all 0.2s; resize: none; }
  .notas-input:focus { border-color: #c8a050; background: #0d0d0d; color: #ffffff; outline: none; }

  .btn-wa { background: linear-gradient(135deg, #128c7e, #0a6b60); color: white; border: none; padding: 5px 9px; border-radius: 5px; font-size: 11px; cursor: pointer; transition: all 0.2s; white-space: nowrap; }
  .btn-wa:hover { opacity: 0.85; }
  .btn-call { background: #1a0d1e; color: #b07ac8; border: 1px solid #6b2d7a50; padding: 5px 9px; border-radius: 5px; font-size: 11px; cursor: pointer; transition: all 0.2s; white-space: nowrap; }
  .btn-call:hover { background: #220d2c; border-color: #6b2d7a; }
  .btn-email { background: linear-gradient(135deg, #1e1a0d, #2a2210); color: #c8a050; border: 1px solid #c8a05050; padding: 5px 9px; border-radius: 5px; font-size: 11px; cursor: pointer; transition: all 0.2s; white-space: nowrap; }
  .btn-email:hover { background: #2a2210; border-color: #c8a050; box-shadow: 0 0 8px #c8a05030; }
  .btn-hist { background: transparent; color: #6b8a55; border: 1px solid #2d5a1b40; padding: 5px 8px; border-radius: 5px; font-size: 11px; cursor: pointer; transition: all 0.2s; white-space: nowrap; }
  .btn-hist:hover { border-color: #4a8a2a; color: #a0c878; }
  .btn-del { background: transparent; color: #8b3030; border: 1px solid #8b303020; padding: 5px 8px; border-radius: 5px; font-size: 11px; cursor: pointer; transition: all 0.2s; }
  .btn-del:hover { background: #8b303025; color: #ef4444; border-color: #ef444440; }
  .acciones-cell { display: flex; gap: 4px; align-items: center; flex-wrap: wrap; }

  .fecha-small { font-size: 11px; color: #6b8a55; }
  .nombre-cell { font-weight: 600; color: #ffffff; }
  .email-small { font-size: 11px; color: #6b8a55; }
  .empty-state { text-align: center; padding: 60px; color: #2d5a1b; }
  .empty-state span { font-size: 40px; display: block; margin-bottom: 12px; }

  /* MODALES */
  .modal-bg { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.88); z-index: 100; justify-content: center; align-items: center; backdrop-filter: blur(4px); }
  .modal-bg.show { display: flex; }
  .modal { background: linear-gradient(145deg, #111811, #0f150f); border: 1px solid #2d5a1b; border-radius: 12px; padding: 28px; width: 520px; max-height: 92vh; overflow-y: auto; box-shadow: 0 20px 60px rgba(0,0,0,0.8), 0 0 30px rgba(74,138,42,0.1); }
  .modal.wide { width: 680px; }
  .modal.purple { border-color: #6b2d7a; box-shadow: 0 20px 60px rgba(0,0,0,0.8), 0 0 30px rgba(107,45,122,0.15); }
  .modal.gold { border-color: #c8a050; box-shadow: 0 20px 60px rgba(0,0,0,0.8), 0 0 30px rgba(200,160,80,0.12); }
  .modal h2 { font-size: 18px; margin-bottom: 6px; color: #c8a050; font-weight: 700; }
  .modal-subtitle { font-size: 12px; color: #6b8a55; margin-bottom: 20px; }
  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .form-group { display: flex; flex-direction: column; gap: 6px; }
  .form-group.full { grid-column: 1 / -1; }
  .form-group label { font-size: 12px; color: #a0c878; font-weight: 600; letter-spacing: 0.3px; }
  .form-group input, .form-group select, .form-group textarea { background: #0d0d0d; border: 1px solid #2d5a1b; color: #ffffff; padding: 9px 12px; border-radius: 7px; font-size: 13px; outline: none; transition: all 0.2s; font-family: inherit; }
  .form-group input:focus, .form-group select:focus, .form-group textarea:focus { border-color: #c8a050; box-shadow: 0 0 0 2px #c8a05020; }
  .form-group textarea { resize: vertical; min-height: 70px; }
  .modal-actions { display: flex; gap: 10px; justify-content: flex-end; margin-top: 20px; }
  .btn-cancel { background: transparent; border: 1px solid #2d5a1b; color: #6b8a55; padding: 9px 18px; border-radius: 7px; cursor: pointer; font-size: 13px; transition: all 0.2s; }
  .btn-cancel:hover { border-color: #6b2d7a; color: #b07ac8; }
  .btn-send { background: linear-gradient(135deg, #c8a050, #a0782a); color: #0d0d0d; font-weight: 700; padding: 9px 22px; border-radius: 7px; border: none; cursor: pointer; font-size: 13px; transition: all 0.2s; display: inline-flex; align-items: center; gap: 6px; }
  .btn-send:hover { background: linear-gradient(135deg, #d4b060, #c8a050); box-shadow: 0 4px 16px #c8a05040; }
  .btn-send:disabled { opacity: 0.5; cursor: not-allowed; }

  /* PLANTILLAS EMAIL */
  .plantillas-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 18px; }
  .plantilla-card { background: #0d0d0d; border: 2px solid #2d5a1b; border-radius: 9px; padding: 12px 10px; cursor: pointer; transition: all 0.2s; text-align: center; }
  .plantilla-card:hover { border-color: #c8a050; background: #1e1a0d; }
  .plantilla-card.selected { border-color: #c8a050; background: #1e1a0d; box-shadow: 0 0 14px #c8a05030; }
  .plantilla-card .p-icon { font-size: 22px; margin-bottom: 6px; }
  .plantilla-card .p-name { font-size: 11px; font-weight: 600; color: #a0c878; line-height: 1.3; }

  .email-body-wrap { position: relative; }
  .email-char-count { position: absolute; bottom: 6px; right: 8px; font-size: 10px; color: #6b8a55; pointer-events: none; }

  /* HISTORIAL EMAIL */
  .hist-list { display: flex; flex-direction: column; gap: 10px; max-height: 400px; overflow-y: auto; }
  .hist-item { background: #0d0d0d; border: 1px solid #2d5a1b30; border-radius: 8px; padding: 12px 14px; }
  .hist-item-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 6px; gap: 8px; }
  .hist-asunto { font-size: 13px; font-weight: 600; color: #e2e8f0; flex: 1; }
  .hist-fecha { font-size: 11px; color: #6b8a55; white-space: nowrap; }
  .hist-plantilla { font-size: 11px; color: #b07ac8; }
  .hist-destinatario { font-size: 11px; color: #6b8a55; margin-top: 2px; }
  .hist-empty { text-align: center; padding: 30px; color: #2d5a1b; font-size: 13px; }

  /* CONFIG EMAIL */
  .config-hint { background: #1a0d1e; border: 1px solid #6b2d7a30; border-radius: 8px; padding: 12px 14px; margin-bottom: 16px; font-size: 12px; color: #a07ac8; line-height: 1.6; }
  .config-hint strong { color: #d4a0e0; }
  .config-status { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; padding: 4px 10px; border-radius: 20px; margin-top: 8px; }
  .config-status.ok { background: #1e3d12; color: #a0c878; border: 1px solid #4a8a2a40; }
  .config-status.no { background: #1a0d0d; color: #8b5555; border: 1px solid #8b303040; }

  /* IMPORT */
  .import-zone { border: 2px dashed #2d5a1b; border-radius: 10px; padding: 30px; text-align: center; margin: 16px 0; transition: all 0.2s; }
  .import-zone:hover { border-color: #c8a050; background: #0f150f; }
  .import-zone input { display: none; }
  .import-zone label { cursor: pointer; color: #6b8a55; }
  .import-zone label:hover { color: #c8a050; }
  .import-result { font-size: 13px; color: #4a8a2a; margin-top: 10px; font-weight: 500; }
  .import-error { font-size: 13px; color: #ef4444; margin-top: 10px; }

  /* TOAST */
  .toast { position: fixed; bottom: 24px; right: 24px; background: linear-gradient(135deg, #2d5a1b, #4a8a2a); color: white; padding: 12px 20px; border-radius: 8px; font-size: 13px; z-index: 999; opacity: 0; transform: translateY(10px); transition: all 0.3s; pointer-events: none; border: 1px solid #4a8a2a; box-shadow: 0 4px 20px rgba(74,138,42,0.4); max-width: 320px; }
  .toast.show { opacity: 1; transform: translateY(0); }
  .toast.error { background: linear-gradient(135deg, #5a1b1b, #8b2020); border-color: #8b2020; box-shadow: 0 4px 20px rgba(139,32,32,0.4); }
  .toast.gold { background: linear-gradient(135deg, #3a2a0d, #c8a050); border-color: #c8a050; box-shadow: 0 4px 20px rgba(200,160,80,0.4); color: #0d0d0d; }

  .select-estado { background: transparent; border: none; cursor: pointer; font-size: 11px; font-weight: 600; padding: 4px 10px; border-radius: 20px; }
  option { background: #111811; color: #ffffff; }
  .divider { border: none; border-top: 1px solid #2d5a1b30; margin: 16px 0; }

  @media (max-width: 1400px) { .dashboard { grid-template-columns: repeat(3, 1fr); } }
  @media (max-width: 900px) {
    .dashboard { grid-template-columns: repeat(2, 1fr); }
    .form-grid { grid-template-columns: 1fr; }
    .plantillas-grid { grid-template-columns: 1fr; }
    .modal.wide { width: 95vw; }
  }
</style>
</head>
<body>

<div class="header">
  <h1>&#127919; CRM Prospectos</h1>
  <span style="color:#6b8a55;font-size:13px">&#9670; Gestión comercial de oportunidades</span>
  <div class="header-right">
    <button class="btn-config-email" onclick="showConfigEmail()">&#9881; Configurar Email</button>
    <span class="status-dot"></span>
    <span style="font-size:11px;color:#6b8a55">Sistema activo</span>
  </div>
</div>

<div class="container">

  <!-- DASHBOARD -->
  <div class="dashboard">
    <div class="card total">
      <div class="card-label">Total Prospectos</div>
      <div class="card-value" id="stat-total">0</div>
      <div class="card-sub">en base de datos</div>
    </div>
    <div class="card hoy">
      <div class="card-label">Contactados Hoy</div>
      <div class="card-value" id="stat-hoy">0</div>
      <div class="card-sub">gestionados hoy</div>
    </div>
    <div class="card interesados">
      <div class="card-label">Interesados</div>
      <div class="card-value" id="stat-interesados">0</div>
      <div class="card-sub">en proceso activo</div>
    </div>
    <div class="card cerrados">
      <div class="card-label">Cerrados Mes</div>
      <div class="card-value" id="stat-cerrados">0</div>
      <div class="card-sub">este mes</div>
    </div>
    <div class="card conversion">
      <div class="card-label">Conversión</div>
      <div class="card-value" id="stat-conv">0%</div>
      <div class="card-sub">cerrados / total</div>
    </div>
    <div class="card emails">
      <div class="card-label">Emails Enviados</div>
      <div class="card-value" id="stat-emails">0</div>
      <div class="card-sub">este mes</div>
    </div>
  </div>

  <!-- FILTROS -->
  <div class="filters">
    <div class="filter-group">
      <label>Buscar</label>
      <input type="text" id="f-nombre" placeholder="Nombre o empresa..." oninput="applyFilters()">
    </div>
    <div class="filter-group">
      <label>Estado</label>
      <select id="f-estado" onchange="applyFilters()">
        <option value="">Todos</option>
        <option>Pendiente</option><option>Contactado</option><option>Interesado</option>
        <option>Negociando</option><option>Cerrado</option><option>Descartado</option>
      </select>
    </div>
    <div class="filter-group">
      <label>Ciudad</label>
      <select id="f-ciudad" onchange="applyFilters()"><option value="">Todas</option></select>
    </div>
    <div class="filter-group">
      <label>Oportunidad</label>
      <select id="f-op" onchange="applyFilters()">
        <option value="">Todas</option><option>Web</option><option>Redes</option><option>Software</option>
      </select>
    </div>
    <div class="filter-group">
      <label>Estado Web</label>
      <select id="f-estado-web" onchange="applyFilters()">
        <option value="">Todos</option>
        <option value="Sin web">Sin web</option>
        <option value="Web mala">Web mala</option>
        <option value="Web ok">Web ok</option>
        <option value="Sí">Tiene web (Sí)</option>
        <option value="No">Sin web (No)</option>
      </select>
    </div>
    <button class="btn-clear" onclick="clearFilters()">&#10005; Limpiar</button>
  </div>

  <!-- BARRA ACCIONES -->
  <div class="actions-bar">
    <div class="actions-bar-left">
      <button class="btn btn-primary" onclick="showModal()">+ Nuevo Prospecto</button>
      <button class="btn btn-import" onclick="showImport()">&#128229; Importar Excel</button>
      <button class="btn btn-dedup" onclick="limpiarDuplicados()">&#128465; Limpiar Duplicados</button>
    </div>
    <span class="count-label" id="count-label">0 prospectos</span>
  </div>

  <!-- TABLA -->
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>Nombre / Empresa</th>
          <th>Tel&eacute;fono</th>
          <th>Ciudad</th>
          <th>Categor&iacute;a</th>
          <th>Tiene Web</th>
          <th>Estado Web</th>
          <th>URL Web</th>
          <th>Estado</th>
          <th>Oportunidad</th>
          <th>&Uacute;lt. Gesti&oacute;n</th>
          <th>Notas</th>
          <th>Acciones</th>
        </tr>
      </thead>
      <tbody id="tabla-body">
        <tr><td colspan="12" class="empty-state"><span>&#128269;</span>Cargando...</td></tr>
      </tbody>
    </table>
  </div>
</div>

<!-- ═══ MODAL NUEVO PROSPECTO ═══ -->
<div class="modal-bg" id="modal-nuevo">
  <div class="modal">
    <h2>Nuevo Prospecto</h2>
    <div class="form-grid">
      <div class="form-group">
        <label>Nombre / Empresa *</label>
        <input type="text" id="m-nombre" placeholder="Ej: Panadería El Sol">
      </div>
      <div class="form-group">
        <label>Teléfono</label>
        <input type="text" id="m-tel" placeholder="+56 9 1234 5678">
      </div>
      <div class="form-group">
        <label>Email</label>
        <input type="email" id="m-email" placeholder="contacto@empresa.cl">
      </div>
      <div class="form-group">
        <label>Ciudad</label>
        <input type="text" id="m-ciudad" placeholder="Valdivia">
      </div>
      <div class="form-group">
        <label>Categoría</label>
        <input type="text" id="m-cat" placeholder="Retail, Gastronomía...">
      </div>
      <div class="form-group full">
        <label>URL del Sitio Web</label>
        <input type="url" id="m-url-web" placeholder="https://www.ejemplo.cl">
      </div>
      <div class="form-group">
        <label>¿Tiene Web?</label>
        <select id="m-tiene-web">
          <option value="">Sin dato</option>
          <option value="Sí">Sí</option>
          <option value="No">No</option>
        </select>
      </div>
      <div class="form-group">
        <label>Estado Web</label>
        <select id="m-estado-web">
          <option value="">Sin dato</option>
          <option value="Sin web">Sin web</option>
          <option value="Web mala">Web mala</option>
          <option value="Web ok">Web ok</option>
        </select>
      </div>
      <div class="form-group">
        <label>Oportunidad</label>
        <select id="m-op">
          <option value="">Seleccionar</option>
          <option>Web</option><option>Redes</option><option>Software</option>
        </select>
      </div>
      <div class="form-group">
        <label>Estado</label>
        <select id="m-estado">
          <option>Pendiente</option><option>Contactado</option><option>Interesado</option>
          <option>Negociando</option><option>Cerrado</option><option>Descartado</option>
        </select>
      </div>
      <div class="form-group full">
        <label>Notas</label>
        <textarea id="m-notas" placeholder="Observaciones, contexto..."></textarea>
      </div>
    </div>
    <div class="modal-actions">
      <button class="btn-cancel" onclick="hideModal()">Cancelar</button>
      <button class="btn btn-primary" onclick="guardarProspecto()">Guardar</button>
    </div>
  </div>
</div>

<!-- ═══ MODAL IMPORTAR ═══ -->
<div class="modal-bg" id="modal-import">
  <div class="modal">
    <h2>&#128229; Importar desde Excel</h2>
    <p style="color:#6b8a55;font-size:13px;margin-bottom:12px;">
      Columnas esperadas: <em style="color:#a0c878">nombre, telefono, email, ciudad, categoria, oportunidad, estado, notas</em>
    </p>
    <div class="import-zone" ondragover="event.preventDefault()" ondrop="handleDrop(event)">
      <input type="file" id="file-input" accept=".xlsx,.xls" onchange="handleFile(this.files[0])">
      <label for="file-input">
        <div style="font-size:36px;margin-bottom:8px">&#128190;</div>
        <div style="font-size:14px;">Arrastra el archivo aquí o <span style="color:#c8a050">haz clic para seleccionar</span></div>
        <div style="font-size:11px;color:#475569;margin-top:6px">.xlsx / .xls</div>
      </label>
    </div>
    <div id="import-msg"></div>
    <div class="modal-actions">
      <button class="btn-cancel" onclick="hideImport()">Cerrar</button>
    </div>
  </div>
</div>

<!-- ═══ MODAL CONFIGURAR EMAIL ═══ -->
<div class="modal-bg" id="modal-config-email">
  <div class="modal purple">
    <h2>&#9881; Configuración de Email</h2>
    <div class="modal-subtitle">Configura tu cuenta Gmail para enviar emails desde el CRM</div>
    <div class="config-hint">
      <strong>¿Cómo obtener la Contraseña de Aplicación?</strong><br>
      1. Ve a <strong>myaccount.google.com</strong> → Seguridad<br>
      2. Activa la <strong>Verificación en 2 pasos</strong><br>
      3. Busca <strong>Contraseñas de aplicación</strong><br>
      4. Crea una nueva → selecciona "Correo" → copia las 16 letras
    </div>
    <div class="form-grid">
      <div class="form-group full">
        <label>Tu email de Gmail *</label>
        <input type="email" id="cfg-email" placeholder="tuagencia@gmail.com">
      </div>
      <div class="form-group full">
        <label>Contraseña de Aplicación (16 caracteres) *</label>
        <input type="password" id="cfg-pass" placeholder="xxxx xxxx xxxx xxxx" autocomplete="new-password">
      </div>
      <div class="form-group full">
        <label>Nombre del remitente</label>
        <input type="text" id="cfg-nombre" placeholder="Tu Agencia Digital">
      </div>
    </div>
    <div id="cfg-status"></div>
    <div class="modal-actions">
      <button class="btn-cancel" onclick="hideConfigEmail()">Cancelar</button>
      <button class="btn btn-primary" onclick="probarEmail()">&#10003; Probar conexión</button>
      <button class="btn btn-send" onclick="guardarConfigEmail()">Guardar</button>
    </div>
  </div>
</div>

<!-- ═══ MODAL ENVIAR EMAIL ═══ -->
<div class="modal-bg" id="modal-email">
  <div class="modal wide gold">
    <h2>&#9993; Enviar Email</h2>
    <div class="modal-subtitle" id="email-modal-sub">Selecciona una plantilla y personaliza el mensaje</div>

    <div class="form-group" style="margin-bottom:14px">
      <label>Selecciona plantilla</label>
      <div class="plantillas-grid">
        <div class="plantilla-card" id="pt-sin_web" onclick="seleccionarPlantilla('sin_web')">
          <div class="p-icon">&#127760;</div>
          <div class="p-name">Negocio sin sitio web</div>
        </div>
        <div class="plantilla-card" id="pt-web_mala" onclick="seleccionarPlantilla('web_mala')">
          <div class="p-icon">&#128295;</div>
          <div class="p-name">Web desactualizada</div>
        </div>
        <div class="plantilla-card" id="pt-sin_redes" onclick="seleccionarPlantilla('sin_redes')">
          <div class="p-icon">&#128241;</div>
          <div class="p-name">Sin redes sociales</div>
        </div>
      </div>
    </div>

    <div class="form-grid">
      <div class="form-group full">
        <label>Para</label>
        <input type="email" id="e-para" placeholder="correo@destino.cl">
      </div>
      <div class="form-group full">
        <label>Asunto</label>
        <input type="text" id="e-asunto" placeholder="Asunto del email">
      </div>
      <div class="form-group full email-body-wrap">
        <label>Mensaje</label>
        <textarea id="e-cuerpo" rows="12" style="min-height:220px;line-height:1.6;font-size:12px"
          oninput="updateCharCount()" placeholder="Selecciona una plantilla o escribe tu mensaje..."></textarea>
        <span class="email-char-count" id="char-count">0 car.</span>
      </div>
    </div>

    <div id="email-send-status" style="margin-top:10px;font-size:12px"></div>
    <div class="modal-actions">
      <button class="btn-cancel" onclick="hideEmail()">Cancelar</button>
      <button class="btn btn-send" id="btn-enviar" onclick="enviarEmail()">&#9993; Enviar Email</button>
    </div>
  </div>
</div>

<!-- ═══ MODAL HISTORIAL EMAIL ═══ -->
<div class="modal-bg" id="modal-hist">
  <div class="modal wide">
    <h2>&#128338; Historial de Emails</h2>
    <div class="modal-subtitle" id="hist-modal-sub"></div>
    <div class="hist-list" id="hist-list">
      <div class="hist-empty">Cargando...</div>
    </div>
    <div class="modal-actions">
      <button class="btn-cancel" onclick="hideHist()">Cerrar</button>
    </div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
let allData = [];
let emailProspectoId = null;
let emailProspectoNombre = '';
let plantillas = {};

const ESTADO_COLOR = {
  'Pendiente': '#6b8a55', 'Contactado': '#4a8a2a', 'Interesado': '#6b2d7a',
  'Negociando': '#c8a050', 'Cerrado': '#3d7a22', 'Descartado': '#8b3030'
};
const ESTADOS = ['Pendiente','Contactado','Interesado','Negociando','Cerrado','Descartado'];

function showToast(msg, type='') {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = 'toast show' + (type ? ' '+type : '');
  setTimeout(()=>{ t.className='toast'; }, 3200);
}

function escHtml(s) {
  if (!s) return '';
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function esCelular(tel) {
  let d = tel.replace(/\\D/g, '');
  // Quitar código de país +56 / 56
  if (d.startsWith('56') && d.length >= 11) d = d.slice(2);
  // Celular chileno: 9 dígitos comenzando con 9
  return d.length >= 8 && d.startsWith('9');
}

function renderEstadoWeb(val, pid) {
  const opciones = ['', 'Sin web', 'Web mala', 'Web ok'];
  const cls = {'Sin web':'sinweb','Web mala':'webmala','Web ok':'webok'};
  const opts = opciones.map(o =>
    `<option value="${o}" ${o===val?'selected':''}>${o||'—'}</option>`
  ).join('');
  const c = cls[val] || '';
  return `<select class="select-web badge-ew ${c}" onchange="actualizarWeb(${pid}, null, this.value)"
    style="min-width:76px">${opts}</select>`;
}

function renderUrlWeb(url, pid) {
  if (!url) return `<span style="color:#2d5a1b;font-size:11px">—</span>`;
  let href = url;
  if (!/^https?:\\/\\//i.test(href)) href = 'https://' + href;
  const label = url.replace(/^https?:\\/\\//i, '').replace(/\\/+$/, '').substring(0, 22) + (url.length > 22 ? '…' : '');
  return `<a class="url-link" href="${escHtml(href)}" target="_blank" rel="noopener" title="${escHtml(url)}">&#127760; ${escHtml(label)}</a>`;
}

async function limpiarDuplicados() {
  if (!confirm('¿Eliminar todos los registros duplicados? Se conservará el más antiguo de cada grupo.')) return;
  const data = await fetch('/api/limpiar_duplicados', {method:'POST'}).then(r=>r.json());
  if (data.ok) {
    await loadData();
    const msg = data.eliminados > 0
      ? `${data.eliminados} duplicado${data.eliminados!==1?'s':''} eliminado${data.eliminados!==1?'s':''}`
      : 'No se encontraron duplicados';
    showToast(msg, data.eliminados > 0 ? 'gold' : '');
  }
}

async function actualizarWeb(pid, tieneWeb, estadoWeb) {
  const p = allData.find(x=>x.id===pid);
  if (!p) return;
  const tw = tieneWeb !== null ? tieneWeb : (p.tiene_web || '');
  const ew = estadoWeb !== null ? estadoWeb : (p.estado_web || '');
  await fetch(`/api/prospecto/${pid}/web`, {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({tiene_web: tw || null, estado_web: ew || null})
  });
  p.tiene_web = tw || null;
  p.estado_web = ew || null;
}

/* ── CARGA DATOS ── */
async function loadData() {
  const [prosp, ptRes] = await Promise.all([
    fetch('/api/prospectos').then(r=>r.json()),
    fetch('/api/plantillas').then(r=>r.json())
  ]);
  allData = prosp;
  plantillas = ptRes;
  populateCiudades();
  applyFilters();
  updateStats();
}

async function updateStats() {
  const today = new Date().toISOString().slice(0,10);
  const mes = today.slice(0,7);
  document.getElementById('stat-total').textContent = allData.length;
  document.getElementById('stat-hoy').textContent = allData.filter(p=>p.ultima_gestion&&p.ultima_gestion.slice(0,10)===today).length;
  document.getElementById('stat-interesados').textContent = allData.filter(p=>['Interesado','Negociando'].includes(p.estado)).length;
  document.getElementById('stat-cerrados').textContent = allData.filter(p=>p.estado==='Cerrado'&&p.ultima_gestion&&p.ultima_gestion.startsWith(mes)).length;
  const pct = allData.length ? Math.round(allData.filter(p=>p.estado==='Cerrado').length/allData.length*100) : 0;
  document.getElementById('stat-conv').textContent = pct+'%';
  const eRes = await fetch('/api/emails/stats').then(r=>r.json());
  document.getElementById('stat-emails').textContent = eRes.mes || 0;
}

function populateCiudades() {
  const sel = document.getElementById('f-ciudad');
  const cur = sel.value;
  const ciudades = [...new Set(allData.map(p=>p.ciudad).filter(Boolean))].sort();
  sel.innerHTML = '<option value="">Todas</option>'+ciudades.map(c=>`<option value="${c}">${c}</option>`).join('');
  sel.value = cur;
}

function applyFilters() {
  const nombre = document.getElementById('f-nombre').value.toLowerCase();
  const estado = document.getElementById('f-estado').value;
  const ciudad = document.getElementById('f-ciudad').value;
  const op = document.getElementById('f-op').value;
  const estadoWeb = document.getElementById('f-estado-web').value;
  const filtered = allData.filter(p=>{
    if (nombre && !p.nombre.toLowerCase().includes(nombre)) return false;
    if (estado && p.estado!==estado) return false;
    if (ciudad && p.ciudad!==ciudad) return false;
    if (op && p.oportunidad!==op) return false;
    if (estadoWeb) {
      if (estadoWeb === 'Sí' || estadoWeb === 'No') {
        if ((p.tiene_web || '') !== estadoWeb) return false;
      } else {
        if ((p.estado_web || '') !== estadoWeb) return false;
      }
    }
    return true;
  });
  renderTable(filtered);
  document.getElementById('count-label').textContent = `${filtered.length} prospecto${filtered.length!==1?'s':''}`;
}

function clearFilters() {
  ['f-nombre','f-estado','f-ciudad','f-op','f-estado-web'].forEach(id=>{ document.getElementById(id).value=''; });
  applyFilters();
}

function renderTable(data) {
  const tbody = document.getElementById('tabla-body');
  if (!data.length) {
    tbody.innerHTML = '<tr><td colspan="12" class="empty-state"><span>&#128269;</span>Sin prospectos encontrados</td></tr>';
    return;
  }
  tbody.innerHTML = data.map(p => {
    const color = ESTADO_COLOR[p.estado] || '#6b7280';
    const opClass = p.oportunidad ? p.oportunidad.toLowerCase() : '';
    const tel = (p.telefono||'').replace(/\\D/g,'');
    const celular = tel && esCelular(tel);
    const waUrl = celular ? `https://wa.me/${tel}?text=${encodeURIComponent('Hola '+p.nombre+', te contacto desde nuestra agencia...')}` : '#';
    const fecha = p.ultima_gestion ? p.ultima_gestion.slice(0,10) : '—';
    const opcionesEstado = ESTADOS.map(e=>`<option value="${e}" ${e===p.estado?'selected':''}>${e}</option>`).join('');
    const tieneEmail = p.email && p.email.includes('@');
    return `<tr>
      <td>
        <div class="nombre-cell">${escHtml(p.nombre)}</div>
        ${p.email ? `<div class="email-small">&#9993; ${escHtml(p.email)}</div>` : ''}
      </td>
      <td style="white-space:nowrap;color:#a0c878">${escHtml(p.telefono||'—')}</td>
      <td style="color:#94a3b8">${escHtml(p.ciudad||'—')}</td>
      <td style="color:#6b8a55;font-size:12px">${escHtml(p.categoria||'—')}</td>
      <td>
        <select class="select-web" onchange="actualizarWeb(${p.id}, this.value, null)"
          style="${p.tiene_web==='Sí'?'color:#a0c878':'color:#8b5555'}">
          <option value="" ${!p.tiene_web?'selected':''}>—</option>
          <option value="Sí" ${p.tiene_web==='Sí'?'selected':''}>✓ Sí</option>
          <option value="No" ${p.tiene_web==='No'?'selected':''}>✗ No</option>
        </select>
      </td>
      <td>${renderEstadoWeb(p.estado_web, p.id)}</td>
      <td>${renderUrlWeb(p.url_web, p.id)}</td>
      <td>
        <select class="badge-estado select-estado" style="background:${color}20;color:${color};border:1px solid ${color}40"
          onchange="cambiarEstado(${p.id}, this.value)">${opcionesEstado}</select>
      </td>
      <td>${p.oportunidad ? `<span class="badge-op ${opClass}">${p.oportunidad}</span>` : '<span style="color:#2d5a1b">—</span>'}</td>
      <td class="fecha-small">${fecha}</td>
      <td><textarea class="notas-input" rows="2" onblur="guardarNota(${p.id}, this.value)">${escHtml(p.notas||'')}</textarea></td>
      <td>
        <div class="acciones-cell">
          ${celular ? `<button class="btn-wa" onclick="window.open('${waUrl}','_blank')">&#128172;</button>` : ''}
          ${tel ? `<button class="btn-call" onclick="window.location='tel:${escHtml(p.telefono||'')}'">&#128222;</button>` : ''}
          <button class="btn-email" onclick="abrirEmail(${p.id})" title="${tieneEmail?'Enviar email':'Sin email registrado'}" ${!tieneEmail?'style="opacity:0.4"':''}>&#9993;</button>
          <button class="btn-hist" onclick="verHistorial(${p.id}, '${escHtml(p.nombre)}')" title="Ver historial de emails">&#128338;</button>
          <button class="btn-del" onclick="eliminar(${p.id})">&#128465;</button>
        </div>
      </td>
    </tr>`;
  }).join('');
}

/* ── PROSPECTOS CRUD ── */
async function cambiarEstado(id, estado) {
  await fetch(`/api/prospecto/${id}/estado`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({estado})});
  await loadData();
  showToast(`Estado → ${estado}`);
}

async function guardarNota(id, notas) {
  await fetch(`/api/prospecto/${id}/notas`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({notas})});
  const p = allData.find(x=>x.id===id);
  if (p) p.notas = notas;
}

async function eliminar(id) {
  if (!confirm('¿Eliminar este prospecto?')) return;
  await fetch(`/api/prospecto/${id}`, {method:'DELETE'});
  await loadData();
  showToast('Prospecto eliminado');
}

function showModal() { document.getElementById('modal-nuevo').classList.add('show'); }
function hideModal() { document.getElementById('modal-nuevo').classList.remove('show'); }
function showImport() { document.getElementById('modal-import').classList.add('show'); }
function hideImport() { document.getElementById('modal-import').classList.remove('show'); }

async function guardarProspecto() {
  const nombre = document.getElementById('m-nombre').value.trim();
  if (!nombre) { showToast('El nombre es obligatorio', 'error'); return; }
  await fetch('/api/prospecto', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({
    nombre, telefono: document.getElementById('m-tel').value,
    email: document.getElementById('m-email').value, ciudad: document.getElementById('m-ciudad').value,
    categoria: document.getElementById('m-cat').value,
    url_web: document.getElementById('m-url-web').value || null,
    tiene_web: document.getElementById('m-tiene-web').value || null,
    estado_web: document.getElementById('m-estado-web').value || null,
    oportunidad: document.getElementById('m-op').value,
    estado: document.getElementById('m-estado').value, notas: document.getElementById('m-notas').value,
  })});
  ['m-nombre','m-tel','m-email','m-ciudad','m-cat','m-notas','m-url-web'].forEach(id=>{ document.getElementById(id).value=''; });
  ['m-tiene-web','m-estado-web','m-op','m-estado'].forEach(id=>{ document.getElementById(id).selectedIndex=0; });
  hideModal();
  await loadData();
  showToast('Prospecto guardado');
}

function handleDrop(e) { e.preventDefault(); const f=e.dataTransfer.files[0]; if(f) handleFile(f); }
async function handleFile(file) {
  if (!file) return;
  const msg = document.getElementById('import-msg');
  msg.innerHTML = '<div style="color:#c8a050;font-size:13px">&#9203; Importando...</div>';
  const fd = new FormData(); fd.append('file', file);
  const data = await fetch('/api/importar', {method:'POST', body: fd}).then(r=>r.json());
  if (data.ok) {
    const parts = [];
    if (data.insertados > 0) parts.push(`${data.insertados} nuevo${data.insertados!==1?'s':''}`);
    if (data.actualizados > 0) parts.push(`${data.actualizados} actualizado${data.actualizados!==1?'s':''}`);
    const resumen = parts.length ? parts.join(' · ') : 'Sin cambios';
    msg.innerHTML = `<div class="import-result">&#10003; ${resumen}</div>`;
    await loadData(); showToast(resumen);
  } else {
    msg.innerHTML = `<div class="import-error">&#10007; ${data.error}</div>`;
  }
}

/* ── CONFIG EMAIL ── */
function showConfigEmail() {
  fetch('/api/config/email').then(r=>r.json()).then(d=>{
    document.getElementById('cfg-email').value = d.email || '';
    document.getElementById('cfg-pass').value = d.pass_guardada ? '••••••••••••••••' : '';
    document.getElementById('cfg-nombre').value = d.nombre || '';
    const st = document.getElementById('cfg-status');
    st.innerHTML = d.email
      ? `<div class="config-status ok">&#10003; Email configurado: ${escHtml(d.email)}</div>`
      : `<div class="config-status no">&#9888; No configurado</div>`;
    document.getElementById('modal-config-email').classList.add('show');
  });
}
function hideConfigEmail() { document.getElementById('modal-config-email').classList.remove('show'); }

async function guardarConfigEmail() {
  const email = document.getElementById('cfg-email').value.trim();
  const pass = document.getElementById('cfg-pass').value;
  const nombre = document.getElementById('cfg-nombre').value.trim();
  if (!email) { showToast('El email es obligatorio', 'error'); return; }
  if (pass && pass.includes('•')) {
    await fetch('/api/config/email', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({email, nombre})});
  } else {
    await fetch('/api/config/email', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({email, pass, nombre})});
  }
  hideConfigEmail();
  showToast('Configuración guardada', 'gold');
}

async function probarEmail() {
  const email = document.getElementById('cfg-email').value.trim();
  const pass = document.getElementById('cfg-pass').value;
  if (!email || !pass || pass.includes('•')) { showToast('Completa email y contraseña', 'error'); return; }
  const st = document.getElementById('cfg-status');
  st.innerHTML = '<div style="color:#c8a050;font-size:12px">&#9203; Probando conexión...</div>';
  const data = await fetch('/api/config/email/probar', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({email, pass})}).then(r=>r.json());
  st.innerHTML = data.ok
    ? '<div class="config-status ok">&#10003; Conexión exitosa con Gmail</div>'
    : `<div class="config-status no">&#10007; Error: ${escHtml(data.error)}</div>`;
}

/* ── ENVIAR EMAIL ── */
function abrirEmail(pid) {
  const p = allData.find(x=>x.id===pid);
  if (!p) return;
  emailProspectoId = pid;
  emailProspectoNombre = p.nombre;
  document.getElementById('e-para').value = p.email || '';
  document.getElementById('e-asunto').value = '';
  document.getElementById('e-cuerpo').value = '';
  document.getElementById('char-count').textContent = '0 car.';
  document.getElementById('email-send-status').innerHTML = '';
  document.getElementById('email-modal-sub').textContent = `Para: ${p.nombre}`;
  document.querySelectorAll('.plantilla-card').forEach(c=>c.classList.remove('selected'));
  document.getElementById('modal-email').classList.add('show');
}
function hideEmail() { document.getElementById('modal-email').classList.remove('show'); }

function seleccionarPlantilla(key) {
  const p = allData.find(x=>x.id===emailProspectoId) || {};
  const pt = plantillas[key];
  if (!pt) return;
  document.querySelectorAll('.plantilla-card').forEach(c=>c.classList.remove('selected'));
  document.getElementById('pt-'+key).classList.add('selected');
  const repl = s => s.replace(/\\{nombre\\}/g, p.nombre||'').replace(/\\{ciudad\\}/g, p.ciudad||'tu ciudad').replace(/\\{categoria\\}/g, p.categoria||'tu rubro');
  document.getElementById('e-asunto').value = repl(pt.asunto);
  document.getElementById('e-cuerpo').value = repl(pt.cuerpo);
  updateCharCount();
}

function updateCharCount() {
  const v = document.getElementById('e-cuerpo').value;
  document.getElementById('char-count').textContent = v.length + ' car.';
}

async function enviarEmail() {
  const para = document.getElementById('e-para').value.trim();
  const asunto = document.getElementById('e-asunto').value.trim();
  const cuerpo = document.getElementById('e-cuerpo').value.trim();
  if (!para || !asunto || !cuerpo) { showToast('Completa todos los campos', 'error'); return; }
  const btn = document.getElementById('btn-enviar');
  const st = document.getElementById('email-send-status');
  btn.disabled = true;
  btn.textContent = '⏳ Enviando...';
  st.innerHTML = '<span style="color:#c8a050">Conectando con Gmail...</span>';
  const plantillaSeleccionada = document.querySelector('.plantilla-card.selected')?.id?.replace('pt-','') || '';
  const data = await fetch('/api/enviar_email', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({
    prospecto_id: emailProspectoId, destinatario: para, asunto, cuerpo, plantilla: plantillaSeleccionada
  })}).then(r=>r.json());
  btn.disabled = false;
  btn.innerHTML = '&#9993; Enviar Email';
  if (data.ok) {
    st.innerHTML = '<span style="color:#4a8a2a">&#10003; Email enviado correctamente</span>';
    showToast('Email enviado a ' + para, 'gold');
    await loadData();
    setTimeout(hideEmail, 1800);
  } else {
    st.innerHTML = `<span style="color:#ef4444">&#10007; Error: ${escHtml(data.error)}</span>`;
    showToast('Error al enviar: ' + data.error, 'error');
  }
}

/* ── HISTORIAL EMAIL ── */
async function verHistorial(pid, nombre) {
  document.getElementById('hist-modal-sub').textContent = `Emails enviados a ${nombre}`;
  document.getElementById('hist-list').innerHTML = '<div class="hist-empty">Cargando...</div>';
  document.getElementById('modal-hist').classList.add('show');
  const data = await fetch(`/api/emails/${pid}`).then(r=>r.json());
  if (!data.length) {
    document.getElementById('hist-list').innerHTML = '<div class="hist-empty">&#128239; Ningún email enviado aún</div>';
    return;
  }
  document.getElementById('hist-list').innerHTML = data.map(e => `
    <div class="hist-item">
      <div class="hist-item-header">
        <div class="hist-asunto">${escHtml(e.asunto)}</div>
        <div class="hist-fecha">${escHtml(e.fecha_hora)}</div>
      </div>
      <div class="hist-destinatario">&#9993; ${escHtml(e.destinatario)}</div>
      ${e.plantilla ? `<div class="hist-plantilla">&#128203; Plantilla: ${escHtml(e.plantilla)}</div>` : ''}
    </div>`).join('');
}
function hideHist() { document.getElementById('modal-hist').classList.remove('show'); }

/* ── CIERRE MODALES ── */
['modal-nuevo','modal-import','modal-config-email','modal-email','modal-hist'].forEach(id=>{
  document.getElementById(id).addEventListener('click', function(e){ if(e.target===this) this.classList.remove('show'); });
});

loadData();
</script>
</body>
</html>
"""

# ═══════════════════════════════════════════
#  RUTAS FLASK
# ═══════════════════════════════════════════

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route("/api/prospectos")
def get_prospectos():
    conn = get_db()
    rows = conn.execute("SELECT * FROM prospectos ORDER BY id DESC").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/plantillas")
def get_plantillas():
    return jsonify(PLANTILLAS)

@app.route("/api/prospecto", methods=["POST"])
def crear_prospecto():
    d = request.json
    conn = get_db()
    conn.execute("""
        INSERT INTO prospectos (nombre, telefono, email, ciudad, categoria, tiene_web, estado_web, url_web, oportunidad, estado, notas, ultima_gestion)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
    """, (d.get("nombre"), d.get("telefono"), d.get("email"), d.get("ciudad"),
          d.get("categoria"), d.get("tiene_web"), d.get("estado_web"), d.get("url_web"),
          d.get("oportunidad"), d.get("estado", "Pendiente"),
          d.get("notas"), date.today().isoformat()))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/prospecto/<int:pid>/estado", methods=["POST"])
def cambiar_estado(pid):
    estado = request.json.get("estado")
    if estado not in ESTADOS:
        return jsonify({"ok": False, "error": "Estado inválido"}), 400
    fecha_cierre = date.today().isoformat() if estado == "Cerrado" else None
    conn = get_db()
    conn.execute("UPDATE prospectos SET estado=?, ultima_gestion=?, fecha_cierre=? WHERE id=?",
                 (estado, date.today().isoformat(), fecha_cierre, pid))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/prospecto/<int:pid>/web", methods=["POST"])
def actualizar_web(pid):
    d = request.json
    conn = get_db()
    conn.execute("UPDATE prospectos SET tiene_web=?, estado_web=? WHERE id=?",
                 (d.get("tiene_web"), d.get("estado_web"), pid))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/prospecto/<int:pid>/notas", methods=["POST"])
def guardar_notas(pid):
    conn = get_db()
    conn.execute("UPDATE prospectos SET notas=? WHERE id=?", (request.json.get("notas", ""), pid))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/prospecto/<int:pid>", methods=["DELETE"])
def eliminar_prospecto(pid):
    conn = get_db()
    conn.execute("DELETE FROM prospectos WHERE id=?", (pid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ── CONFIG EMAIL ──

def get_config(clave):
    conn = get_db()
    row = conn.execute("SELECT valor FROM config WHERE clave=?", (clave,)).fetchone()
    conn.close()
    return row["valor"] if row else None

def set_config(clave, valor):
    conn = get_db()
    conn.execute("INSERT INTO config(clave,valor) VALUES(?,?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                 (clave, valor))
    conn.commit()
    conn.close()

@app.route("/api/config/email")
def config_email_get():
    email = get_config("smtp_email") or ""
    nombre = get_config("smtp_nombre") or ""
    tiene_pass = bool(get_config("smtp_pass"))
    return jsonify({"email": email, "nombre": nombre, "pass_guardada": tiene_pass})

@app.route("/api/config/email", methods=["POST"])
def config_email_set():
    d = request.json
    if d.get("email"):
        set_config("smtp_email", d["email"])
    if d.get("pass"):
        set_config("smtp_pass", d["pass"])
    if d.get("nombre"):
        set_config("smtp_nombre", d["nombre"])
    return jsonify({"ok": True})

@app.route("/api/config/email/probar", methods=["POST"])
def config_email_probar():
    d = request.json
    email = d.get("email", "").strip()
    password = d.get("pass", "").strip()
    try:
        server = smtplib.SMTP("smtp.gmail.com", 587, timeout=10)
        server.ehlo()
        server.starttls()
        server.login(email, password)
        server.quit()
        return jsonify({"ok": True})
    except smtplib.SMTPAuthenticationError:
        return jsonify({"ok": False, "error": "Credenciales incorrectas. Verifica email y contraseña de aplicación."})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

# ── ENVIAR EMAIL ──

@app.route("/api/enviar_email", methods=["POST"])
def enviar_email():
    d = request.json
    smtp_email = get_config("smtp_email")
    smtp_pass = get_config("smtp_pass")
    smtp_nombre = get_config("smtp_nombre") or smtp_email

    if not smtp_email or not smtp_pass:
        return jsonify({"ok": False, "error": "Email no configurado. Ve a Configurar Email en el encabezado."})

    destinatario = d.get("destinatario", "").strip()
    asunto = d.get("asunto", "").strip()
    cuerpo = d.get("cuerpo", "").strip()
    prospecto_id = d.get("prospecto_id")
    plantilla = d.get("plantilla", "")

    if not destinatario or not asunto or not cuerpo:
        return jsonify({"ok": False, "error": "Faltan campos obligatorios."})

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = asunto
        msg["From"] = f"{smtp_nombre} <{smtp_email}>"
        msg["To"] = destinatario

        texto_plano = MIMEText(cuerpo, "plain", "utf-8")
        html_body = cuerpo.replace("\n", "<br>")
        texto_html = MIMEText(
            f"""<html><body style="font-family:Segoe UI,sans-serif;color:#1a1a1a;max-width:600px;margin:auto;padding:24px">
            <div style="border-left:4px solid #4a8a2a;padding-left:16px;margin-bottom:20px">
                <p style="color:#6b8a55;font-size:12px;margin:0">Mensaje de {smtp_nombre}</p>
            </div>
            {html_body}
            </body></html>""",
            "html", "utf-8"
        )
        msg.attach(texto_plano)
        msg.attach(texto_html)

        server = smtplib.SMTP("smtp.gmail.com", 587, timeout=15)
        server.ehlo()
        server.starttls()
        server.login(smtp_email, smtp_pass)
        server.sendmail(smtp_email, destinatario, msg.as_string())
        server.quit()

        fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = get_db()
        conn.execute("""
            INSERT INTO emails_enviados (prospecto_id, destinatario, asunto, cuerpo, plantilla, fecha_hora, estado)
            VALUES (?,?,?,?,?,?,?)
        """, (prospecto_id, destinatario, asunto, cuerpo, plantilla, fecha_hora, "enviado"))
        if prospecto_id:
            conn.execute("UPDATE prospectos SET ultima_gestion=? WHERE id=?",
                         (date.today().isoformat(), prospecto_id))
        conn.commit()
        conn.close()

        return jsonify({"ok": True})

    except smtplib.SMTPAuthenticationError:
        return jsonify({"ok": False, "error": "Error de autenticación Gmail. Verifica la contraseña de aplicación."})
    except smtplib.SMTPRecipientsRefused:
        return jsonify({"ok": False, "error": f"Email destinatario rechazado: {destinatario}"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/emails/<int:pid>")
def get_emails_prospecto(pid):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM emails_enviados WHERE prospecto_id=? ORDER BY id DESC", (pid,)
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/emails/stats")
def email_stats():
    mes = date.today().strftime("%Y-%m")
    conn = get_db()
    row = conn.execute(
        "SELECT COUNT(*) as total FROM emails_enviados WHERE fecha_hora LIKE ?", (mes + "%",)
    ).fetchone()
    conn.close()
    return jsonify({"mes": row["total"] if row else 0})

# ── LIMPIAR DUPLICADOS ──

def norm_tel(tel):
    return re.sub(r'\D', '', tel or '')

@app.route("/api/limpiar_duplicados", methods=["POST"])
def limpiar_duplicados():
    conn = get_db()
    rows = conn.execute("SELECT id, nombre, telefono FROM prospectos ORDER BY id ASC").fetchall()

    seen = {}       # (nombre_norm, tel_norm) -> id que se conserva
    to_delete = []  # ids duplicados

    for row in rows:
        nombre_norm = (row["nombre"] or "").strip().lower()
        tel_norm = norm_tel(row["telefono"])
        key = (nombre_norm, tel_norm)
        if key in seen:
            to_delete.append((row["id"], seen[key]))  # (dup_id, keep_id)
        else:
            seen[key] = row["id"]

    eliminados = 0
    for dup_id, keep_id in to_delete:
        # Reasignar emails del duplicado al registro que se conserva
        conn.execute("UPDATE emails_enviados SET prospecto_id=? WHERE prospecto_id=?", (keep_id, dup_id))
        conn.execute("DELETE FROM prospectos WHERE id=?", (dup_id,))
        eliminados += 1

    conn.commit()
    conn.close()
    return jsonify({"ok": True, "eliminados": eliminados})

# ── IMPORTAR EXCEL ──

@app.route("/api/importar", methods=["POST"])
def importar_excel():
    try:
        import pandas as pd
    except ImportError:
        return jsonify({"ok": False, "error": "pandas no instalado."})

    if "file" not in request.files:
        return jsonify({"ok": False, "error": "No se envió archivo"})

    file = request.files["file"]
    try:
        df = pd.read_excel(file, engine="openpyxl")
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

    col_map = {
        "nombre":     ["nombre", "empresa", "name", "razon_social", "negocio"],
        "telefono":   ["telefono", "teléfono", "tel", "phone", "celular", "fono"],
        "email":      ["email", "correo", "mail"],
        "ciudad":     ["ciudad", "city", "localidad", "comuna"],
        "categoria":  ["categoria", "categoría", "rubro", "sector", "tipo"],
        "tiene_web":  ["tiene_web", "tiene web", "web", "tiene_pagina", "pagina_web", "página web"],
        "estado_web": ["estado_web", "estado web", "estado_pagina", "calidad_web", "calidad web", "condicion_web"],
        "oportunidad":["oportunidad", "servicio", "producto"],
        "estado":     ["estado", "status"],
        "notas":      ["notas", "observaciones", "comentarios", "nota"],
    }

    def find_col(df, candidates):
        for c in candidates:
            if c in df.columns:
                return c
        return None

    mapped = {field: find_col(df, cands) for field, cands in col_map.items()}

    if not mapped["nombre"]:
        return jsonify({"ok": False, "error": "No se encontró columna de nombre/empresa"})

    conn = get_db()

    # Construir mapa de existentes: (nombre_norm, tel_norm) -> id
    existentes = {}
    for r in conn.execute("SELECT id, nombre, telefono FROM prospectos").fetchall():
        key = ((r["nombre"] or "").strip().lower(), norm_tel(r["telefono"]))
        existentes[key] = r["id"]

    insertados = 0
    actualizados = 0

    for _, row in df.iterrows():
        nombre = str(row[mapped["nombre"]]).strip() if mapped["nombre"] and pd.notna(row[mapped["nombre"]]) else ""
        if not nombre or nombre.lower() in ("nan", "none", ""):
            continue

        def get_val(field):
            c = mapped.get(field)
            if c and c in row.index and pd.notna(row[c]):
                return str(row[c]).strip()
            return None

        telefono  = get_val("telefono")
        email     = get_val("email")
        ciudad    = get_val("ciudad")
        categoria = get_val("categoria")
        notas     = get_val("notas")
        url_web   = get_val("url_web")

        estado = get_val("estado")
        estado = estado if estado in ESTADOS else "Pendiente"
        op = get_val("oportunidad")
        oportunidad = op if op in OPORTUNIDADES else None

        # Normalizar tiene_web
        tw_raw = (get_val("tiene_web") or "").lower().strip()
        tiene_web = ("Sí" if tw_raw in ("sí", "si", "yes", "1", "true", "s", "y")
                     else "No" if tw_raw in ("no", "0", "false", "n")
                     else get_val("tiene_web") or None)

        # Normalizar estado_web
        ew_raw = (get_val("estado_web") or "").strip()
        ew_map = {"sin web": "Sin web", "sinweb": "Sin web", "web mala": "Web mala",
                  "webmala": "Web mala", "mala": "Web mala", "web ok": "Web ok",
                  "webok": "Web ok", "ok": "Web ok", "buena": "Web ok"}
        estado_web = ew_map.get(ew_raw.lower(), ew_raw or None)

        key = (nombre.strip().lower(), norm_tel(telefono))

        if key in existentes:
            # ACTUALIZAR registro existente
            eid = existentes[key]
            conn.execute("""
                UPDATE prospectos SET
                    email=COALESCE(NULLIF(?,  ''), email),
                    ciudad=COALESCE(NULLIF(?, ''), ciudad),
                    categoria=COALESCE(NULLIF(?, ''), categoria),
                    tiene_web=COALESCE(NULLIF(?, ''), tiene_web),
                    estado_web=COALESCE(NULLIF(?, ''), estado_web),
                    url_web=COALESCE(NULLIF(?, ''), url_web),
                    oportunidad=COALESCE(NULLIF(?, ''), oportunidad),
                    notas=COALESCE(NULLIF(?, ''), notas)
                WHERE id=?
            """, (email, ciudad, categoria, tiene_web, estado_web,
                  url_web, oportunidad, notas, eid))
            actualizados += 1
        else:
            # INSERTAR nuevo registro
            conn.execute("""
                INSERT INTO prospectos
                    (nombre, telefono, email, ciudad, categoria, tiene_web, estado_web,
                     url_web, oportunidad, estado, notas, ultima_gestion)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (nombre, telefono, email, ciudad, categoria, tiene_web, estado_web,
                  url_web, oportunidad, estado, notas, date.today().isoformat()))
            existentes[key] = True   # marcar para no duplicar dentro del mismo archivo
            insertados += 1

    conn.commit()
    conn.close()
    return jsonify({"ok": True, "insertados": insertados, "actualizados": actualizados})


init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    print("\n  CRM Prospectos — con envío de emails")
    print(f"  Abrir en: http://localhost:{port}\n")
    app.run(debug=False, host="0.0.0.0", port=port)
