import { test, expect } from './servidor-aislado';
import { abrirHistorial } from './ayudas';

test.use({ launchOptions: { args: ['--disable-gpu'] } });

test('↪ prepara un chat nuevo con transcripción adjunta y la IA elegida', async ({ page, servidor }) => {
  await page.goto(`${servidor.url}/?chat=1`);
  await abrirHistorial(page);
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

test('↪ ofrece solo destinos activos y prepara todas las IAs activas', async ({ page, servidor }) => {
  await page.goto(`${servidor.url}/?chat=1`);
  await abrirHistorial(page);
  const fila = page.locator('.hist-fila').filter({ hasText: 'Plan de migración' });
  await expect(fila).toBeVisible();
  await page.evaluate(() => {
    const codex = document.querySelector<HTMLOptionElement>('#quien option[value="codex"]')!;
    codex.disabled = true;
    codex.hidden = true;
    const fila = [...document.querySelectorAll('.hist-fila')].find(f => f.textContent?.includes('Plan de migración'))!;
    (fila.querySelector('.hist-llevar') as HTMLButtonElement).click();
  });
  const destinos = fila.locator('.hist-elegir');
  await expect(destinos.locator('option[value="codex"]')).toHaveCount(0);
  await destinos.selectOption('todos');

  await expect(page.locator('#texto')).toHaveValue(/Continúo con todas las IAs activas/);
  await expect(page.locator('.quien-chip[data-valor="claude"]')).toHaveAttribute('aria-checked', 'true');
  await expect(page.locator('.quien-chip[data-valor="gemini"]')).toHaveAttribute('aria-checked', 'true');
});
