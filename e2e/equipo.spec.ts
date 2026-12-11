import { test, expect, Page } from './servidor-aislado';
import { abrirQuien, clicChip, nuevoChat } from './ayudas';

// Interruptores de «Quién responde»: cada IA se enciende y se queda encendida hasta que se vuelve a pulsar.
async function mockearEstado(page: Page, { codex = true } = {}) {
  await page.route('**/cuotas*', (r) =>
    r.fulfill({ json: { claude: { ok: false, error: 'mock' }, gemini: { ok: false, error: 'mock' }, actualizado: 0 } }),
  );
  await page.route('**/actualizacion*', (r) => r.fulfill({ json: { actual: '1.0.0', hay_nueva: false } }));
  await page.route('**/diagnostico*', (r) => r.fulfill({ json: { todo_esencial_ok: true } }));
  await page.route('**/modelos*', (r) => r.fulfill({ json: { claude: [], gemini: [], codex: [], deepseek: [] } }));
  await page.route('**/estado*', (r) =>
    r.fulfill({
      json: {
        claude: true, gemini: true, codex, deepseek: false,
        config: { acceso_pc: false, sin_permisos: false },
        respondiendo: false,
        uso: {
          claude: { tokens: 0, turnos: 0, coste: 0, cinco_h: null, siete_d: null },
          gemini: { tokens: 0, turnos: 0, tope: 2_000_000 },
          codex: { tokens: 0, turnos: 0 },
          deepseek: { tokens: 0, turnos: 0, coste: 0 },
        },
      },
    }),
  );
}

const chip = (page: Page, ia: string) => page.locator(`.quien-chip[data-valor="${ia}"]`);

test.use({ launchOptions: { args: ['--disable-gpu'] } });

test.describe('Elegir quién trabaja en la ronda', () => {
  test('el teclado conserva el foco al cambiar una IA', async ({ page, servidor }) => {
    await mockearEstado(page);
    await page.goto(`${servidor.url}/?chat=1`);
    await expect(chip(page, 'gemini')).toHaveAttribute('aria-checked', 'false');
    await abrirQuien(page);
    await chip(page, 'gemini').focus();
    await page.keyboard.press('Space');
    await expect(chip(page, 'gemini')).toHaveAttribute('aria-checked', 'true');
    await expect(chip(page, 'gemini')).toBeFocused();
    await page.keyboard.press('Space');
    await expect(chip(page, 'gemini')).toHaveAttribute('aria-checked', 'false');
  });

  test('con una sola IA conversar pide ampliar el equipo sin llamar a otras', async ({ page, servidor }) => {
    await mockearEstado(page);
    const rondas: unknown[] = [];
    await page.route('**/ronda', r => { rondas.push(r.request().postData()); return r.fulfill({ json: { ok: true } }); });
    await page.route('**/ronda/eventos*', r => r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }));
    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'claude');
    await abrirQuien(page);
    await page.locator('#debatir').click();
    await expect(page.locator('#toasts')).toContainText('Elige al menos dos IAs');
    expect(rondas).toEqual([]);
  });

  test('la selección guardada no repite participantes', async ({ page, servidor }) => {
    await mockearEstado(page);
    await page.addInitScript(() => localStorage.setItem('parley-equipo', '["codex","claude","codex"]'));
    await page.goto(`${servidor.url}/?chat=1`);
    await expect(page.locator('#equipo-resumen')).toHaveText('Trabajan juntas: Codex + Claude.');
  });

  test('la tarjeta cabe en escritorio y pantalla estrecha', async ({ page, servidor }, info) => {
    await mockearEstado(page);
    await page.goto(`${servidor.url}/?chat=1`);
    await abrirQuien(page);
    await page.locator('#modo').selectOption('revisar');
    for (const [ancho, alto] of [[1440, 1000], [390, 844]]) {
      await page.setViewportSize({ width: ancho, height: alto });
      await expect(page.locator('#equipo-resumen')).toBeVisible();
      await page.screenshot({ path: info.outputPath(`equipo-${ancho}.png`), fullPage: true });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }
  });

  test('cada botón se enciende y se apaga, y la ronda sale con esas IAs en orden de pulsación', async ({ page, servidor }) => {
    await mockearEstado(page);
    const rondas: { ias: string[]; modo: string }[] = [];
    await page.route('**/mensaje', (r) => r.fulfill({ json: { conv: 'conv-equipo' } }));
    await page.route('**/ronda', async (r) => {
      rondas.push(JSON.parse(r.request().postData() || '{}'));
      await r.fulfill({ json: { ok: true } });
    });
    await page.route('**/ronda/eventos*', (r) =>
      r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin","motivo":"fin"}\n' }),
    );
    await page.goto(`${servidor.url}/?chat=1`);

    for (const ia of ['claude', 'gemini', 'codex']) await expect(chip(page, ia)).toHaveAttribute('aria-checked', 'false');
    await expect(page.locator('#quien')).toHaveValue('');

    await clicChip(page, 'claude');
    await clicChip(page, 'codex');                                    // Claude + Codex
    await expect(page.locator('#quien')).toHaveValue('seleccion');
    await expect(page.locator('#equipo-resumen')).toHaveText('Trabajan juntas: Claude + Codex.');

    await clicChip(page, 'claude');                                   // se quita Claude…
    await clicChip(page, 'gemini');                                   // …y entra Gemini detrás de Codex
    await expect(page.locator('#quien')).toHaveValue('seleccion');
    await expect(chip(page, 'codex').locator('.orden')).toHaveText('1');
    await expect(chip(page, 'gemini').locator('.orden')).toHaveText('2');

    await page.locator('#texto').fill('Avanzad con el orquestador');
    await page.locator('#enviar').click();
    await expect.poll(() => rondas.length).toBe(1);
    expect(rondas[0].ias).toEqual(['codex', 'gemini']);
  });

  test('en un inicio limpio ninguna IA está seleccionada y enviar avisa sin mandar la ronda', async ({ page, servidor }) => {
    await mockearEstado(page);
    const mensajes: unknown[] = [];
    const rondas: unknown[] = [];
    await page.route('**/mensaje', r => { mensajes.push(r.request().postData()); return r.fulfill({ json: { conv: 'conv-nunca' } }); });
    await page.route('**/ronda', r => { rondas.push(r.request().postData()); return r.fulfill({ json: { ok: true } }); });

    await page.goto(`${servidor.url}/?chat=1`);
    for (const ia of ['claude', 'gemini', 'codex']) await expect(chip(page, ia)).toHaveAttribute('aria-checked', 'false');
    await expect(page.locator('#quien')).toHaveValue('');
    await expect(page.locator('#equipo-resumen')).toHaveText('Elige al menos una IA para responder.');

    await page.locator('#texto').fill('Hola sin equipo');
    await page.locator('#enviar').click();
    await expect(page.locator('#toasts')).toContainText('Elige al menos una IA antes de enviar.');
    await expect(page.locator('#texto')).toHaveValue('Hola sin equipo');
    expect(mensajes).toEqual([]);
    expect(rondas).toEqual([]);
  });

  test('lo elegido se recuerda al recargar, se puede desmarcar todo y un chat nuevo vuelve a quedar vacío', async ({ page, servidor }) => {
    await mockearEstado(page);
    await page.goto(`${servidor.url}/?chat=1`);

    await clicChip(page, 'claude');
    await clicChip(page, 'codex');                                    // Claude + Codex
    await page.reload();
    await expect(chip(page, 'claude')).toHaveAttribute('aria-checked', 'true');
    await expect(chip(page, 'codex')).toHaveAttribute('aria-checked', 'true');
    await expect(chip(page, 'gemini')).toHaveAttribute('aria-checked', 'false');

    await clicChip(page, 'claude');
    await clicChip(page, 'codex');                                    // se pueden desmarcar todas
    await expect(chip(page, 'claude')).toHaveAttribute('aria-checked', 'false');
    await expect(chip(page, 'codex')).toHaveAttribute('aria-checked', 'false');
    await expect(page.locator('#quien')).toHaveValue('');

    await clicChip(page, 'claude');
    await expect(chip(page, 'claude')).toHaveAttribute('aria-checked', 'true');
    await nuevoChat(page);                             // chat nuevo vuelve a quedar vacío
    await expect(chip(page, 'claude')).toHaveAttribute('aria-checked', 'false');
    await expect(page.locator('#quien')).toHaveValue('');
    expect(await page.evaluate(() => localStorage.getItem('parley-equipo'))).toBeNull();
  });

  test('el resumen dice quién ejecuta y quién revisa según el modo', async ({ page, servidor }) => {
    await mockearEstado(page);
    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'claude');
    await clicChip(page, 'codex');                                    // Claude + Codex
    await abrirQuien(page);
    await page.locator('#modo').selectOption('revisar');
    await expect(page.locator('#equipo-resumen')).toHaveText('Claude ejecuta · Codex revisa.');
    await abrirQuien(page);
    await page.locator('#modo').selectOption('consejo');
    await expect(page.locator('#equipo-resumen')).toHaveText('Claude opina · Codex resume.');
  });

  test('si Codex no está instalado no aparece su botón y lo guardado no lo exige', async ({ page, servidor }) => {
    await mockearEstado(page, { codex: false });
    await page.addInitScript(() => localStorage.setItem('parley-equipo', JSON.stringify(['codex', 'claude'])));
    await page.goto(`${servidor.url}/?chat=1`);
    await expect(chip(page, 'codex')).toHaveCount(0);
    await expect(chip(page, 'claude')).toHaveAttribute('aria-checked', 'true');
    await expect(page.locator('#quien')).toHaveValue('claude');
  });
});

test('conversar conserva Ejecutar y revisar en la petición', async ({ page, servidor }) => {
  await mockearEstado(page);
  const rondas: { modo: string }[] = [];
  await page.route('**/mensaje', r => r.fulfill({ json: { conv: 'conv-equipo' } }));
  await page.route('**/ronda', r => {
    rondas.push(JSON.parse(r.request().postData() || '{}'));
    return r.fulfill({ json: { ok: true } });
  });
  await page.route('**/ronda/eventos*', r => r.fulfill({
    contentType: 'application/x-ndjson', body: '{"t":"ronda_fin","motivo":"fin"}\n',
  }));
  await page.goto(`${servidor.url}/?chat=1`);
  await clicChip(page, 'claude');
  await clicChip(page, 'gemini');
  await abrirQuien(page);
    await page.locator('#modo').selectOption('revisar');
  await page.locator('#texto').fill('Revisad este cambio');
  await page.locator('#enviar').click();
  await expect(page.locator('#enviar')).toBeEnabled();
  await abrirQuien(page);
    await page.locator('#debatir').click();
  await expect.poll(() => rondas.length).toBe(2);
  expect(rondas.map(r => r.modo)).toEqual(['revisar', 'revisar']);
});

test('una sexta IA se registra, responde y conserva su identidad al recargar', async ({ page, servidor }) => {
  await page.goto(`${servidor.url}/?chat=1`);
  await page.locator('#bl-ajustes').click();
  await page.locator('#agregar-ia').click();
  const editor = page.locator('#editor-ia');
  await editor.getByLabel('Nombre').fill('Contador local');
  await editor.getByLabel('Comando', { exact: true }).fill('wc -c');
  await editor.getByLabel('Entrada del mensaje').selectOption('stdin');
  await editor.getByRole('button', { name: 'Probar comando' }).click();
  await expect(editor.locator('output')).toHaveText(/^\s*\d+\s*$/);
  await editor.screenshot({ path: test.info().outputPath('editor-ia.png') });
  await editor.getByRole('button', { name: 'Guardar' }).click();
  const fila = page.locator('.aj-ia-item').filter({ hasText: 'Contador local' });
  await expect(fila).toBeVisible();
  await page.locator('#cerrar-ajustes').click();
  await abrirQuien(page);
  await page.locator('.quien-chip').filter({ hasText: 'Contador local' }).click();
  await page.locator('#texto').fill('Cuenta el mensaje');
  await page.locator('#enviar').click();
  const respuesta = page.locator('.msg[data-ia^="p-"]');
  await expect(respuesta.locator('.autor')).toHaveText('Contador local');
  await expect(respuesta.locator('.duracion')).toBeVisible();
  await page.reload();
  await expect(respuesta.locator('.ia-mono')).toHaveText('C');
  await expect(page.locator('#quien-pastilla-txt')).toContainText('Contador local');
  await page.locator('#bl-ajustes').click();
  await fila.getByRole('button', { name: 'Editar' }).click();
  await editor.getByLabel('Nombre').fill('Recuento');
  await editor.getByRole('button', { name: 'Guardar' }).click();
  const editada = page.locator('.aj-ia-item').filter({ hasText: 'Recuento' });
  await editada.getByRole('button', { name: 'Desactivar' }).click();
  await expect(editada.getByRole('button', { name: 'Activar', exact: true })).toBeVisible();
  await expect(page.locator('.quien-chip').filter({ hasText: 'Recuento' })).toHaveCount(0);
  await editada.getByRole('button', { name: 'Activar', exact: true }).click();
  await expect(page.locator('.quien-chip').filter({ hasText: 'Recuento' })).toHaveCount(1);
  await editada.getByRole('button', { name: 'Quitar' }).click();
  await page.locator('#quitar-ia').getByRole('button', { name: 'Quitar' }).click();
  await expect(editada).toHaveCount(0);
  await page.reload();
  await expect(page.locator('.msg .autor', { hasText: 'Contador local' })).toBeVisible();
  await expect(page.locator('.msg .ia-mono-neutra')).toHaveText('C');
});
