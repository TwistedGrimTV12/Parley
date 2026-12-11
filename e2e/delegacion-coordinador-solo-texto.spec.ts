// Delegado: AI Studio y DeepSeek no pueden coordinar (integran leyendo archivos y no tienen herramientas).
// La interfaz lo explica y no envía; al poner a Codex primero, la ronda sale.
import { test, expect } from './servidor-aislado';
import { clicChip, abrirQuien } from './ayudas';

test('Delegado con AI Studio primero se bloquea y se recupera al poner a Codex primero', async ({ page, servidor }) => {
  const envios: string[] = [];
  page.on('request', r => { if (r.method() === 'POST' && new URL(r.url()).pathname === '/mensaje') envios.push(r.url()); });
  // El servidor aislado no tiene claves de API: se marca AI Studio como disponible para que salga su chip.
  await page.route('**/estado*', async r => {
    const res = await r.fetch();
    const d = await res.json();
    d.aistudio = true;
    for (const ia of d.ias ?? []) if (ia.id === 'aistudio') { ia.activa = true; ia.disponible = true; }
    r.fulfill({ response: res, json: d });
  });
  await page.goto(`${servidor.url}/?chat=1`);
  await clicChip(page, 'aistudio'); await clicChip(page, 'codex'); await clicChip(page, 'claude');
  await abrirQuien(page);
  await page.locator('#modo').selectOption('delegado');
  await page.locator('#texto').fill('Repartid.');
  await page.locator('#enviar').click();
  await expect(page.locator('#toasts')).toContainText('solo texto no pueden coordinar');
  await expect(page.locator('#texto')).toHaveValue('Repartid.');
  expect(envios).toHaveLength(0);

  // Quitar a AI Studio deja a Codex primero (coordina) y a Claude de ayudante.
  await clicChip(page, 'aistudio');
  await page.locator('#enviar').click();
  await expect.poll(() => envios.length, { timeout: 10_000 }).toBe(1);
});
