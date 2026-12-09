import fs from 'node:fs';
import { test, expect } from './servidor-aislado';
import { abrirHistorial } from './ayudas';

test.use({ launchOptions: { args: ['--disable-gpu'] } });

test('exportar todas permite cancelar y descarga Markdown y JSON', async ({ page, servidor }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${servidor.url}/?chat=1`);
  await abrirHistorial(page);
  await expect(page.locator('.hist-fila')).toHaveCount(3);

  let descargas = 0;
  page.on('download', () => { descargas += 1; });

  // Cancelación limpia con Escape
  await page.locator('#hist-exportar-todas').click();
  const selector = page.locator('#hist-exportar-todas-formato');
  await expect(selector).toBeVisible();
  await selector.press('Escape');
  await expect(page.locator('#hist-exportar-todas')).toBeVisible();
  await expect(selector).toHaveCount(0);
  expect(descargas).toBe(0);

  // Descarga Markdown
  await page.locator('#hist-exportar-todas').click();
  await expect(selector).toBeVisible();
  const [descargaMd] = await Promise.all([
    page.waitForEvent('download'),
    selector.selectOption('md'),
  ]);
  expect(descargaMd.suggestedFilename()).toMatch(/^parley-conversaciones-\d{8}\.md$/);
  const rutaMd = await descargaMd.path();
  expect(rutaMd).toBeTruthy();
  const contenidoMd = fs.readFileSync(rutaMd!, 'utf-8');
  expect(contenidoMd).toContain('Plan de migración');
  expect(contenidoMd).toContain('Empezamos por la barra lateral de conversaciones.');
  expect(contenidoMd).toContain('Prueba de XSS en título');
  expect(contenidoMd).toContain('Apuntes varios del día');
  expect(contenidoMd).toContain('---');
  await expect(page.locator('#toasts')).toContainText('Exportadas 3 conversaciones.');

  // Descarga JSON
  await page.locator('#hist-exportar-todas').click();
  await expect(selector).toBeVisible();
  const [descargaJson] = await Promise.all([
    page.waitForEvent('download'),
    selector.selectOption('json'),
  ]);
  expect(descargaJson.suggestedFilename()).toMatch(/^parley-conversaciones-\d{8}\.json$/);
  const rutaJson = await descargaJson.path();
  expect(rutaJson).toBeTruthy();
  const datosJson = JSON.parse(fs.readFileSync(rutaJson!, 'utf-8'));
  expect(datosJson).toHaveLength(3);
  const titulos = datosJson.map((c: { titulo: string }) => c.titulo);
  expect(titulos).toContain('Plan de migración');
  expect(titulos).toContain('Notas sueltas (alpha.*)');

  // Capturas en escritorio oscuro y claro
  for (const tema of ['oscuro', 'claro']) {
    await page.evaluate(t => document.documentElement.setAttribute('data-tema', t), tema);
    await page.screenshot({ animations: 'disabled', path: `test-results/exportar-todas-${tema}.png` });
  }

  // Captura móvil con selector abierto
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('#hist-exportar-todas').click();
  await expect(selector).toBeVisible();
  await page.screenshot({ animations: 'disabled', path: 'test-results/exportar-todas-movil.png' });
});
