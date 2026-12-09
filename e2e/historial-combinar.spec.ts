import { test, expect } from './servidor-aislado';
import { abrirHistorial } from './ayudas';
test.use({ launchOptions: { args: ['--disable-gpu'] } });
test('combinar conserva fuentes y el lateral permite seguir escribiendo', async ({ page, servidor }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${servidor.url}/?chat=1`);
  await abrirHistorial(page);
  await expect(page.locator('.hist-fila')).toHaveCount(3);
  await expect(page.locator('#panel-historial')).toHaveAttribute('role', 'complementary');
  await page.locator('.hist-seleccionar').nth(0).check();
  await page.locator('.hist-seleccionar').nth(2).check();
  await page.locator('#hist-combinar').click();
  await expect(page.locator('.hist-fila')).toHaveCount(4);
  await expect(page.locator('#chat')).toContainText('Plan de migración');
  await expect(page.locator('#chat')).toContainText('Apuntes varios');
  await page.locator('#texto').fill('Podemos continuar');
  for (const tema of ['oscuro', 'claro']) {
    await page.evaluate(t => document.documentElement.setAttribute('data-tema', t), tema);
    await page.screenshot({ animations: 'disabled', path: `test-results/historial-${tema}.png` });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('#panel-historial')).toHaveAttribute('aria-modal', 'true');
  await page.screenshot({ animations: 'disabled', path: 'test-results/historial-movil.png' });
  await page.locator('.hist-info').first().click();
  await expect(page.locator('#panel-historial')).toBeHidden();
});
