import { test, expect } from './servidor-aislado';
import { clicChip, abrirHistorial } from './ayudas';
test.use({ launchOptions: { args: ['--disable-gpu'] } });

async function abrir(page, titulo = 'Plan de migración') {
  await abrirHistorial(page);
  await page.locator('.hist-info', { hasText: titulo }).click();
  if (page.viewportSize()!.width >= 1000) await page.locator('#cerrar-historial').click();
  else await expect(page.locator('#panel-historial')).toBeHidden();
}

test('regenerar sustituye la última respuesta', async ({ page, servidor }) => {
  let peticion;
  await page.route('**/ronda', async r => {
    peticion = r.request().postDataJSON();
    await r.fulfill({ json: { ok: true } });
  });
  await page.route('**/ronda/eventos*', r => r.fulfill({
    contentType: 'application/x-ndjson',
    body: [
      { t: 'turno', ia: 'claude', n: 0, de: 1, rol: '' },
      { t: 'texto', v: 'Respuesta regenerada de prueba.' },
      { t: 'fin', texto: 'Respuesta regenerada de prueba.', real: true },
      { t: 'ronda_fin' },
    ].map(e => JSON.stringify(e)).join('\n') + '\n',
  }));
  await page.goto(`${servidor.url}/?chat=1`);
  await abrir(page);
  await page.getByRole('button', { name: '↻ Regenerar (puede consumir cuota)' }).click();
  await expect(page.locator('#chat')).toContainText('Respuesta regenerada de prueba.');
  await expect(page.locator('#chat')).not.toContainText('Empezamos por la barra lateral');
  await expect(page.locator('.msg.Claude')).toHaveCount(1);
  await page.screenshot({ path: 'test-results/regenerar-respuesta.png' });
  expect(peticion).toMatchObject({ conv: '1700000000003', ias: ['claude'], reintentar: true, regenerar: true });
});

test('skills del chat persisten al enviar y recargar sin pasar a otro chat', async ({ page, servidor }) => {
  await page.route('**/ronda', r => r.fulfill({ json: { ok: true } }));
  await page.route('**/ronda/eventos*', r => r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${servidor.url}/?chat=1`);
  await abrir(page);
  const skill = await page.evaluate(async () => {
    const token = document.querySelector('meta[name="chat-token"]')!.getAttribute('content')!;
    return (await (await fetch('/skills', { headers: { 'X-Chat-Token': token } })).json()).skills[0].nombre;
  });
  await page.locator('#skills-pastilla').click();
  await expect(page.locator('#skills-popover')).toBeVisible();
  await page.locator('#skills-buscar').fill(skill);
  await page.locator(`#skills-lista .skill-fila[data-nombre="${skill}"]`).click();
  const chip = page.locator('#skills-fijas-barra .propia');
  await expect(chip).toContainText(skill);
  await expect(page.locator('#skills-pastilla-txt')).toHaveText('Skills (1)');
  await expect(page.locator('#skills-conteo')).toHaveText('1 de 8');
  await page.keyboard.press('Escape');
  await expect(page.locator('#skills-popover')).toBeHidden();
  await clicChip(page, 'claude');
  await page.locator('#texto').fill('Continuar con la skill fijada');
  const ronda = page.waitForResponse(r => r.url().endsWith('/ronda'));
  await page.locator('#enviar').click();
  await ronda;
  await expect(page.locator('#chat')).toContainText('Continuar con la skill fijada');
  await expect(page.locator('#texto')).toHaveValue('');
  await expect(page.locator('#enviar')).toBeEnabled();
  await expect(page.locator('#skills-pastilla-txt')).toHaveText('Skills (1)');
  await page.reload();
  await expect(page.locator('#skills-pastilla-txt')).toHaveText('Skills (1)');
  await page.locator('#skills-pastilla').click();
  await expect(page.locator('#skills-popover')).toBeVisible();
  await expect(chip).toContainText(skill);
  for (const tema of ['oscuro', 'claro']) {
    await page.evaluate(t => document.documentElement.dataset.tema = t, tema);
    await page.screenshot({ path: `test-results/skills-chat-${tema}.png` });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('#skills-popover')).toBeInViewport();
  await page.screenshot({ path: 'test-results/skills-chat-movil.png' });
  await page.keyboard.press('Escape');
  await abrir(page, 'Notas sueltas');
  await expect(chip).toHaveCount(0);
  await expect(page.locator('#skills-pastilla-txt')).toHaveText('Skills');
  await abrir(page);
  await expect(page.locator('#skills-pastilla-txt')).toHaveText('Skills (1)');
  await page.locator('#skills-pastilla').click();
  await expect(chip).toContainText(skill);
  await chip.click();
  await expect(chip).toHaveCount(0);
  await expect(page.locator('#skills-pastilla-txt')).toHaveText('Skills');
  await page.reload();
  await expect(chip).toHaveCount(0);
  await expect(page.locator('#skills-pastilla-txt')).toHaveText('Skills');
});
