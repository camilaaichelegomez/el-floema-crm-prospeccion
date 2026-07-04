# El Floema — CRM & Prospección

Conjunto de scripts en Python/Node para prospección comercial, gestión de contactos y envío de mensajes de venta, usados para el desarrollo de negocio de El Floema y Global Factory.

## Qué incluye

- **`crm_prospectos.py`** — App Flask con dashboard web (SQLite o PostgreSQL) para gestionar prospectos: plantillas de contacto, seguimiento de estado, envío de emails.
- **`migrate_to_postgres.py`** — Migra los datos del CRM de SQLite (`crm.db`) a PostgreSQL (Railway).
- **`actualizar_facebook.py`** — Enriquece la base de empresas con URL y estado de Facebook, y calcula oportunidad de venta.
- **`actualizar_contactados.py`** — Marca en la base de datos qué empresas ya fueron contactadas.
- **`buscar_emails_agtech.py`** — Busca emails de empresas AgTech vía Google Search y scraping de sitios web, con checkpoint de progreso.
- **`buscar_urls.py`** / **`clasificar_empresas.py`** — Búsqueda y clasificación automática de empresas prospecto.
- **`buscar_productos.py`** — Cliente de la API de afiliados de AliExpress para encontrar productos ganadores.
- **`enviar_whatsapp.py`** / **`enviar_whatsapp.js`** — Envío de mensajes de prospección por WhatsApp Web (pywhatkit / whatsapp-web.js).
- **`railway.json`** / **`Procfile`** — Configuración de despliegue en Railway (gunicorn).

## Variables de entorno requeridas

- `GOOGLE_API_KEY` — Google Places / Custom Search API.
- `DATABASE_URL` — cadena de conexión PostgreSQL (si se usa Railway en vez de SQLite).
- Credenciales de email (SMTP) para el envío de correos desde el CRM.

Ninguna credencial va incluida en este repositorio; deben configurarse como variables de entorno locales o en el panel de Railway.

## Uso

Cada script es independiente y se ejecuta con `python nombre_script.py`. Revisa el docstring al inicio de cada archivo para conocer sus argumentos y requisitos específicos.
