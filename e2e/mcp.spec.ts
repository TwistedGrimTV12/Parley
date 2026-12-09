import { test, expect } from './servidor-aislado';
import { abrirAjustes } from './ayudas';

test('MCP conserva ausentes, cancela cambios y guarda la selección', async ({ page, servidor }) => {
  await page.route('**/estado', async r => {
    const respuesta = await r.fetch();
    const d = await respuesta.json();
    d.config.mcp_permitidos = ['ausente'];
    await r.fulfill({ json: d });
  });
  await page.route('**/mcps', r => r.fulfill({ json: {
    servidores: [{ nombre: 'stitch', clis: ['claude'], transporte: 'http' }], bwrap: false,
  } }));
  await page.addInitScript(() => document.addEventListener('parley:config', (e: any) => {
    if (e.detail.mcp_permitidos) document.documentElement.dataset.mcpListo = 'si';
  }));
  await page.goto(`${servidor.url}/?chat=1`);
  await expect(page.locator('html')).toHaveAttribute('data-mcp-listo', 'si');
  await abrirAjustes(page);
  await expect(page.locator('#mcp-estado')).toContainText('Sin bwrap');
  const ausente = page.getByLabel('ausente — No disponible', { exact: false });
  const stitch = page.getByLabel('stitch — claude', { exact: false });
  await expect(ausente).toBeChecked();
  await page.locator('#mcp-lista label').filter({ hasText: 'stitch' }).click();
  await page.locator('#cerrar-ajustes').click();
  await abrirAjustes(page);
  await expect(stitch).not.toBeChecked();
  await page.locator('#mcp-lista label').filter({ hasText: 'stitch' }).click();
  await page.locator('#mcp-lista label').filter({ hasText: 'ausente' }).click();
  await page.route('**/config', async r => {
    const d = r.request().postDataJSON();
    expect(d.mcp_permitidos).toEqual(['stitch']);
    await r.fulfill({ json: d });
  });
  const enviado = page.waitForRequest(r => r.url().endsWith('/config') && r.method() === 'POST');
  await page.locator('#guardar-ajustes').click();
  expect((await enviado).postDataJSON().mcp_permitidos).toEqual(['stitch']);
  // Tras guardar se llama a /estado; esperar a que acabe para no cerrar el servidor con la petición en curso.
  await expect(page.locator('#guardar-ajustes')).toContainText('Guardado');
});

test('MCP no sobrescribe configuración si el listado falla', async ({ page, servidor }) => {
  await page.route('**/mcps', r => r.fulfill({ json: {} }));
  await page.goto(`${servidor.url}/?chat=1`);
  await abrirAjustes(page);
  await expect(page.locator('#mcp-estado')).toContainText('se conserva');
  await page.route('**/config', r => r.fulfill({ json: r.request().postDataJSON() }));
  const enviado = page.waitForRequest(r => r.url().endsWith('/config') && r.method() === 'POST');
  await page.locator('#guardar-ajustes').click();
  expect((await enviado).postDataJSON()).not.toHaveProperty('mcp_permitidos');
  await expect(page.locator('#guardar-ajustes')).toContainText('Guardado');
});
