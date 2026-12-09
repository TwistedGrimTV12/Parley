import { test, expect } from './servidor-aislado';
import { abrirAjustes, abrirHistorial, abrirQuien } from './ayudas';

test.use({ launchOptions: { args: ['--disable-gpu'] } });

test.describe('app.js: errores HTTP y carreras', () => {
  test('con dos chats pulsados seguidos gana el último aunque el primero tarde más', async ({ page, servidor }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`${servidor.url}/?chat=1`);
    await page.route('**/reanudar', async route => {
      const id = JSON.parse(route.request().postData() || '{}').id;
      if (id === '1700000000003') await new Promise(r => setTimeout(r, 1200));   // el primero responde tarde
      await route.continue();
    });
    await abrirHistorial(page);
    const fila = (t: string) => page.locator('.hist-fila', { hasText: t }).locator('.hist-info');
    await fila('Plan de migración').click();   // lento
    await fila('Notas sueltas').click();   // rápido
    await expect(page.locator('#chat')).toContainText('Apuntes varios');
    await page.waitForTimeout(1600);
    await expect(page.locator('#chat')).not.toContainText('Plan de migración');
  });

  test('un «Otro modelo» descartado al cerrar Ajustes no reaparece al reabrir', async ({ page, servidor }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`${servidor.url}/?chat=1`);
    await abrirAjustes(page);
    await page.locator('#claude_modelo_otro').fill('modelo-descartado');
    await page.locator('#cerrar-ajustes').click();
    await abrirAjustes(page);
    await expect(page.locator('#claude_modelo_otro')).toHaveValue('');
  });

  test('con «Quién responde» abierto, «/» no roba el foco al resto de la página', async ({ page, servidor }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`${servidor.url}/?chat=1`);
    await abrirQuien(page);
    await page.locator('#quien-pastilla').focus();
    await page.keyboard.press('/');
    await expect(page.locator('#texto')).not.toBeFocused();
    await expect(page.locator('#texto')).toHaveValue('');
  });
});

test.describe('app.js: /estado con error', () => {
  test.use({ permitirErroresConsola: true });   // el 500 es provocado a propósito

  test('un /estado con error 500 no marca las IAs como desconectadas ni redirige', async ({ page, servidor }) => {
    await page.route('**/estado', route =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"roto"}' }));
    await page.goto(`${servidor.url}/`);
    await page.waitForTimeout(800);
    await expect(page).not.toHaveURL(/\/app\//);
    await expect(page.locator('#texto')).toBeEnabled();
  });
});
