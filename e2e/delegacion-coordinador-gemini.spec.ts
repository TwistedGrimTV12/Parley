// Delegado: Gemini no puede coordinar (integra leyendo archivos y va en modo plan sin herramientas).
// La interfaz lo explica y no envía; al poner a Codex primero, la ronda sale.
import { test, expect } from './servidor-aislado';
import { clicChip, abrirQuien } from './ayudas';

test('Delegado con Gemini primero se bloquea y se recupera al poner a Codex primero', async ({ page, servidor }) => {
  const envios: string[] = [];
  page.on('request', r => { if (r.method() === 'POST' && new URL(r.url()).pathname === '/mensaje') envios.push(r.url()); });
  await page.goto(`${servidor.url}/?chat=1`);
  await clicChip(page, 'gemini'); await clicChip(page, 'codex');
  await abrirQuien(page);
  await page.locator('#modo').selectOption('delegado');
  await page.locator('#texto').fill('Repartid.');
  await page.locator('#enviar').click();
  await expect(page.locator('#toasts')).toContainText('Gemini no puede coordinar');
  await expect(page.locator('#texto')).toHaveValue('Repartid.');   // no se envió ni se perdió lo escrito
  expect(envios).toHaveLength(0);

  // Quitar y volver a poner a Gemini lo manda al final: Codex coordina.
  await clicChip(page, 'gemini'); await clicChip(page, 'gemini');
  await page.locator('#enviar').click();
  await expect.poll(() => envios.length, { timeout: 10_000 }).toBe(1);
});
