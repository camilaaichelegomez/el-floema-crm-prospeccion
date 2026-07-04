"""
enviar_whatsapp.py
Envía mensajes de prospección via pywhatkit (WhatsApp Web).
Filtra los primeros 3 registros "Sin web" de prospectos_los_rios.xlsx
y envía el mensaje de Global Factory.

Uso:
    python enviar_whatsapp.py

Requisitos:
    - WhatsApp Web abierto y con sesión activa en el navegador predeterminado.
    - Si no hay sesión, el navegador pedirá escanear el QR la primera vez.
"""

import re
import time
from datetime import datetime

import pandas as pd
import pywhatkit

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

EXCEL_PATH = "prospectos_los_rios.xlsx"
REGISTRO_PATH = "enviados.txt"
LIMITE_PRUEBA = 3
ESPERA_ENTRE_MENSAJES = 30  # segundos entre cada envío

# Tiempo que pywhatkit espera a que cargue WhatsApp Web antes de enviar
WAIT_TIME = 20  # segundos (aumentar a 25-30 si la conexión es lenta)

MENSAJE_TEMPLATE = (
    "Hola, soy Camila de Global Factory. Los encontré en Google Maps — "
    "{nombre} tiene buena reputación, pero sin página web muchos clientes "
    "potenciales siguen buscando y terminan eligiendo a otro. Hoy tener web "
    "no es un lujo, es lo básico para ser tomado en serio. Podemos tenerla "
    "lista en 5 días desde $29.000/mes con todo incluido. ¿Les cuento más? 😊"
)

# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def formatear_telefono(tel) -> str | None:
    """Convierte número chileno al formato pywhatkit: '+56XXXXXXXXX'."""
    if pd.isna(tel) or str(tel).strip() == "":
        return None
    digitos = re.sub(r"\D", "", str(tel))
    # Móvil chileno: 9 dígitos comenzando en 9  → agregar +56
    if len(digitos) == 9 and digitos.startswith("9"):
        return "+56" + digitos
    # Ya tiene prefijo 56 (11 dígitos)
    if len(digitos) == 11 and digitos.startswith("56"):
        return "+" + digitos
    return None


def registrar_envio(nombre: str, telefono: str):
    hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(REGISTRO_PATH, "a", encoding="utf-8") as f:
        f.write(f"{hora} | {nombre} | {telefono}\n")
    print(f"  → Registrado en {REGISTRO_PATH}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    # 1. Cargar prospectos
    df = pd.read_excel(EXCEL_PATH)
    col_telefono = df.columns[1]  # "Teléfono" — índice fijo, resistente a encoding

    prospectos = (
        df[df["Estado Web"] == "Sin web"]
        .head(LIMITE_PRUEBA)
        [["Nombre", col_telefono]]
        .reset_index(drop=True)
    )

    if prospectos.empty:
        print("No se encontraron prospectos con 'Sin web'.")
        return

    print("=" * 55)
    print("  ENVÍO DE PRUEBA — Global Factory WhatsApp Prospección")
    print("=" * 55)
    print(f"\nProspectos seleccionados ({LIMITE_PRUEBA} primeros con Sin web):")
    for _, row in prospectos.iterrows():
        tel = formatear_telefono(row[col_telefono])
        estado = tel if tel else "⚠ sin número"
        print(f"  • {row['Nombre']} — {estado}")

    print(
        f"\nIMPORTANTE: Asegúrate de que WhatsApp Web esté abierto\n"
        f"y con sesión activa en tu navegador antes de continuar.\n"
        f"(Si no hay sesión, se abrirá solo para escanear el QR)\n"
    )
    input("Presiona Enter cuando estés lista para empezar...")
    print()

    # 2. Enviar mensajes
    enviados = 0
    total = len(prospectos)

    for i, row in prospectos.iterrows():
        nombre = str(row["Nombre"]).strip()
        telefono = formatear_telefono(row[col_telefono])

        print(f"[{i + 1}/{total}] {nombre}")

        if not telefono:
            print(f"  ⚠ Número inválido o vacío: {row[col_telefono]!r} — omitiendo.\n")
            continue

        print(f"  Número : {telefono}")
        mensaje = MENSAJE_TEMPLATE.format(nombre=nombre)

        try:
            pywhatkit.sendwhatmsg_instantly(
                phone_no=telefono,
                message=mensaje,
                wait_time=WAIT_TIME,
                tab_close=True,   # cierra la pestaña después de enviar
                close_time=4,     # segundos antes de cerrar la pestaña
            )
            print("  ✓ Mensaje enviado.")
            registrar_envio(nombre, telefono)
            enviados += 1

        except Exception as e:
            print(f"  ✗ Error: {e}")

        # Esperar entre mensajes (salvo el último)
        if i < total - 1:
            print(f"  Esperando {ESPERA_ENTRE_MENSAJES}s antes del siguiente...\n")
            time.sleep(ESPERA_ENTRE_MENSAJES)

    # 3. Resumen
    print("\n" + "=" * 40)
    print(f"Prueba completada: {enviados}/{total} mensajes enviados.")
    print(f"Registro guardado en: {REGISTRO_PATH}")
    print("=" * 40)


if __name__ == "__main__":
    main()
