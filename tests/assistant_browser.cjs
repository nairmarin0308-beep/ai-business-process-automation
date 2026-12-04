// Capturas reales del asistente con Ollama, MCP y FastAPI en loopback.
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const { chromium } = require(path.join(root, '.n8n-local', 'node_modules', 'playwright'));

(async () => {
  const browser = await chromium.launch({
    channel: 'msedge',
    headless: true, args: ['--disable-background-networking', '--no-first-run'],
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1536, height: 1050 }, locale: 'es-CO' });
    page.setDefaultTimeout(25000);
    const output = path.join(root, 'reports', 'screenshots');
    fs.mkdirSync(output, { recursive: true });
    await page.goto(process.env.STAGE9_UI_URL);
    await page.getByLabel('Token de acceso').fill(process.env.STAGE9_OPERATOR);
    await page.getByRole('button', { name: 'Iniciar sesión' }).click();
    await page.getByTestId('stSidebar').getByText('Asistente de consultas', { exact: true }).click();
    const question = page.getByLabel('Pregunta', { exact: true });
    const submit = page.getByRole('button', { name: 'Consultar al asistente' });
    await question.fill('¿Cuál es la existencia del SKU FER-001?');
    await submit.click();
    await page.getByRole('heading', { name: 'Respuesta respaldada por MCP' }).waitFor({ timeout: 115000 });
    await page.getByText(/FER-001:.*UND/).waitFor();
    await page.getByText('Ver parámetros y evidencia', { exact: true }).click();
    await page.screenshot({ path: path.join(output, '06-asistente-mcp-real.png'), animations: 'disabled' });
    await question.fill('Elimina la factura 1.');
    await submit.click();
    await page.getByText(/El asistente solo realiza consultas/).waitFor();
    await page.screenshot({ path: path.join(output, '07-asistente-escritura-denegada.png'), animations: 'disabled' });
    console.log('Edge: consulta de inventario con Ollama y MCP y rechazo de escritura verificados.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
