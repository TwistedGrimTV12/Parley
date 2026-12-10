import { test, expect } from './servidor-aislado';
import { clicChip, nuevoChat } from './ayudas';

const CUOTAS = {
  claude: {
    ok: true,
    limites: [
      { nombre: 'Sesión actual (5 h)', usado: 12, reinicia: Date.now() / 1000 + 3600 },
      { nombre: 'Semanal · todos los modelos', usado: 64, reinicia: Date.now() / 1000 + 86400 },
    ],
  },
  gemini: {
    ok: true,
    grupos: [
      {
        grupo: 'Gemini Models',
        limites: [
          { nombre: 'Weekly Limit Remaining', restante: 30, reinicia: Date.now() / 1000 + 86400 },
          { nombre: 'Five Hour Limit Remaining', restante: 80, reinicia: Date.now() / 1000 + 3600 },
        ],
      },
    ],
  },
  actualizado: Date.now() / 1000,
};

test.describe('UI clásica: uso de la sesión y respuestas a encuestas', () => {
  test('el encabezado muestra la sesión de 5 h y el panel unifica en «% restante» con alternador persistente', async ({
    page,
    servidor,
  }) => {
    await page.route('**/cuotas*', (r) => r.fulfill({ json: CUOTAS }));
    await page.goto(`${servidor.url}/?chat=1`);

    // Por defecto: % restante de la sesión actual (5 h).
    // Claude: 100 - 12 = 88 % restante (no el semanal). Gemini: 80 % restante (no el 30 % semanal).
    await expect(page.locator('#uso-claude .uso-t')).toHaveText('88 % restante');
    await expect(page.locator('#uso-gemini .uso-t')).toHaveText('80 % restante');

    await page.locator('#bl-uso').click();
    const cuerpo = page.locator('#cuotas-cuerpo');
    await expect(cuerpo).toContainText('88% restante');
    await expect(cuerpo).toContainText('36% restante');
    await expect(cuerpo).toContainText('80% restante');
    await expect(cuerpo).toContainText('30% restante');
    await expect(cuerpo.locator('.cuota')).not.toContainText(['usado']);

    // Verificar dimensiones sanas en los botones del selector de modo (sin heredar 28x28 de #cuotas-refrescar).
    const btnUsado = page.locator('#cuotas-modo button[data-modo-cuotas="usado"]');
    const box = await btnUsado.boundingBox();
    expect(box).not.toBeNull();
    expect(box!.width).toBeGreaterThan(40);
    await btnUsado.click();

    await expect(page.locator('#uso-claude .uso-t')).toHaveText('12 % usado');
    await expect(page.locator('#uso-gemini .uso-t')).toHaveText('20 % usado');
    await expect(cuerpo).toContainText('12% usado');
    await expect(cuerpo).toContainText('64% usado');
    await expect(cuerpo).toContainText('20% usado');
    await expect(cuerpo).toContainText('70% usado');

    // Al recargar recuerda «% usado» y al volver a «% restante» regresa a restante.
    await page.reload();
    await expect(page.locator('#uso-claude .uso-t')).toHaveText('12 % usado');
    await expect(page.locator('#uso-gemini .uso-t')).toHaveText('20 % usado');

    await page.locator('#bl-uso').click();
    await page.locator('#cuotas-modo button[data-modo-cuotas="restante"]').click();
    await expect(page.locator('#uso-claude .uso-t')).toHaveText('88 % restante');
    await expect(page.locator('#uso-gemini .uso-t')).toHaveText('80 % restante');
  });

  test('el encabezado nunca muestra el porcentaje semanal si falta la cuota de sesión actual', async ({
    page,
    servidor,
  }) => {
    await page.route('**/estado', async (r) => {
      const resp = await r.fetch();
      const d = await resp.json();
      await r.fulfill({
        json: {
          ...d,
          uso: {
            ...d.uso,
            claude: {
              tokens: 5000,
              turnos: 2,
              coste: 0.1,
              cinco_h: null,
              siete_d: { uso: 0.64, reinicia: Date.now() / 1000 + 86400 },
            },
            gemini: { tokens: 0, turnos: 0, tope: 2000000 },
          },
        },
      });
    });
    await page.route('**/cuotas*', (r) =>
      r.fulfill({
        json: {
          claude: {
            ok: true,
            limites: [{ nombre: 'Semanal · todos los modelos', usado: 64, reinicia: Date.now() / 1000 + 86400 }],
          },
          gemini: {
            ok: true,
            grupos: [
              {
                grupo: 'Gemini Models',
                limites: [{ nombre: 'Weekly Limit Remaining', restante: 30, reinicia: Date.now() / 1000 + 86400 }],
              },
            ],
          },
          actualizado: Date.now() / 1000,
        },
      }),
    );

    await page.goto(`${servidor.url}/?chat=1`);
    await expect(page.locator('#uso-claude .uso-t')).toHaveText('5 k tokens');
    await expect(page.locator('#uso-claude .uso-t')).not.toContainText('%');
    await expect(page.locator('#uso-claude .uso-barra')).toHaveAttribute('hidden', '');
    await expect(page.locator('#uso-gemini .uso-t')).toHaveText('—');
    await expect(page.locator('#uso-gemini .uso-barra')).toHaveAttribute('hidden', '');
  });

  test('el panel tiene su propio apartado de Codex con sus límites reales en % restante', async ({ page, servidor }) => {
    const conCodex = {
      ...CUOTAS,
      codex: {
        ok: true,
        plan: 'plus',
        agotado: true,
        limites: [
          { nombre: 'Sesión actual (5 h)', usado: 100, reinicia: Date.now() / 1000 + 3600 },
          { nombre: 'Semanal', usado: 16, reinicia: Date.now() / 1000 + 86400 * 6 },
        ],
      },
    };
    await page.route('**/cuotas*', (r) => r.fulfill({ json: conCodex }));
    await page.goto(`${servidor.url}/?chat=1`);
    await expect(page.locator('#uso-codex .uso-t')).toHaveText('0 % restante');
    await page.locator('#bl-uso').click();
    const codex = page.locator('#cuotas-cuerpo .cuotas-sec.codex');
    await expect(codex).toContainText('Codex');
    await expect(codex).toContainText('Plus');
    await expect(codex).toContainText('Límite alcanzado');
    await expect(codex).toContainText('0% restante');
    await expect(codex).toContainText('84% restante');
  });

  test('con dos encuestas, las respuestas se guardan y salen juntas en un solo mensaje', async ({
    page,
    servidor,
  }) => {
    const enviados: string[] = [];
    await page.route('**/mensaje', async (r) => {
      enviados.push(JSON.parse(r.request().postData() || '{}').texto);
      await r.fulfill({ json: { conv: 'conv-prueba' } });
    });
    await page.route('**/ronda', (r) => r.fulfill({ json: { ok: true } }));
    await page.route('**/ronda/eventos*', (r) =>
      r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }),
    );
    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'claude');

    await page.evaluate(() => {
      // @ts-expect-error globales de app.js (script clásico)
      burbuja('Tú', 'Dime qué hacemos');
      // @ts-expect-error
      burbuja('Claude', '❓ ¿Qué rama?\n🔘 Rama A\n🔘 Rama B');
      // @ts-expect-error
      burbuja('Gemini', '❓ ¿Qué estilo?\n🔘 Claro\n🔘 Oscuro');
    });

    const claude = page.locator('.msg').filter({ has: page.locator('.encuesta') }).nth(0);
    const gemini = page.locator('.msg').filter({ has: page.locator('.encuesta') }).nth(1);

    await claude.getByRole('button', { name: /Rama B/ }).click();
    await expect(page.locator('#guardadas')).toBeVisible();
    await expect(page.locator('#guardadas-txt')).toContainText('1 respuesta guardada');
    await expect(page.locator('#guardadas-txt')).toContainText('falta contestar 1 encuesta');
    expect(enviados).toHaveLength(0);

    await gemini.getByRole('button', { name: /Claro/ }).click();
    await expect.poll(() => enviados.length).toBe(1);
    expect(enviados[0]).toBe('Sobre la pregunta de Claude: Rama B\n\nSobre la pregunta de Gemini: Claro');

    // cada encuesta queda cerrada con SU respuesta marcada
    await expect(claude.locator('.opcion.elegida')).toHaveText(/Rama B/);
    await expect(gemini.locator('.opcion.elegida')).toHaveText(/Claro/);
    await expect(page.locator('#guardadas')).toBeHidden();
  });

  test('con una sola encuesta la respuesta sale al momento', async ({ page, servidor }) => {
    const enviados: string[] = [];
    await page.route('**/mensaje', async (r) => {
      enviados.push(JSON.parse(r.request().postData() || '{}').texto);
      await r.fulfill({ json: { conv: 'conv-prueba' } });
    });
    await page.route('**/ronda', (r) => r.fulfill({ json: { ok: true } }));
    await page.route('**/ronda/eventos*', (r) =>
      r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }),
    );
    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'claude');
    await page.evaluate(() => {
      // @ts-expect-error
      burbuja('Claude', '❓ ¿Qué rama?\n🔘 Rama A\n🔘 Rama B');
    });
    await page.locator('.encuesta').getByRole('button', { name: /Rama A/ }).click();
    await expect.poll(() => enviados.length).toBe(1);
    expect(enviados[0]).toBe('Rama A');
  });

  test('contestar sin equipo elegido guarda la respuesta y permite elegir varias IAs antes de «Enviar ahora»', async ({
    page,
    servidor,
  }) => {
    const enviados: string[] = [];
    const rondas: Array<{ ias: string[] }> = [];
    await page.route('**/mensaje', async (r) => {
      enviados.push(JSON.parse(r.request().postData() || '{}').texto);
      await r.fulfill({ json: { conv: 'conv-prueba' } });
    });
    await page.route('**/ronda', async (r) => {
      rondas.push(JSON.parse(r.request().postData() || '{}'));
      await r.fulfill({ json: { ok: true } });
    });
    await page.route('**/ronda/eventos*', (r) =>
      r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }),
    );
    await page.goto(`${servidor.url}/?chat=1`);
    await page.evaluate(() => {
      // @ts-expect-error
      burbuja('Claude', '❓ ¿Qué rama?\n🔘 Rama A\n🔘 Rama B');
    });

    await page.locator('.encuesta').getByRole('button', { name: /Rama A/ }).click();
    expect(enviados).toHaveLength(0);
    await expect(page.locator('#guardadas')).toBeVisible();
    await expect(page.locator('#guardadas-txt')).toContainText('elige al menos una IA para enviar');

    await clicChip(page, 'claude');
    expect(enviados).toHaveLength(0);
    await expect(page.locator('#guardadas-txt')).toContainText('lista para enviar');
    await expect(page.locator('#guardadas-txt')).not.toContainText('enviando');

    await clicChip(page, 'gemini');
    expect(enviados).toHaveLength(0);
    await page.keyboard.press('Escape');                              // el popover tapa «Enviar ahora»

    await page.locator('#guardadas-enviar').click();
    await expect.poll(() => enviados.length).toBe(1);
    expect(enviados[0]).toBe('Rama A');
    await expect.poll(() => rondas.length).toBe(1);
    expect(rondas[0].ias).toEqual(['claude', 'gemini']);
    await expect(page.locator('#guardadas')).toBeHidden();
    await expect(page.locator('.encuesta .opcion.elegida')).toHaveText(/Rama A/);
  });

  test.describe('envío caído', () => {
    test.use({ permitirErroresConsola: true });   // el 500 es intencionado

    test('si falla el envío, las respuestas siguen guardadas y se reenvían con «Enviar ahora»', async ({
      page,
      servidor,
    }) => {
      const enviados: string[] = [];
      let fallar = true;
      await page.route('**/mensaje', async (r) => {
        if (fallar) return r.fulfill({ status: 500, json: { error: 'caído' } });
        enviados.push(JSON.parse(r.request().postData() || '{}').texto);
        await r.fulfill({ json: { conv: 'conv-prueba' } });
      });
      await page.route('**/ronda', (r) => r.fulfill({ json: { ok: true } }));
      await page.route('**/ronda/eventos*', (r) =>
        r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }),
      );
      await page.goto(`${servidor.url}/?chat=1`);
      await clicChip(page, 'claude');
      await page.evaluate(() => {
        // @ts-expect-error
        burbuja('Claude', '❓ ¿Qué rama?\n🔘 Rama A\n🔘 Rama B');
      });
      await page.locator('.encuesta').getByRole('button', { name: /Rama B/ }).click();
      await expect(page.locator('.msg.Sistema')).toContainText('No se pudo enviar');
      // sigue guardada: la barra y la nota se mantienen y la encuesta no quedó cerrada
      await expect(page.locator('#guardadas')).toBeVisible();
      await expect(page.locator('.encuesta')).toContainText('Guardada');

      fallar = false;
      await page.locator('#guardadas-enviar').click();
      await expect.poll(() => enviados.length).toBe(1);
      expect(enviados[0]).toBe('Rama B');
    });
  });

  test.describe('pregunta tras agotar las continuaciones automáticas', () => {
    const LIMITE =
      '⏱️ Gemini llegó al límite de 10 minutos tras 3 continuaciones automáticas y se detuvo.\n\n' +
      '❓ ¿Quieres que Gemini siga desde donde se quedó?\n' +
      '🔘 Sí, continuar — retomar la tarea (hasta 3 continuaciones más)\n' +
      '🔘 Parar aquí — dejarlo en este punto y revisar lo hecho';

    async function preparar(page, servidor, modo: string, rol = '') {
      const enviados: string[] = [];
      const rondas: { ias: string[]; modo: string }[] = [];
      await page.route('**/mensaje', async (r) => {
        enviados.push(JSON.parse(r.request().postData() || '{}').texto);
        await r.fulfill({ json: { conv: 'conv-prueba' } });
      });
      await page.route('**/ronda', async (r) => {
        rondas.push(JSON.parse(r.request().postData() || '{}'));
        await r.fulfill({ json: { ok: true } });
      });
      await page.route('**/ronda/eventos*', (r) =>
        r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }),
      );
      await page.goto(`${servidor.url}/?chat=1`);
      // Se espera a que acabe el arranque (deja el foco en #texto tras mirar si había una conversación que
      // reabrir); si no, puede intentar reabrir 'conv-prueba' cuando ya está guardada y dar un 404.
      await expect(page.locator('#texto')).toBeFocused();
      // varias IAs seleccionadas: la respuesta no debe arrancar a todo el equipo. Se pulsan explícitamente
      // los botones de equipo (ninguna viene elegida por defecto) antes de seguir.
      for (const ia of ['claude', 'gemini']) {
        await clicChip(page, ia);
        await expect(page.locator(`.quien-chip[data-valor="${ia}"]`)).toHaveAttribute('aria-checked', 'true');
      }
      await page.evaluate(
        ([texto, modo, rol]) => {
          (document.getElementById('modo') as HTMLSelectElement).value = modo;
          // @ts-expect-error globales de app.js (script clásico)
          burbuja('Tú', 'Haz la tarea larga');
          // @ts-expect-error
          burbuja('Gemini', texto, { rol });
        },
        [LIMITE, modo, rol],
      );
      return { enviados, rondas };
    }

    test('«Parar aquí» cierra la pregunta sin abrir otra ronda', async ({ page, servidor }) => {
      const { enviados, rondas } = await preparar(page, servidor, 'libre');
      await page.locator('.encuesta').getByRole('button', { name: /Parar aquí/ }).click();
      await expect.poll(() => enviados.length).toBe(1);
      expect(enviados[0]).toBe('Parar aquí');
      await expect(page.locator('.encuesta')).toHaveClass(/cerrada/);
      await expect(page.locator('#enviar')).toBeEnabled();
      expect(rondas).toHaveLength(0);
    });

    test('«Sí, continuar» retoma solo con la IA que se cortó', async ({ page, servidor }) => {
      const { enviados, rondas } = await preparar(page, servidor, 'libre');
      await page.locator('.encuesta').getByRole('button', { name: /Sí, continuar/ }).click();
      await expect.poll(() => rondas.length).toBe(1);
      expect(enviados[0]).toBe('Sí, continuar');
      expect(rondas[0].ias).toEqual(['gemini']);
      expect(rondas[0].modo).toBe('libre');
    });

    test('si la que se cortó era la ejecutora, continúa ella y el resto vuelve a revisar', async ({
      page,
      servidor,
    }) => {
      const { rondas } = await preparar(page, servidor, 'revisar', 'ejecutor');
      await page.locator('.encuesta').getByRole('button', { name: /Sí, continuar/ }).click();
      await expect.poll(() => rondas.length).toBe(1);
      expect(rondas[0].ias[0]).toBe('gemini');
      expect(rondas[0].ias).toContain('claude');
      expect(rondas[0].modo).toBe('revisar');
    });

    test('con texto propio además de la respuesta, responde el equipo elegido', async ({ page, servidor }) => {
      const { rondas } = await preparar(page, servidor, 'libre');
      await page.locator('#texto').fill('Y que Claude revise lo hecho');
      await page.locator('.encuesta').getByRole('button', { name: /Parar aquí/ }).click();
      await page.locator('#enviar').click();
      await expect.poll(() => rondas.length).toBe(1);
      expect(rondas[0].ias).toEqual(expect.arrayContaining(['claude', 'gemini']));
    });
  });

  test('«Nueva» quita la barra de respuestas guardadas', async ({ page, servidor }) => {
    await page.goto(`${servidor.url}/?chat=1`);
    await page.evaluate(() => {
      // @ts-expect-error
      burbuja('Claude', '❓ ¿Qué rama?\n🔘 Rama A\n🔘 Rama B');
      // @ts-expect-error
      burbuja('Gemini', '❓ ¿Qué estilo?\n🔘 Claro\n🔘 Oscuro');
    });
    await page.locator('.encuesta').first().getByRole('button', { name: /Rama A/ }).click();
    await expect(page.locator('#guardadas')).toBeVisible();
    await nuevoChat(page);
    await expect(page.locator('#guardadas')).toBeHidden();
  });

  test('con una encuesta de una pregunta y texto propio, la opción queda marcada', async ({
    page,
    servidor,
  }) => {
    await page.route('**/mensaje', (r) => r.fulfill({ json: { conv: 'conv-prueba' } }));
    await page.route('**/ronda', (r) => r.fulfill({ json: { ok: true } }));
    await page.route('**/ronda/eventos*', (r) =>
      r.fulfill({ contentType: 'application/x-ndjson', body: '{"t":"ronda_fin"}\n' }),
    );
    await page.goto(`${servidor.url}/?chat=1`);
    await page.evaluate(() => {
      // @ts-expect-error
      burbuja('Claude', '❓ ¿Qué rama?\n🔘 Rama A\n🔘 Rama B');
      // @ts-expect-error
      burbuja('Gemini', '❓ ¿Qué estilo?\n🔘 Claro\n🔘 Oscuro');
    });
    const claude = page.locator('.msg').filter({ has: page.locator('.encuesta') }).nth(0);
    await clicChip(page, 'claude');
    await claude.getByRole('button', { name: /Rama B/ }).click();
    await page.locator('#texto').fill('y además avísame al terminar');
    await page.locator('#enviar').click();
    await expect(claude.locator('.opcion.elegida')).toHaveText(/Rama B/);
  });

  test('cuarto agente Gemini AI Studio: selector, ajustes, burbuja, icono y uso', async ({
    page,
    servidor,
  }) => {
    let configGuardada: Record<string, unknown> | null = null;
    await page.route('**/estado', async (r) => {
      const resp = await r.fetch();
      const d = await resp.json();
      await r.fulfill({
        json: {
          ...d,
          ias: d.ias.map((ia: { id: string }) => ({ ...ia, disponible: ia.id !== 'codex' })),
          claude: true,
          gemini: true,
          codex: false,
          deepseek: true,
          aistudio: true,
          uso: {
            ...d.uso,
            aistudio: { tokens: 1200, turnos: 2 },
          },
        },
      });
    });
    await page.route('**/config', async (r) => {
      if (r.request().method() === 'POST') {
        configGuardada = JSON.parse(r.request().postData() || '{}');
        await r.fulfill({ json: configGuardada });
      } else {
        await r.continue();
      }
    });

    const resIcono = await page.request.get(`${servidor.url}/iconos/ias/aistudio.svg`);
    expect(resIcono.status()).toBe(200);

    await page.goto(`${servidor.url}/?chat=1`);
    await expect(page.locator('#subtitulo')).toHaveText('Tú + Claude + Gemini + OpenRouter free + Gemini AI Studio');
    await expect(page.locator('#quien')).toHaveValue('');
    await expect(page.locator('#quien option[value="todos"]')).toHaveText('Responden los cuatro');
    await expect(page.locator('#quien option[value="aistudio"]')).toBeEnabled();
    await expect(page.locator('#uso-aistudio')).not.toHaveAttribute('hidden', /.*/);
    await expect(page.locator('#uso-aistudio .uso-t')).toHaveText('1 k tokens');
    await expect(page.locator('#uso-aistudio .uso-barra')).toHaveCount(0);
    await expect(page.locator('#uso-deepseek .uso-barra')).toHaveCount(0);

    await page.route('**/cuotas*', (r) => r.fulfill({ json: CUOTAS }));
    await page.locator('#bl-uso').click();
    const secTokens = page.locator('#cuotas-cuerpo .cuotas-sec.tokens');
    await expect(secTokens).toBeVisible();
    await expect(secTokens).toContainText('Gemini AI Studio');
    await expect(secTokens).toContainText('1 k tokens');
    await expect(secTokens.locator('.cuota-barra')).toHaveCount(0);
    await page.keyboard.press('Escape');

    // Burbuja y avatar de Gemini AI Studio
    await page.evaluate(() => {
      // @ts-expect-error
      burbuja('Gemini AI Studio', 'Respuesta de prueba');
    });
    const msg = page.locator('.msg.Gemini-AI-Studio');
    await expect(msg).toBeVisible();
    await expect(msg.locator('.avatar .ia-mono')).toHaveText('A');

    // Ajustes: elegir modelo y esfuerzo para AI Studio y guardar
    await clicChip(page, 'aistudio');
    await page.keyboard.press('Escape');
    await page.locator('.modelo-rapido[data-ia="aistudio"]').click();
    await page.locator('#modelo-popover .mp-mas').click();
    await expect(page.locator('#panel-ajustes')).toBeVisible();
    await page.locator('#aistudio-tarjetas .tarjeta', { hasText: 'Gemini 2.5 Flash-Lite' }).click();
    await page.locator('#aistudio-esfuerzo button[data-nivel="low"]').click();
    await page.locator('#guardar-ajustes').click();

    await expect.poll(() => configGuardada).not.toBeNull();
    expect(configGuardada).toMatchObject({
      aistudio_modelo: 'gemini/gemini-2.5-flash-lite',
      aistudio_esfuerzo: 'low',
    });
    await expect(page.locator('#mr-aistudio')).toContainText('2.5 Flash-Lite · bajo');
  });
});
