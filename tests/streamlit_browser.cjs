// Verificación y capturas reales de Streamlit con Playwright y Edge local.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const { chromium } = require(process.env.STAGE8_PLAYWRIGHT ||
  path.join(root, '.n8n-local', 'node_modules', 'playwright'));
const edge = process.env.STAGE8_EDGE;
const fixtures = path.join(root, 'data', 'raw', 'simulacion');
const output = path.join(root, 'reports', 'screenshots');
const endpoint = process.env.STAGE8_UI_URL;

async function main() {
  const browser = await chromium.launch({ ...(edge ? { executablePath: edge } : { channel: 'msedge' }), headless: true, args: ['--disable-background-networking', '--no-first-run'] });
  const page = await browser.newPage({ viewport: { width: 1536, height: 1050 }, deviceScaleFactor: 1, locale: 'es-CO' });
  page.setDefaultTimeout(15000);
  const exceptions = [];
  page.on('pageerror', error => exceptions.push(error.message));
  const heading = name => page.getByRole('heading', { name, exact: true });
  const button = name => page.getByRole('button', { name, exact: true });
  const text = value => page.getByText(value, { exact: true });
  const nav = async name => {
    await page.getByTestId('stSidebar').getByText(name, { exact: true }).click();
    await heading(name).waitFor();
  };
  const login = async token => {
    await heading('Acceso al portal').waitFor();
    await page.getByLabel('Token de acceso').fill(token);
    await button('Iniciar sesión').click();
    await heading('Panel ejecutivo').waitFor();
  };
  const logout = async () => {
    await button('Cerrar sesión').click();
    await heading('Acceso al portal').waitFor();
  };
  const attach = async (name, mime, bytes) => {
    await nav('Cargar factura');
    await page.locator('input[type=file]').setInputFiles({ name, mimeType: mime, buffer: bytes });
    await button('Cargar documento').click();
    await heading('Documentos y revisión').waitFor();
  };
  const open = async id => {
    const input = page.getByRole('spinbutton', { name: 'ID del documento para abrir', exact: true });
    await input.fill(String(id));
    await input.press('Enter');
    await heading('Documento #' + id).waitFor();
  };
  const screenshot = async (name, atTop = true) => {
    await page.evaluate(() => document.fonts.ready);
    await page.evaluate(async top => {
      if (top) document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }, atTop);
    await page.screenshot({ path: path.join(output, name), animations: 'disabled' });
  };

  try {
    await page.goto(endpoint, { waitUntil: 'domcontentloaded' });
    await heading('Acceso al portal').waitFor();
    await page.getByLabel('Token de acceso').fill('credencial-ficticia-invalida');
    await button('Iniciar sesión').click();
    await text('Se requiere una credencial activa.').waitFor();
    await login(process.env.STAGE8_OPERATOR);

    const pdf = fs.readFileSync(path.join(fixtures, 'pdf', 'doc-001.pdf'));
    await attach('doc-001.pdf', 'application/pdf', pdf);
    await heading('Documento #4').waitFor();
    await button('Extraer con Python').click();
    await text('Extracción lista. Revisa la propuesta y sus evidencias.').waitFor();
    await text('Evidencia de origen').click();
    await screenshot('02-revision-factura.png');
    await text('Evidencia de origen').evaluate(node => node.scrollIntoView({ block: 'start' }));
    await screenshot('05-evidencia-extraccion.png', false);
    await page.getByLabel('Observaciones', { exact: true }).fill('Factura ficticia cotejada por el operador.');
    await page.getByLabel('Evidencia de revisión').fill('Recepción completa cotejada con OC-SIM-00001.');
    await page.getByText('Confirmo que cotejé la recepción física y los datos de la factura.', { exact: true }).click();
    await button('Guardar versión revisada').click();
    await text('Versión 2 guardada. Los hallazgos se actualizaron.').waitFor();
    await text('FastAPI no indicó bloqueos ni advertencias en esta versión.').waitFor();

    await attach('copia-doc-001.pdf', 'application/pdf', pdf);
    await text('El archivo ya existe. Se abrió el documento original.').waitFor();
    await heading('Documento #4').waitFor();
    await attach('doc-098.xml', 'application/xml', fs.readFileSync(path.join(fixtures, 'xml', 'doc-098.xml')));
    await heading('Documento #5').waitFor();
    await button('Extraer con Python').click();
    await text('Extracción lista. Revisa la propuesta y sus evidencias.').waitFor();
    await page.getByText(/bloqueo\(s\)/).first().waitFor();
    await attach('roto.csv', 'text/csv', Buffer.from('nit,numero\nuno,dos,tres\n'));
    await heading('Documento #6').waitFor();
    await button('Extraer con Python').click();
    await text('No se completó la extracción. La captura manual sigue disponible.').waitFor();
    await attach('doc-006.csv', 'text/csv', fs.readFileSync(path.join(fixtures, 'csv', 'doc-006.csv')));
    await heading('Documento #7').waitFor();
    await button('Extraer con Python').click();
    await text('Extracción lista. Revisa la propuesta y sus evidencias.').waitFor();
    await logout();

    await login(process.env.STAGE8_APPROVER);
    await nav('Documentos y revisión');
    await open(5);
    await page.getByLabel('Motivo de la decisión').fill('La factura ficticia omite el vencimiento.');
    await page.getByText('Confirmo la decisión para esta versión exacta.', { exact: true }).click();
    await button('Confirmar decisión').click();
    await text('Decisión registrada por FastAPI.').waitFor();
    await page.getByText(/Estado: rechazado/).waitFor();

    await open(4);
    await button('Confirmar decisión').click();
    await text('Confirma la decisión y escribe un motivo si rechazas la propuesta.').waitFor();
    await page.getByText('Confirmo la decisión para esta versión exacta.', { exact: true }).click();
    await button('Confirmar decisión').click();
    await page.getByText(/Estado: aprobado/).waitFor();
    await page.getByText('Confirmo el registro de la factura, sus entradas y la cuenta por pagar.', { exact: true }).click();
    await button('Registrar compra').click();
    await text('Compra registrada. Factura #4 · cuenta #4.').waitFor();
    await page.reload({ waitUntil: 'domcontentloaded' });
    await login(process.env.STAGE8_APPROVER);
    await nav('Documentos y revisión');
    await open(4);
    await text('Factura registrada #4.').waitFor();
    assert.equal(await button('Registrar compra').count(), 0);

    await nav('Proveedores y productos');
    await page.getByRole('tab', { name: 'Productos' }).click();
    await page.getByRole('tab', { name: 'Facturas registradas' }).click();
    const invoiceInput = page.getByRole('spinbutton', { name: 'ID de factura registrada' });
    await invoiceInput.fill('4');
    await invoiceInput.press('Enter');
    await page.getByTestId('stDataFrame').last().waitFor();

    await nav('Auditoría');
    const auditInput = page.getByRole('spinbutton', { name: 'Documento para auditar' });
    await auditInput.fill('4');
    await auditInput.press('Enter');
    await page.getByTestId('stDataFrame').waitFor();
    await logout();

    await login(process.env.STAGE8_READER);
    assert.equal(await page.getByTestId('stSidebar').getByText('Documentos y revisión', { exact: true }).count(), 0);
    await text('Cuentas próximas').waitFor();
    await page.getByTestId('stVegaLiteChart').first().waitFor();
    await screenshot('01-panel-ejecutivo.png');

    await nav('Inventario');
    await page.getByTestId('stDataFrame').first().waitFor();
    await text('Mostrar solo existencias bajas').click();
    const threshold = page.getByRole('spinbutton', { name: 'Umbral de existencias' });
    await threshold.fill('15');
    await threshold.press('Enter');
    await page.getByRole('tab', { name: 'Movimientos' }).click();
    await page.getByLabel('Filtrar movimientos por SKU').fill('FER-001');
    await page.getByLabel('Filtrar movimientos por SKU').press('Enter');
    await page.getByTestId('stDataFrame').last().waitFor();

    await nav('Cuentas por pagar');
    await page.getByTestId('stDataFrame').waitFor();
    await screenshot('03-cuentas-por-pagar.png');
    await text('Próximos 7 días').click();
    await text('Importe de la página').waitFor();

    await nav('Integraciones');
    await heading('MCP').waitFor();
    await text('Endpoint de preparación verificado. No se ejecutó un webhook.').waitFor();
    await page.getByText(/herramientas y lectura REST verificada/).waitFor();
    await screenshot('04-integraciones.png');
    assert.equal(await page.getByTestId('stException').count(), 0);
    assert.deepEqual(exceptions, []);
    console.log('Navegador: acceso, carga PDF/CSV/XML, extracción, evidencia, corrección, confirmación, decisión, registro, recarga, catálogos, inventario, cartera, auditoría e integraciones verificados.');
    console.log('Capturas reales: 5.');
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
