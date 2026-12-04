import { test, expect } from './servidor-aislado';

test.use({ launchOptions: { args: ['--disable-gpu'] } });

test('↪ prepara un chat nuevo con transcripción adjunta y la IA elegida', async ({ page, servidor }) => {
  await page.goto(`${servidor.url}/?chat=1`);
  await page.locator('#historial-btn').click();
  const fila = page.locator('.hist-fila').filter({ hasText: 'Plan de migración' });
  await fila.locator('.hist-llevar').click();
  await fila.locator('.hist-elegir').selectOption('gemini');

  await expect(page.locator('#panel-historial')).toBeHidden();
  await expect(page.locator('#texto')).toHaveValue(/Plan de migración/);
  await expect(page.locator('#previas .archivo-nombre')).toContainText('contexto_');
  await expect(page.locator('.quien-chip[data-valor="gemini"]')).toHaveAttribute('aria-checked', 'true');
  await expect(page.locator('.quien-chip[data-valor="claude"]')).toHaveAttribute('aria-checked', 'false');
  expect(await page.evaluate(() => sessionStorage.getItem('conv'))).toBeNull();
});
