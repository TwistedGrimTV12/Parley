import { test, expect } from './servidor-aislado';
import { abrirHistorial, clicChip } from './ayudas';

test.use({ launchOptions: { args: ['--disable-gpu'] } });

test.describe('#bl-recientes sincronizado con historial y chat activo', () => {
  test('actualiza activo, renombrado, borrado, nuevo chat y mensaje recién enviado', async ({
    page,
    servidor,
  }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.route('**/ronda', (r) => r.fulfill({ json: { ok: true } }));
    await page.route('**/ronda/eventos*', (r) =>
      r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }),
    );
    await page.goto(`${servidor.url}/?chat=1`);

    const recientes = page.locator('#bl-recientes .bl-item-conv');
    await expect(recientes).toHaveCount(3);

    // Abrir un chat desde el historial debe marcarlo activo en #bl-recientes.
    await abrirHistorial(page);
    await page.locator('.hist-fila', { hasText: 'Plan de migración' }).locator('.hist-info').click();
    await expect(page.locator('#bl-recientes .bl-item-conv.activo')).toHaveText('Plan de migración');

    // Renombrarlo desde el historial debe actualizar #bl-recientes al instante.
    const filaPlan = page.locator('.hist-fila', { hasText: 'Plan de migración' });
    await filaPlan.locator('.hist-renombrar').click();
    const campoNombre = page.locator('.hist-renombrando');
    await campoNombre.fill('Plan actualizado');
    await campoNombre.press('Enter');
    await expect(page.locator('#bl-recientes .bl-item-conv.activo')).toHaveText('Plan actualizado');

    // Borrar otro chat desde el historial debe quitarlo de #bl-recientes al instante.
    await page.evaluate(() => { window.confirm = () => true; });
    await page.locator('.hist-fila', { hasText: 'Notas sueltas' }).locator('.hist-borrar').click();
    await expect(recientes).toHaveCount(2);
    await expect(page.locator('#bl-recientes')).not.toContainText('Notas sueltas');

    await page.locator('#cerrar-historial').click();

    // «Nuevo» limpia el estado activo en #bl-recientes sin esperar timers.
    await page.locator('#bl-nuevo').click();
    await expect(page.locator('#bl-recientes .bl-item-conv.activo')).toHaveCount(0);

    // Enviar el primer mensaje crea la conversación y la muestra arriba y activa en #bl-recientes.
    await clicChip(page, 'claude');
    await page.keyboard.press('Escape');
    await page.locator('#texto').fill('Primer mensaje del chat nuevo');
    await page.locator('#enviar').click();

    await expect(recientes).toHaveCount(3);
    await expect(recientes.first()).toContainText('Primer mensaje del chat nuevo');
    await expect(recientes.first()).toHaveClass(/\bactivo\b/);
  });

  test('marca la conversación activa tras recargar aunque /conversaciones responda antes que /reanudar', async ({
    page,
    servidor,
  }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`${servidor.url}/?chat=1`);
    await page.evaluate(() => sessionStorage.setItem('conv', '1700000000003'));

    await page.route('**/reanudar', async (route) => {
      await new Promise((r) => setTimeout(r, 350));
      await route.continue();
    });

    await page.reload();
    await expect(page.locator('#bl-recientes .bl-item-conv.activo')).toHaveText('Plan de migración');
  });
});

test.describe('Menú "/": IAs activas, foco y borrador', () => {
  test('muestra solo acciones de IAs activas y oculta «Responden los tres» con dos activas', async ({
    page,
    servidor,
  }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.route('**/estado', async (route) => {
      const d = await (await route.fetch()).json();
      d.ias = d.ias.map((ia: { id: string }) => ({ ...ia, disponible: ['gemini', 'codex'].includes(ia.id) }));
      d.claude = false;
      d.gemini = true;
      d.codex = true;
      d.deepseek = false;
      d.aistudio = false;
      await route.fulfill({ json: d });
    });

    await page.goto(`${servidor.url}/?chat=1`);
    await expect(page.locator('#subtitulo')).toHaveText('Tú + Gemini + Codex');

    await page.locator('#texto').fill('/');
    await expect(page.locator('#paleta')).toBeVisible();
    await expect(page.locator('#paleta .opcion', { hasText: 'Responde solo Gemini' })).toBeVisible();
    await expect(page.locator('#paleta .opcion', { hasText: 'Responde solo Codex' })).toBeVisible();
    await expect(page.locator('#paleta .opcion', { hasText: 'Responde solo Claude' })).toHaveCount(0);
    await expect(page.locator('#paleta .opcion', { hasText: 'Responden los dos' })).toHaveCount(0);
    await expect(page.locator('#paleta .opcion', { hasText: 'Responden los tres' })).toHaveCount(0);
  });

  test('no roba el foco al abrir Historial desde "/", guarda el borrador y ignora Ctrl+/', async ({
    page,
    servidor,
  }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`${servidor.url}/?chat=1`);

    // Elegir «Reanudar conversación» desde la paleta debe dejar el foco en #hist-buscar y limpiar el borrador.
    await page.locator('#texto').fill('/reanudar');
    const opReanudar = page.locator('#paleta .opcion', { hasText: 'Reanudar conversación' });
    await expect(opReanudar).toBeVisible();
    await opReanudar.click();

    await expect(page.locator('#panel-historial')).toBeVisible();
    await expect(page.locator('#hist-buscar')).toBeFocused();
    await expect(page.locator('#texto')).toHaveValue('');
    expect(await page.evaluate(() => sessionStorage.getItem('borrador'))).toBeNull();

    await page.locator('#cerrar-historial').click();

    // Insertar una skill desde la paleta debe guardar el borrador en sessionStorage.
    await page.locator('#texto').fill('/');
    const primeraSkill = page.locator('#paleta .opcion').first();
    await expect(primeraSkill).toBeVisible();
    const nombreSkill = (await primeraSkill.locator('.nombre').textContent())!.trim();
    await primeraSkill.click();

    await expect(page.locator('#texto')).toHaveValue(`/${nombreSkill} `);
    expect(await page.evaluate(() => sessionStorage.getItem('borrador'))).toBe(`/${nombreSkill} `);

    // Ctrl+/ fuera del cuadro de texto no debe abrir la paleta ni escribir "/".
    await page.locator('#texto').fill('');
    await page.locator('#bl-nuevo').focus();
    await page.keyboard.press('Control+/');
    await expect(page.locator('#paleta')).toBeHidden();
    await expect(page.locator('#texto')).toHaveValue('');
  });
});
