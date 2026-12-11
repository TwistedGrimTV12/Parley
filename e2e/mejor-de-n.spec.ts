import fs from 'node:fs';
import path from 'node:path';
import { test, expect } from './servidor-aislado';
import { abrirQuien, clicChip } from './ayudas';

test.use({ permitirErroresConsola: true });

test('compara dos propuestas y exige confirmar los archivos en conflicto', async ({ page, servidor }) => {
  const errores: string[] = [];
  page.on('console', msg => { if (msg.type() === 'error') errores.push(msg.text()); });
  const equipo = ['claude', 'gemini'];
  const propuestas = equipo.map(ia => ({ ia, cambios: [{ ruta: ia + '.txt', estado: 'nuevo' }] }));
  const intentos: unknown[] = [];
  await page.route('**/estado*', r => r.fulfill({ json: { claude: true, gemini: true, config: {}, uso: {} } }));
  await page.route('**/mejor-de-n', async r => {
    const tarea = r.request().postDataJSON();
    expect(tarea).toMatchObject({ proyecto: 'demo', ias: equipo, texto: 'Preparar ejemplo' });
    expect(tarea.conv).toBeTruthy();
    await r.fulfill({ json: { id: 'ejemplo', ok: true } });
  });
  await page.route('**/ronda/eventos?*', r => r.fulfill({
    body: [JSON.stringify({ t: 'mejor_de_n_listo', id: 'ejemplo', propuestas }), '{"t":"ronda_fin"}', ''].join('\n'),
  }));
  await page.route('**/mejor-de-n/diff?*', r => r.fulfill({ json: { antes: '', despues: 'Mi propuesta' } }));
  await page.route('**/mejor-de-n/aplicar', r => {
    const datos = r.request().postDataJSON();
    intentos.push(datos);
    return datos.forzar ? r.fulfill({ json: { ok: true } }) : r.fulfill({ status: 409, json: { conflictos: ['claude.txt'] } });
  });
  await page.goto(servidor.url + '/?chat=1');
  await abrirQuien(page);
  for (const ia of equipo) await clicChip(page, ia);
  await page.locator('#texto').fill('/mejor-de-n');
  await page.locator('#texto').press('Enter');
  await expect(page.locator('#proyecto-n')).toBeFocused();
  await page.locator('#proyecto-n').fill('demo');
  await page.locator('#texto').fill('Preparar ejemplo');
  await page.locator('#enviar').click();
  const tarjeta = page.locator('.acciones-propuestas');
  await expect(tarjeta.locator('section')).toHaveCount(2);
  await tarjeta.getByRole('button', { name: /claude\.txt/ }).click();
  await expect(tarjeta.locator('.dv').first()).toContainText('Mi propuesta');
  await expect(tarjeta.locator('.dv-mas').first()).toContainText('Mi propuesta');
  await tarjeta.screenshot({ path: test.info().outputPath('comparacion.png') });
  await tarjeta.getByRole('button', { name: 'Aplicar esta' }).first().click();
  await expect(page.getByRole('status').filter({hasText:'Cambiaste en el proyecto'})).toContainText('claude.txt');
  expect(intentos).toHaveLength(1);
  await tarjeta.getByText('Sobrescribir con Claude').click();
  await expect(page.getByText('Propuesta de Claude aplicada')).toBeVisible();
  await expect(page.locator('.tarjeta-propuestas')).toHaveClass(/tp-aplicada/);
  expect(errores).toEqual(['Failed to load resource: the server responded with a status of 409 (Conflict)']);
  expect(intentos[1]).toEqual({ id: 'ejemplo', ia: 'claude', forzar: true });
});

test('solo la propuesta elegida llega a la carpeta del proyecto', async ({ page, servidor }) => {
  const proyecto = path.join(servidor.carpetaTrabajo, 'demo');
  fs.mkdirSync(proyecto);
  fs.writeFileSync(path.join(proyecto, 'imagen.bin'), Buffer.alloc(3));
  await page.goto(servidor.url + '/?chat=1');
  const ids: string[] = [];
  for (const nombre of ['Alfa', 'Beta']) {
    const programa = path.join(servidor.carpetaTrabajo, nombre + '.py');
    const binario = nombre === 'Alfa' ? "Path('imagen.bin').write_bytes(bytes(8))\n" : "";
    fs.writeFileSync(programa, "from pathlib import Path\n" + binario + "Path('" + nombre + ".txt').write_text('propuesta')\nprint('Listo')\n");
    const id = await page.evaluate(async datos => {
      const { ia } = await (window as any).post('/ias/agregar', datos);
      return ia.id;
    }, { nombre, comando: 'python3 ' + programa, entrada: 'stdin' });
    ids.push(id);
  }
  await page.reload();
  for (const ia of ids) await clicChip(page, ia);
  await page.locator('#modo').selectOption('mejor-de-n');
  await page.locator('#proyecto-n').fill('demo');
  await page.locator('#texto').fill('Crea tu archivo');
  await page.locator('#enviar').click();
  const alfa = page.locator('.propuestas-n section').filter({ hasText: 'Alfa.txt' });
  await expect(page.locator('.propuestas-n')).toContainText('Beta.txt');
  const tarjeta = alfa.locator('xpath=ancestor::*[contains(@class,"acciones-propuestas")]/..');
  await expect(tarjeta.getByRole('status').filter({hasText: 'Sin aislamiento'})).toContainText('Alfa, Beta');
  await alfa.getByRole('button', { name: /imagen\.bin/ }).click();
  await expect(alfa.locator('.dv')).toContainText('Antes: 3 B → Después: 8 B');
  await expect(alfa.locator('.dv')).toContainText('No se puede revisar el contenido');
  await tarjeta.screenshot({path: test.info().outputPath('avisos.png')});
  expect(fs.readdirSync(proyecto)).toEqual(['imagen.bin']);
  fs.writeFileSync(path.join(proyecto, 'Alfa.txt'), 'cambio local');
  await alfa.getByRole('button', {name: 'Aplicar esta'}).click();
  await expect(tarjeta.getByRole('status').filter({hasText: 'Cambiaste en el proyecto'})).toContainText('Alfa.txt');
  expect(fs.readFileSync(path.join(proyecto, 'Alfa.txt'), 'utf8')).toBe('cambio local');
  await alfa.getByText('Sobrescribir con Alfa').click();
  await expect(page.getByText('Propuesta de Alfa aplicada')).toBeVisible();
  expect(fs.readdirSync(proyecto)).toEqual(['Alfa.txt', 'imagen.bin']);
  expect(fs.readFileSync(path.join(proyecto, 'imagen.bin'))).toEqual(Buffer.alloc(8));
  expect(fs.readFileSync(path.join(proyecto, 'Alfa.txt'), 'utf8')).toBe('propuesta');
});
