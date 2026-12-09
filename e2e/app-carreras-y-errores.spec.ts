import { test, expect } from './servidor-aislado';
import { abrirAjustes, abrirHistorial, abrirQuien, clicChip, nuevoChat } from './ayudas';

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

async function abrirChat(page, titulo: string) {
  await abrirHistorial(page);
  await page.locator('.hist-fila', { hasText: titulo }).locator('.hist-info').click();
  if (page.viewportSize()!.width >= 1000) await page.locator('#cerrar-historial').click();
}

test.describe('app.js: operaciones lentas tras cambiar de chat', () => {
  test.use({ permitirErroresConsola: true });   // los 500 son provocados a propósito

  test('enviar en el mismo chat conserva el resultado de un guardado de skills pendiente', async ({ page, servidor }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    let soltar!: () => void;
    const puerta = new Promise<void>(r => { soltar = r; });
    await page.route('**/skills-conversacion', async r => {
      await puerta;
      await r.fulfill({ status: 500, json: { error: 'fallo de skills pendiente' } });
    });
    await page.route('**/mensaje', r => r.fulfill({ json: { conv: '1700000000003' } }));
    await page.route('**/ronda', r => r.fulfill({ status: 500, json: { error: 'ronda de prueba' } }));
    await page.goto(`${servidor.url}/?chat=1`);
    await abrirChat(page, 'Plan de migración');
    await clicChip(page, 'claude');
    await page.keyboard.press('Escape');
    const skill = await page.evaluate(async () => {
      const token = document.querySelector('meta[name="chat-token"]')!.getAttribute('content')!;
      return (await (await fetch('/skills', { headers: { 'X-Chat-Token': token } })).json()).skills[0].nombre;
    });
    await page.locator('#skills-pastilla').click();
    await page.locator('#skills-buscar').fill(skill);
    const guardando = page.waitForRequest('**/skills-conversacion');
    await page.locator(`#skills-lista .skill-fila[data-nombre="${skill}"]`).click();
    await guardando;
    await page.locator('#texto').fill('mensaje en el mismo chat');
    await page.locator('#enviar').click();
    await expect(page.locator('#chat')).toContainText('ronda de prueba');
    soltar();
    await expect(page.locator('#skills-pop-error')).toContainText('fallo de skills pendiente');
  });

  test('un /ronda que falla tarde no pinta su aviso en el chat al que cambiaste', async ({ page, servidor }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.route('**/mensaje', r => r.fulfill({ json: { conv: '1700000000003' } }));
    await page.route('**/ronda', async r => {
      await new Promise(x => setTimeout(x, 900));
      await r.fulfill({ status: 500, json: { error: 'roto' } }).catch(() => {});
    });
    await page.goto(`${servidor.url}/?chat=1`);
    await abrirChat(page, 'Plan de migración');
    await clicChip(page, 'claude');
    await page.keyboard.press('Escape');
    await page.locator('#texto').fill('hola');
    await page.locator('#enviar').click();
    await page.locator('#bl-recientes .bl-item-conv', { hasText: 'Notas sueltas' }).click();   // el botón de Historial está bloqueado mientras se envía
    await expect(page.locator('#chat')).toContainText('Apuntes varios');
    await page.waitForTimeout(1500);
    await expect(page.locator('#chat')).not.toContainText('No se pudo iniciar la ronda');
    await expect(page.locator('#texto')).toBeEnabled();
  });

  test('«Nueva conversación» descarta un chat que aún se estaba abriendo', async ({ page, servidor }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`${servidor.url}/?chat=1`);
    await page.route('**/reanudar', async route => {
      await new Promise(r => setTimeout(r, 1000));
      await route.continue().catch(() => {});
    });
    await abrirHistorial(page);
    await page.locator('.hist-fila', { hasText: 'Plan de migración' }).locator('.hist-info').click();
    await page.locator('#cerrar-historial').click();
    await nuevoChat(page);
    await page.waitForTimeout(1500);
    await expect(page.locator('#chat')).not.toContainText('Plan de migración');
  });

  test('un fallo antiguo al guardar skills no se muestra al volver al mismo chat (A → B → A)', async ({ page, servidor }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    let soltar!: () => void;
    const puerta = new Promise<void>(r => { soltar = r; });
    await page.route('**/skills-conversacion', async r => {
      await puerta;
      await r.fulfill({ status: 500, json: { error: 'roto' } }).catch(() => {});
    });
    await page.goto(`${servidor.url}/?chat=1`);
    await abrirChat(page, 'Plan de migración');
    const skill = await page.evaluate(async () => {
      const token = document.querySelector('meta[name="chat-token"]')!.getAttribute('content')!;
      return (await (await fetch('/skills', { headers: { 'X-Chat-Token': token } })).json()).skills[0].nombre;
    });
    await page.locator('#skills-pastilla').click();
    await page.locator('#skills-buscar').fill(skill);
    await page.locator(`#skills-lista .skill-fila[data-nombre="${skill}"]`).click();
    await abrirChat(page, 'Notas sueltas');
    await abrirChat(page, 'Plan de migración');   // de vuelta en A con el mismo id
    await page.locator('#skills-pastilla').click();
    await expect(page.locator('#skills-popover')).toBeVisible();
    soltar();
    await page.waitForTimeout(800);
    await expect(page.locator('#skills-pop-error')).toHaveText('');
  });

  test('un /mensaje que falla tarde no pisa el borrador al volver al mismo chat (A → B → A)', async ({ page, servidor }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    let soltar!: () => void;
    const puerta = new Promise<void>(r => { soltar = r; });
    await page.route('**/mensaje', async r => {
      await puerta;
      await r.fulfill({ status: 500, json: { error: 'roto' } }).catch(() => {});
    });
    await page.goto(`${servidor.url}/?chat=1`);
    await abrirChat(page, 'Plan de migración');
    await clicChip(page, 'claude');
    await page.keyboard.press('Escape');
    await page.locator('#texto').fill('mensaje viejo');
    await page.locator('#enviar').click();
    await page.locator('#bl-recientes .bl-item-conv', { hasText: 'Notas sueltas' }).click();
    await expect(page.locator('#chat')).toContainText('Apuntes varios');
    await page.locator('#bl-recientes .bl-item-conv', { hasText: 'Plan de migración' }).click();
    await expect(page.locator('#chat')).not.toContainText('Apuntes varios');
    await page.locator('#texto').fill('borrador nuevo');
    soltar();
    await page.waitForTimeout(800);
    await expect(page.locator('#texto')).toHaveValue('borrador nuevo');
    await expect(page.locator('#chat')).not.toContainText('No se pudo enviar');
  });
});
