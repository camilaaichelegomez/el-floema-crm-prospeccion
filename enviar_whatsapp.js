/**
 * enviar_whatsapp.js
 * Envía mensajes de prospección via WhatsApp Web (whatsapp-web.js).
 * Lee prospectos_los_lagos.xlsx, filtra todos los que tienen "SIN WEB"
 * y envía el mensaje de Global Factory.
 *
 * Uso:
 *   node enviar_whatsapp.js
 *
 * Primera vez: escanea el QR que aparece en la terminal.
 * Siguientes veces: la sesión se restaura sola desde .wwebjs_auth/
 */

const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const XLSX = require('xlsx');
const fs = require('fs');
const path = require('path');

// ---------------------------------------------------------------------------
// Configuración
// ---------------------------------------------------------------------------

const EXCEL_PATH = path.join(__dirname, 'prospectos_los_lagos.xlsx');
const REGISTRO_PATH = path.join(__dirname, 'enviados.txt');
const ESPERA_ENTRE_MENSAJES_MS = 45_000; // 45 segundos

const MENSAJE_TEMPLATE = (nombre) =>
  `Hola! 👋 Soy Camila de Global Factory.\n\n` +
  `Vi que ${nombre} aún no tiene página web — hoy la mayoría de los clientes busca en Google antes de visitar o llamar, y si no apareces, eligen a la competencia 📱\n\n` +
  `Podemos tenerla lista en solo 5 días, con diseño personalizado y opción de pago único o mensual.\n\n` +
  `Puedes ver nuestro trabajo aquí 👉 https://globalfactory.cl/portafolio/\n\n` +
  `¿Les gustaría que les contemos más? 😊`;

// ---------------------------------------------------------------------------
// Utilidades
// ---------------------------------------------------------------------------

/** Convierte número chileno al chatId de WhatsApp: "56XXXXXXXXX@c.us" */
function formatearChatId(tel) {
  if (!tel || String(tel).trim() === '') return null;
  const digitos = String(tel).replace(/\D/g, '');
  // Móvil chileno: 9 dígitos comenzando en 9
  if (digitos.length === 9 && digitos.startsWith('9')) {
    return `56${digitos}@c.us`;
  }
  // Ya tiene prefijo 56 (11 dígitos)
  if (digitos.length === 11 && digitos.startsWith('56')) {
    return `${digitos}@c.us`;
  }
  return null;
}

/** Lee el Excel y devuelve todos los prospectos con "Sin web". */
function leerProspectos() {
  const workbook = XLSX.readFile(EXCEL_PATH);
  const sheet = workbook.Sheets[workbook.SheetNames[0]];
  const rows = XLSX.utils.sheet_to_json(sheet);

  // La columna de teléfono puede tener tilde (Teléfono) — buscarla por posición
  const colTelefono = Object.keys(rows[0])[1];

  return rows
    .filter((r) => r['Estado Web'] === 'SIN WEB')
    .map((r) => ({
      nombre: String(r['Nombre']).trim(),
      telefonoRaw: r[colTelefono],
      chatId: formatearChatId(r[colTelefono]),
    }));
}

/** Registra un envío exitoso en enviados.txt */
function registrarEnvio(nombre, chatId) {
  const hora = new Date().toLocaleString('es-CL', { hour12: false });
  const linea = `${hora} | ${nombre} | +${chatId.replace('@c.us', '')}\n`;
  fs.appendFileSync(REGISTRO_PATH, linea, 'utf8');
  console.log(`  → Registrado en enviados.txt`);
}

/** Pausa N milisegundos mostrando cuenta regresiva cada 5 segundos. */
function esperar(ms) {
  return new Promise((resolve) => {
    let restante = ms / 1000;
    const intervalo = setInterval(() => {
      restante -= 5;
      if (restante > 0) process.stdout.write(`\r  Esperando ${restante}s...   `);
    }, 5_000);
    setTimeout(() => {
      clearInterval(intervalo);
      process.stdout.write('\r                              \r');
      resolve();
    }, ms);
  });
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

async function main() {
  // 1. Cargar prospectos
  let prospectos;
  try {
    prospectos = leerProspectos();
  } catch (err) {
    console.error(`✗ Error leyendo ${EXCEL_PATH}:`, err.message);
    process.exit(1);
  }

  if (prospectos.length === 0) {
    console.log("No se encontraron prospectos con 'Sin web'.");
    process.exit(0);
  }

  console.log('\n' + '='.repeat(55));
  console.log('  Global Factory — WhatsApp Prospección');
  console.log('='.repeat(55));
  console.log(`\nProspectos con "Sin web": ${prospectos.length} en total.`);
  prospectos.forEach((p) => {
    const estado = p.chatId ? `+${p.chatId.replace('@c.us', '')}` : '⚠ sin número válido';
    console.log(`  • ${p.nombre} — ${estado}`);
  });
  console.log();

  // 2. Inicializar cliente WhatsApp
  const client = new Client({
    authStrategy: new LocalAuth({ dataPath: '.wwebjs_auth' }),
    puppeteer: {
      headless: true,
      protocolTimeout: 60000,
      args: [
        '--no-sandbox',
        '--disable-setuid-sandbox',
        '--disable-dev-shm-usage',
        '--disable-gpu',
      ],
    },
  });

  client.on('qr', (qr) => {
    console.log('Escanea este QR con tu celular para iniciar sesión:\n');
    qrcode.generate(qr, { small: true });
    console.log('\nEsperando escaneo...');
  });

  client.on('authenticated', () => {
    console.log('✓ Autenticado. Cargando WhatsApp...');
  });

  client.on('auth_failure', (msg) => {
    console.error('✗ Fallo de autenticación:', msg);
    process.exit(1);
  });

  let reconectando = false;
  client.on('disconnected', (reason) => {
    console.warn(`\n⚠ Cliente desconectado (${reason}). Reconectando en 10s...`);
    if (reconectando) return;
    reconectando = true;
    setTimeout(async () => {
      try {
        await client.initialize();
        reconectando = false;
        console.log('✓ Reconectado.');
      } catch (err) {
        console.error('✗ Reconexión fallida:', err.message);
        process.exit(1);
      }
    }, 10_000);
  });

  // Esperar a que el cliente esté listo antes de enviar
  await new Promise((resolve, reject) => {
    client.once('ready', resolve);
    client.once('auth_failure', reject);
    client.initialize();
  });

  console.log('✓ WhatsApp Web listo.\n');

  // 3. Enviar mensajes
  let enviados = 0;

  for (let i = 0; i < prospectos.length; i++) {
    const { nombre, chatId } = prospectos[i];

    console.log(`[${i + 1}/${prospectos.length}] ${nombre}`);

    if (!chatId) {
      console.log(`  ⚠ Número inválido o vacío — omitiendo.\n`);
      continue;
    }

    console.log(`  Número: +${chatId.replace('@c.us', '')}`);

    try {
      // Verificar que el número existe en WhatsApp
      const registrado = await client.isRegisteredUser(chatId);
      if (!registrado) {
        console.log(`  ⚠ Número no registrado en WhatsApp — omitiendo.\n`);
        continue;
      }

      await client.sendMessage(chatId, MENSAJE_TEMPLATE(nombre));
      console.log('  ✓ Mensaje enviado.');
      registrarEnvio(nombre, chatId);
      enviados++;
    } catch (err) {
      console.log(`  ✗ Error al enviar: ${err.message}`);
    }

    // Esperar entre mensajes (salvo el último)
    if (i < prospectos.length - 1) {
      console.log(`  Pausa de ${ESPERA_ENTRE_MENSAJES_MS / 1000}s antes del siguiente...`);
      await esperar(ESPERA_ENTRE_MENSAJES_MS);
    }
  }

  // 4. Resumen
  console.log('\n' + '='.repeat(40));
  console.log(`Envío completado: ${enviados}/${prospectos.length} mensajes enviados.`);
  console.log(`Registro guardado en: enviados.txt`);
  console.log('='.repeat(40));

  await client.destroy();
  process.exit(0);
}

main().catch((err) => {
  console.error('✗ Error inesperado:', err);
  process.exit(1);
});
