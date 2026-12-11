import { test, expect, Page } from './servidor-aislado';
import { abrirAjustes, clicChip } from './ayudas';

const MODELOS_PRUEBA = {
  claude: [
    { id: 'default', nombre: 'Por defecto', desc: 'El recomendado de tu cuenta', niveles: ['low', 'medium', 'high', 'xhigh', 'max'] },
  ],
  gemini: [
    { id: 'gemini-3-high', nombre: 'Gemini 3', desc: 'Gemini 3 (High)' },
  ],
  codex: [
    {
      id: 'gpt-5.3-codex',
      nombre: 'GPT-5.3 Codex',
      desc: 'Especializado en código',
      niveles: ['low', 'medium', 'high', 'xhigh'],
    },
    {
      id: 'gpt-5.4',
      nombre: 'GPT-5.4',
      desc: 'Modelo general de última generación',
      niveles: ['low', 'medium', 'high', 'xhigh', 'max'],
    },
  ],
  deepseek: [],
};

function configBase(extra: Record<string, unknown> = {}) {
  return {
    claude_modelo: '',
    claude_esfuerzo: '',
    gemini_modelo: '',
    codex_modelo: '',
    codex_esfuerzo: '',
    claude_puede_editar: true,
    gemini_puede_editar: true,
    codex_puede_editar: true,
    deepseek_modelo: '',
    deepseek_esfuerzo: '',
    acceso_pc: false,
    sin_permisos: false,
    ...extra,
  };
}

async function mockearBase(
  page: Page,
  {
    codexDisponible = true,
    deepseekDisponible = false,
    config = configBase(),
    usoCodex = { tokens: 0, turnos: 0 },
  }: {
    codexDisponible?: boolean;
    deepseekDisponible?: boolean;
    config?: Record<string, unknown>;
    usoCodex?: { tokens: number; turnos: number };
  } = {},
) {
  let configActual = { ...config };

  await page.route('**/cuotas*', (r) =>
    r.fulfill({ json: { claude: { ok: false, error: 'mock' }, gemini: { ok: false, error: 'mock' }, actualizado: 0 } }),
  );
  await page.route('**/actualizacion*', (r) =>
    r.fulfill({ json: { actual: '1.0.0', hay_nueva: false } }),
  );
  await page.route('**/diagnostico*', (r) =>
    r.fulfill({ json: { todo_esencial_ok: true } }),
  );
  await page.route('**/modelos*', (r) =>
    r.fulfill({ json: MODELOS_PRUEBA }),
  );
  await page.route('**/estado*', async (r) => {
    const estado = await (await r.fetch()).json();
    const disponibles = ['claude', 'gemini', ...(codexDisponible ? ['codex'] : []), ...(deepseekDisponible ? ['deepseek'] : [])];
    return r.fulfill({
      json: {
        claude: true,
        gemini: true,
        ias: estado.ias.map((ia: { id: string }) => ({ ...ia, disponible: disponibles.includes(ia.id) })),
        codex: codexDisponible,
        deepseek: deepseekDisponible,
        config: configActual,
        respondiendo: false,
        uso: {
          claude: { tokens: 0, turnos: 0, coste: 0, cinco_h: null, siete_d: null },
          gemini: { tokens: 0, turnos: 0, tope: 2_000_000 },
          codex: usoCodex,
          deepseek: { tokens: 0, turnos: 0, coste: 0 },
        },
      },
    });
  });
  await page.route('**/config', async (r) => {
    const cuerpo = JSON.parse(r.request().postData() || '{}');
    configActual = { ...configActual, ...cuerpo };
    await r.fulfill({ json: configActual });
  });

  return { obtenerConfig: () => configActual };
}

test.describe('Integración de Codex en Parley', () => {
  test('muestra controles activos de Codex cuando el CLI está disponible', async ({ page, servidor }) => {
    await mockearBase(page, { codexDisponible: true });
    await page.goto(`${servidor.url}/?chat=1`);

    await expect(page.locator('#estado')).toContainText('Codex ✔');
    await expect(page.locator('#subtitulo')).toHaveText('Tú + Claude + Gemini + Codex');

    const quien = page.locator('#quien');
    await expect(quien).toHaveValue('');
    await expect(quien.locator('option[value="todos"]')).toHaveText('Responden los tres');
    await expect(quien.locator('option[value="codex"]')).toBeEnabled();

    await clicChip(page, 'codex');
    await page.keyboard.press('Escape');
    const btnRapido = page.locator('.modelo-rapido[data-ia="codex"]');
    await expect(btnRapido).toBeVisible();
    await expect(btnRapido).not.toHaveClass(/inactivo/);
    await expect(page.locator('#mr-codex')).toHaveText('Codex · por defecto');
    await expect(page.locator('#uso-codex')).not.toHaveAttribute('hidden', /.*/);

    await btnRapido.click();
    await expect(page.locator('#modelo-popover')).toBeVisible();
    await page.locator('#modelo-popover .mp-mas').click();
    await expect(page.locator('#panel-ajustes')).toBeVisible();
    await expect(page.locator('#codex-sin-bin')).toBeHidden();
  });

  test('el popover de modelo guarda al momento el modelo y el esfuerzo de Codex', async ({ page, servidor }) => {
    const enviados: Record<string, unknown>[] = [];
    await mockearBase(page, { codexDisponible: true });
    await page.route('**/config', async (r) => {
      const cuerpo = JSON.parse(r.request().postData() || '{}');
      enviados.push(cuerpo);
      await r.fulfill({ json: configBase(Object.assign({}, ...enviados)) });
    });
    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'codex');
    await page.keyboard.press('Escape');

    const pastilla = page.locator('.modelo-rapido[data-ia="codex"]');
    await pastilla.click();
    const pop = page.locator('#modelo-popover');
    await expect(pop).toBeVisible();
    await expect(pastilla).toHaveAttribute('aria-expanded', 'true');
    await expect(pop).toContainText('Modelo de Codex');
    const opciones = pop.locator('.mp-opcion');
    await expect(opciones).toHaveCount(3);
    await expect(opciones.first()).toHaveClass(/activa/);

    await opciones.filter({ hasText: 'GPT-5.4' }).click();
    await expect.poll(() => enviados.length).toBe(1);
    expect(enviados[0]).toEqual({ codex_modelo: 'gpt-5.4' });
    await expect(pop.locator('.mp-opcion.activa')).toContainText('GPT-5.4');
    await expect(pop.locator('.mp-segmentos button')).toHaveCount(6);

    await pop.locator('.mp-segmentos button[data-nivel="high"]').click();
    await expect.poll(() => enviados.length).toBe(2);
    expect(enviados[1]).toEqual({ codex_esfuerzo: 'high' });
    await expect(page.locator('#mr-codex')).toHaveText('Codex · GPT-5.4 · alto');
    await expect(page.locator('#panel-ajustes')).toBeHidden();

    await page.keyboard.press('Escape');
    await expect(pop).toBeHidden();
    await expect(pastilla).toBeFocused();
    await expect(pastilla).toHaveAttribute('aria-expanded', 'false');
  });

  test('oculta Codex del selector y avisa si el CLI no está instalado', async ({ page, servidor }) => {
    await mockearBase(page, { codexDisponible: false });
    await page.goto(`${servidor.url}/?chat=1`);

    await expect(page.locator('#estado')).toContainText('Codex ✘');
    await expect(page.locator('#subtitulo')).toHaveText('Tú + Claude + Gemini');

    const quien = page.locator('#quien');
    await expect(quien).toHaveValue('');
    await expect(quien.locator('option[value="codex"]')).toBeDisabled();
    await expect(quien.locator('option[value="todos"]')).toBeDisabled();

    const btnRapido = page.locator('.modelo-rapido[data-ia="codex"]');
    await expect(btnRapido).toHaveClass(/inactivo/);
    await expect(btnRapido).toBeHidden();
    await expect(page.locator('#mr-codex')).toHaveText('Codex · sin instalar');
    await expect(page.locator('#uso-codex')).toHaveAttribute('hidden', '');

    await abrirAjustes(page);
    await expect(page.locator('#codex-sin-bin')).toBeVisible();
  });

  test('permite elegir modelo, esfuerzo, modelo manual y permiso de edición de Codex en Ajustes', async ({
    page,
    servidor,
  }) => {
    const enviados: Record<string, unknown>[] = [];
    await mockearBase(page, { codexDisponible: true });
    await page.route('**/config', async (r) => {
      const cuerpo = JSON.parse(r.request().postData() || '{}');
      enviados.push(cuerpo);
      await r.fulfill({ json: configBase(cuerpo) });
    });

    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'codex');
    await page.keyboard.press('Escape');
    await page.locator('#mr-codex').click();
    await page.locator('#modelo-popover .mp-mas').click();

    const tarjetas = page.locator('#codex-tarjetas .tarjeta');
    await expect(tarjetas).toHaveCount(3);
    await expect(tarjetas.nth(1)).toContainText('GPT-5.3 Codex');
    await expect(tarjetas.nth(2)).toContainText('GPT-5.4');

    // Al seleccionar GPT-5.4, ofrece niveles hasta Máximo (5 niveles + Automático = 6 botones)
    await tarjetas.nth(2).click();
    const esfuerzos = page.locator('#codex-esfuerzo button');
    await expect(esfuerzos).toHaveCount(6);
    await esfuerzos.filter({ hasText: 'Muy alto' }).click();

    await expect(page.locator('#aj-resumen')).toContainText('Codex GPT-5.4 · muy alto');

    // Desactivar permiso de edición de Codex y guardar (el input está oculto visualmente dentro de label.interruptor)
    const chkEditar = page.locator('#codex_puede_editar');
    await expect(chkEditar).toBeChecked();
    await page.locator('label.interruptor:has(#codex_puede_editar)').click();
    await expect(chkEditar).not.toBeChecked();

    await page.locator('#guardar-ajustes').click();
    await expect.poll(() => enviados.length).toBe(1);
    expect(enviados[0]).toMatchObject({
      codex_modelo: 'gpt-5.4',
      codex_esfuerzo: 'xhigh',
      codex_puede_editar: false,
    });
    await expect(page.locator('#mr-codex')).toHaveText('Codex · GPT-5.4 · muy alto');

    // El campo manual «otro» prevalece sobre la tarjeta elegida
    await page.locator('#mr-codex').click();
    await page.locator('#modelo-popover .mp-mas').click();
    await page.locator('#codex_modelo_otro').fill('gpt-6.2-sol');
    await expect(page.locator('#aj-resumen')).toContainText('Codex gpt-6.2-sol · muy alto');

    await page.locator('#guardar-ajustes').click();
    await expect.poll(() => enviados.length).toBe(2);
    expect(enviados[1]).toMatchObject({
      codex_modelo: 'gpt-6.2-sol',
      codex_esfuerzo: 'xhigh',
      codex_puede_editar: false,
    });
    await expect(page.locator('#mr-codex')).toHaveText('Codex · gpt-6.2-sol · muy alto');
  });

  test('la paleta / permite elegir «Responde solo Codex» y envía solo a Codex', async ({
    page,
    servidor,
  }) => {
    const rondas: { ias: string[]; modo: string }[] = [];
    await mockearBase(page, { codexDisponible: true });
    await page.route('**/skills', (r) => r.fulfill({ json: { skills: [] } }));
    await page.route('**/mensaje', (r) => r.fulfill({ json: { conv: 'conv-codex-1' } }));
    await page.route('**/ronda', async (r) => {
      rondas.push(JSON.parse(r.request().postData() || '{}'));
      await r.fulfill({ json: { ok: true } });
    });
    await page.route('**/ronda/eventos*', (r) =>
      r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }),
    );

    await page.goto(`${servidor.url}/?chat=1`);
    const entrada = page.locator('#texto');
    await entrada.fill('/');
    await expect(page.locator('#paleta')).toBeVisible();

    const opcionCodex = page.locator('#paleta .opcion', { hasText: 'Responde solo Codex' });
    await expect(opcionCodex).toBeVisible();
    await opcionCodex.click();

    await expect(page.locator('#quien')).toHaveValue('codex');

    await entrada.fill('Revisa este archivo');
    await page.locator('#enviar').click();

    await expect.poll(() => rondas.length).toBe(1);
    expect(rondas[0].ias).toEqual(['codex']);
  });

  test('muestra streaming de Codex (razonamiento, chips, texto, encuesta, uso y tiempos)', async ({
    page,
    servidor,
  }) => {
    await mockearBase(page, { codexDisponible: true });
    await page.route('**/mensaje', (r) => r.fulfill({ json: { conv: 'conv-codex-stream' } }));
    await page.route('**/ronda', (r) => r.fulfill({ json: { ok: true } }));

    const eventos = [
      { t: 'turno', ia: 'codex', n: 0, de: 1, rol: '' },
      { t: 'inicio', modelo: 'gpt-5.4 · esfuerzo xhigh' },
      { t: 'modelo', v: 'gpt-5.4' },
      { t: 'razonamiento', v: 'Analizando la estructura del proyecto.' },
      { t: 'chip', tipo: 'archivo', v: 'servidor.py' },
      { t: 'chip', tipo: 'bash', v: 'python3 -m unittest' },
      { t: 'texto', v: 'Todo listo.\n\n❓ ¿Seguimos con los tests?\n🔘 Sí, adelante\n🔘 No por ahora' },
      { t: 'uso', ia: 'codex', uso: { tokens: 12000, turnos: 1 } },
      { t: 'fin', texto: 'Todo listo.\n\n❓ ¿Seguimos con los tests?\n🔘 Sí, adelante\n🔘 No por ahora', modelo: '✓ gpt-5.4', real: true, segundos: 4.2, tiempos: { codex: 4.2 } },
      { t: 'ronda_fin' },
    ];
    await page.route('**/ronda/eventos*', (r) =>
      r.fulfill({
        contentType: 'application/x-ndjson',
        body: eventos.map((e) => JSON.stringify(e)).join('\n') + '\n',
      }),
    );

    await page.goto(`${servidor.url}/?chat=1`);
    // «Quién responde» empieza vacío: se elige solo Codex.
    await clicChip(page, 'codex');
    await expect(page.locator('#quien')).toHaveValue('codex');
    await page.locator('#texto').fill('Ejecuta las pruebas');
    await page.locator('#enviar').click();

    const burbujaCodex = page.locator('.msg.Codex');
    await expect(burbujaCodex).toBeVisible();
    await expect(burbujaCodex.locator('.avatar .ia-mono')).toHaveText('X');
    await expect(burbujaCodex.locator('.autor')).toHaveText('Codex');
    await expect(burbujaCodex.locator('.modelo')).toContainText('✓ gpt-5.4');
    await expect(burbujaCodex.locator('.duracion')).toHaveText('⏱ 4.2s');

    // Razonamiento y chips de herramientas
    await expect(burbujaCodex.locator('.razonamiento')).toBeVisible();
    await expect(burbujaCodex.locator('.razon-cuerpo')).toContainText('Analizando la estructura del proyecto.');
    await expect(burbujaCodex.locator('.chips')).toContainText('servidor.py');
    await expect(burbujaCodex.locator('.chips')).toContainText('python3 -m unittest');

    // Encuesta interactiva y texto
    await expect(burbujaCodex.locator('.contenido')).toContainText('Todo listo.');
    await expect(burbujaCodex.locator('.encuesta')).toBeVisible();
    await expect(burbujaCodex.getByRole('button', { name: /Sí, adelante/ })).toBeVisible();

    // Uso acumulado en tokens (sin barra de %) y tiempo en el encabezado
    await expect(page.locator('#uso-codex .uso-t')).toHaveText('12 k tokens');
    await expect(page.locator('#uso-codex .uso-barra')).toHaveAttribute('hidden', '');
    await expect(page.locator('#tiempo-codex')).toHaveText('⏱ 4s');
  });
});
