import { test, expect } from './servidor-aislado';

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
  test('el encabezado muestra la sesión de 5 h y el panel usa «% usado» para las dos IAs', async ({
    page,
    servidor,
  }) => {
    await page.route('**/cuotas*', (r) => r.fulfill({ json: CUOTAS }));
    await page.goto(`${servidor.url}/?chat=1`);

    // Claude: 12 % (sesión), no el 64 % semanal. Gemini: 100 − 80 = 20 % usado, no el 70 % semanal.
    await expect(page.locator('#uso-claude .uso-t')).toHaveText('12 %');
    await expect(page.locator('#uso-gemini .uso-t')).toHaveText('20 %');

    await page.locator('#usos').click();
    const cuerpo = page.locator('#cuotas-cuerpo');
    await expect(cuerpo).toContainText('12% usado');
    await expect(cuerpo).toContainText('20% usado');
    await expect(cuerpo).toContainText('70% usado');
    await expect(cuerpo).not.toContainText('restante');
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
    await page.evaluate(() => {
      // @ts-expect-error
      burbuja('Claude', '❓ ¿Qué rama?\n🔘 Rama A\n🔘 Rama B');
    });
    await page.locator('.encuesta').getByRole('button', { name: /Rama A/ }).click();
    await expect.poll(() => enviados.length).toBe(1);
    expect(enviados[0]).toBe('Rama A');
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
    await page.locator('#reiniciar').click();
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
    await claude.getByRole('button', { name: /Rama B/ }).click();
    await page.locator('#texto').fill('y además avísame al terminar');
    await page.locator('#enviar').click();
    await expect(claude.locator('.opcion.elegida')).toHaveText(/Rama B/);
  });
});
