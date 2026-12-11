import fs from 'node:fs';
import path from 'node:path';
import { test, expect } from './servidor-aislado';
import { abrirAjustes, abrirQuien } from './ayudas';

test('las consultas locales y el límite funcionan en un chat vacío', async ({page, servidor}) => {
  let rondas = 0;
  page.on('request', r => { if (new URL(r.url()).pathname === '/ronda') rondas++; });
  await page.goto(servidor.url + '/?chat=1');
  await abrirAjustes(page);
  await page.locator('#cupo-limite').fill('0');
  await page.locator('#cupo-guardar').click();
  await expect(page.locator('#cupo-estado')).toContainText('0 de 0');
  await page.locator('[aria-labelledby="titulo-cupo"]').screenshot({path: test.info().outputPath('cupo.png')});
  await page.locator('#cerrar-ajustes').click();
  for (const [cmd, respuesta] of [['costo','0 de 0'], ['contexto','aún no tiene mensajes'], ['tareas','No hay turnos activos'], ['doctor','git']]) {
    await page.locator('#texto').fill('/' + cmd);
    await page.locator('#texto').press('Enter');
    await expect(page.locator('#chat .msg').last()).toContainText(new RegExp(respuesta, 'i'));
  }
  expect(rondas).toBe(0);
});

test('Detener corta un programa local y el cupo impide su segundo arranque', async ({page, servidor}) => {
  test.setTimeout(55000);
  const script = path.join(servidor.carpetaTrabajo, 'prueba.py');
  const marca = path.join(servidor.carpetaTrabajo, 'arranques');
  fs.writeFileSync(script, `import os, signal, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open(${JSON.stringify(marca)}, 'a') as f: print(os.getpid(), file=f)
time.sleep(35)
`);
  await page.goto(servidor.url + '/?chat=1');
  await abrirAjustes(page);
  await page.locator('#cupo-limite').fill('1');
  await page.locator('#cupo-guardar').click();
  await expect(page.locator('#cupo-estado')).toContainText('0 de 1');
  await page.locator('#agregar-ia').click();
  const editor = page.locator('#editor-ia');
  await editor.getByLabel('Nombre').fill('Proceso local');
  await editor.getByLabel('Comando', {exact:true}).fill('python3 ' + script);
  await editor.getByLabel('Entrada del mensaje').selectOption('stdin');
  await editor.getByLabel('Plan').selectOption('pago');
  await editor.getByRole('button', {name:'Guardar'}).click();
  await expect(editor).toBeHidden();
  await page.locator('#cerrar-ajustes').click();
  await abrirQuien(page);
  await page.locator('.quien-chip').filter({hasText:'Proceso local'}).click();
  await page.locator('#texto').fill('Primer intento');
  await page.locator('#enviar').click();
  await expect(page.locator('.aviso-silencio')).toBeVisible({timeout:22000});
  const pid = Number(fs.readFileSync(marca,'utf8').trim());
  await page.locator('#parar').click();
  await expect.poll(() => {
    try { process.kill(pid, 0); return false; } catch { return true; }
  }, {timeout:1900, intervals:[40]}).toBeTruthy();
  await expect(page.locator('.aviso-silencio')).toHaveCount(0);
  await page.locator('#texto').fill('Segundo intento');
  await page.locator('#enviar').click();
  await expect(page.locator('#chat')).toContainText('el cupo de llamadas de pago está agotado');
  expect(fs.readFileSync(marca,'utf8').trim()).toBe(String(pid));
  await abrirAjustes(page);
  await page.locator('#cupo-reiniciar').click();
  await page.locator('#cupo-confirmar').click();
  await expect(page.locator('#cupo-estado')).toContainText('0 de 1');
});
