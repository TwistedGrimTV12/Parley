import { test, expect } from './servidor-aislado';
import { abrirAjustes } from './ayudas';

const RELEASE_NUEVO = {
  actual: '0.2.2',
  ultima: '0.3.0',
  hay_nueva: true,
  notas: 'Mejoras de rendimiento\n<img src=x onerror=alert(1)>',
};

test.describe('UI clásica: avisos de actualización y recarga segura', () => {
  test('muestra banner e insignia cuando hay versión nueva y pinta notas sin XSS', async ({ page, servidor }) => {
    await page.route('**/actualizacion', (r) => r.fulfill({ json: RELEASE_NUEVO }));
    await page.goto(`${servidor.url}/?chat=1`);

    const banner = page.locator('#banner-actualizacion');
    await expect(banner).toBeVisible();
    await expect(page.locator('#act-banner-titulo')).toHaveText('Parley 0.3.0 disponible');
    await expect(page.locator('#act-banner-estado')).toHaveText('(tienes 0.2.2)');

    const insignia = page.locator('#ajustes-insignia');
    await expect(insignia).toBeVisible();
    await expect(page.locator('#ajustes')).toHaveAttribute('aria-label', 'Ajustes — Parley 0.3.0 disponible');

    const notasBtn = page.locator('#act-banner-notas-btn');
    const notasEl = page.locator('#act-banner-notas');
    await expect(notasBtn).toBeVisible();
    await expect(notasEl).toBeHidden();
    await notasBtn.click();
    await expect(notasEl).toBeVisible();
    await expect(notasBtn).toHaveAttribute('aria-expanded', 'true');
    await expect(notasEl).toContainText('<img src=x onerror=alert(1)>');
  });

  test('descartar el banner mantiene la insignia y respeta la caché de 24 h al recargar', async ({
    page,
    servidor,
  }) => {
    let peticiones = 0;
    await page.route('**/actualizacion', (r) => {
      peticiones += 1;
      return r.fulfill({ json: RELEASE_NUEVO });
    });
    await page.goto(`${servidor.url}/?chat=1`);

    await expect(page.locator('#banner-actualizacion')).toBeVisible();
    await expect(page.locator('#ajustes-insignia')).toBeVisible();
    expect(peticiones).toBe(1);

    await page.locator('#act-banner-cerrar').click();
    await expect(page.locator('#banner-actualizacion')).toBeHidden();
    await expect(page.locator('#ajustes-insignia')).toBeVisible();

    await page.reload();
    await expect(page.locator('#banner-actualizacion')).toBeHidden();
    await expect(page.locator('#ajustes-insignia')).toBeVisible();
    expect(peticiones).toBe(1);

    await abrirAjustes(page);
    await expect(page.locator('#act-ajustes-estado')).toContainText('Parley 0.3.0 disponible (tienes 0.2.2).');
    await expect(page.locator('#act-ajustes-actualizar')).toBeVisible();
  });

  test('caché caducada (>24 h) vuelve a comprobar y muestra el banner si sale otra versión', async ({
    page,
    servidor,
  }) => {
    await page.addInitScript(() => {
      localStorage.setItem(
        'parley_actualizacion_cache',
        JSON.stringify({
          ts: Date.now() - 25 * 60 * 60 * 1000,
          datos: { actual: '0.2.2', ultima: '0.3.0', hay_nueva: true, notas: 'Vieja' },
        }),
      );
      localStorage.setItem('parley_actualizacion_banner_oculto', '0.3.0');
    });

    let peticiones = 0;
    await page.route('**/actualizacion', (r) => {
      peticiones += 1;
      return r.fulfill({
        json: { actual: '0.2.2', ultima: '0.3.1', hay_nueva: true, notas: 'Corrección urgente' },
      });
    });

    await page.goto(`${servidor.url}/?chat=1`);
    await expect.poll(() => peticiones).toBe(1);
    await expect(page.locator('#banner-actualizacion')).toBeVisible();
    await expect(page.locator('#act-banner-titulo')).toHaveText('Parley 0.3.1 disponible');
  });

  test('fallo sin red al arrancar es silencioso, pero la búsqueda manual en Ajustes muestra el error', async ({
    page,
    servidor,
  }) => {
    await page.route('**/actualizacion', (r) =>
      r.fulfill({ json: { actual: '0.2.2', hay_nueva: false, error: 'No pude conectar con GitHub' } }),
    );
    await page.goto(`${servidor.url}/?chat=1`);

    await expect(page.locator('#banner-actualizacion')).toBeHidden();
    await expect(page.locator('#ajustes-insignia')).toBeHidden();

    await abrirAjustes(page);
    await expect(page.locator('#act-ajustes-error')).toBeHidden();
    await page.locator('#act-buscar').click();
    await expect(page.locator('#act-ajustes-error')).toBeVisible();
    await expect(page.locator('#act-ajustes-error')).toContainText('Parley 0.2.2');
    await expect(page.locator('#act-ajustes-error')).toContainText('No pude conectar con GitHub');
  });

  test.describe('operaciones POST /actualizar con respuestas de error o reinicio', () => {
    test.use({ permitirErroresConsola: true });

    test('si hay una IA respondiendo (409), muestra el error y rehabilita el botón sin recargar', async ({
      page,
      servidor,
    }) => {
      await page.route('**/actualizacion', (r) => r.fulfill({ json: RELEASE_NUEVO }));
      await page.route('**/actualizar', (r) =>
        r.fulfill({
          status: 409,
          json: { error: 'Hay una IA respondiendo: espera a que termine para actualizar.' },
        }),
      );

      await page.goto(`${servidor.url}/?chat=1`);
      await expect(page.locator('#banner-actualizacion')).toBeVisible();

      await page.locator('#act-banner-actualizar').click();
      await expect(page.locator('#act-banner-error')).toBeVisible();
      await expect(page.locator('#act-banner-error')).toContainText('Hay una IA respondiendo');
      await expect(page.locator('#act-banner-actualizar')).toBeEnabled();
    });

    test('al actualizar con éxito espera a que /salud vuelva a responder antes de recargar', async ({
      page,
      servidor,
    }) => {
      let actualizando = false;
      let intentosSalud = 0;

      await page.route('**/actualizacion', (r) => r.fulfill({ json: RELEASE_NUEVO }));
      await page.route('**/actualizar', (r) => {
        actualizando = true;
        return r.fulfill({ json: { ok: true, version: '0.3.0', archivos: ['VERSION'] } });
      });
      await page.route('**/salud', (r) => {
        if (!actualizando) return r.continue();
        intentosSalud += 1;
        if (intentosSalud < 3) {
          return r.fulfill({ status: 503, body: 'Reiniciando' });
        }
        return r.fulfill({ json: { ok: true } });
      });

      await page.goto(`${servidor.url}/?chat=1`);
      await expect(page.locator('#banner-actualizacion')).toBeVisible();

      const recarga = page.waitForEvent('load');
      await page.locator('#act-banner-actualizar').click();
      await expect(page.locator('#act-banner-estado')).toContainText('Reiniciando el servidor…');
      await recarga;

      expect(intentosSalud).toBeGreaterThanOrEqual(3);
      await expect(page.locator('#banner-actualizacion')).toBeHidden();
      await expect(page.locator('#ajustes-insignia')).toBeHidden();
    });
  });
});
