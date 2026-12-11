import fs from 'node:fs';
import path from 'node:path';
import { test, expect } from './servidor-aislado';
import { clicChip, abrirQuien } from './ayudas';

// Modo Delegar con tres «CLIs» simuladas. Claude habla dos veces: primero reparte (plan JSON) y al final integra.
// Los dos ayudantes se esperan con archivos-bandera: solo ven al otro si corren a la vez.
const PLAN = JSON.stringify([
  { tarea: 'Escribir la parte A', departamento: 'Programación', depende_de: [] },
  { tarea: 'Escribir la parte B', departamento: 'Programación', depende_de: [] },
]);

// Los dos constructores deben correr a la vez: sin tope de procesos, o un runner de 4 núcleos los pondría en fila.
test.use({ recursos: 'sin_limites' });

function esperaMutua(yo: string, otro: string, barrera: string) {
  return `
import os, time, pathlib
b = pathlib.Path(${JSON.stringify(barrera)}); b.mkdir(exist_ok=True)
(b / "${yo}.ini").write_text(str(time.time()))
limite = time.time() + 12
while time.time() < limite and not (b / "${otro}.ini").exists():
    time.sleep(0.05)
visto = (b / "${otro}.ini").exists()
time.sleep(2.5)
(b / "${yo}.fin").write_text(str(time.time()))
`;
}

test('Delegar con CLIs distintas: selector, barra de progreso, grafo e integración final', async ({ page, servidor }) => {
  test.setTimeout(60_000);
  const bin = path.join(servidor.carpetaTrabajo, '..', 'bin');
  const barrera = path.join(servidor.carpetaTrabajo, '..', 'barrera');
  const cuenta = path.join(servidor.carpetaTrabajo, '..', 'claude-turnos');

  // Claude: 1.ª llamada = plan; 2.ª = integración (recibe el estado de cada tarea en el prompt).
  fs.writeFileSync(path.join(bin, 'claude'), '#!/usr/bin/env python3\nimport sys, json, os\n' +
    'entrada = sys.stdin.read()\n' +
    `p = ${JSON.stringify(cuenta)}\n` +
    'n = int(open(p).read()) + 1 if os.path.exists(p) else 1\nopen(p, "w").write(str(n))\n' +
    `if n == 1:\n    print(json.dumps({"type":"result","result":${JSON.stringify(PLAN)}}))\n` +
    'else:\n    ok = ("Tarea 1" in entrada) and ("Tarea 2" in entrada)\n' +
    '    print(json.dumps({"type":"result","result":"Integración final. Vi las dos tareas: %s" % ok}))\n', { mode: 0o755 });
  fs.writeFileSync(path.join(bin, 'agy'), '#!/usr/bin/env python3\nimport sys, json\nsys.stdin.read()\n' +
    esperaMutua('gemini', 'codex', barrera) +
    'print(json.dumps({"event":"result","result":{"status":"SUCCESS","response":"Gemini hizo la parte A. Vio al otro: %s" % visto}}))\n', { mode: 0o755 });
  fs.writeFileSync(path.join(bin, 'codex'), '#!/usr/bin/env python3\nimport sys, json\nsys.stdin.read()\n' +
    esperaMutua('codex', 'gemini', barrera) +
    'print(json.dumps({"type":"item.completed","item":{"id":"i1","type":"agent_message","text":"Codex hizo la parte B. Vio al otro: %s" % visto}}))\n' +
    'print(json.dumps({"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":5}}))\n', { mode: 0o755 });

  await page.goto(`${servidor.url}/?chat=1`);
  await clicChip(page, 'claude');
  await clicChip(page, 'gemini');
  await clicChip(page, 'codex');
  await abrirQuien(page);
  await page.locator('#modo').selectOption('delegado');
  await expect(page.locator('#equipo-resumen')).toHaveText('Claude coordina · Gemini ayuda · Codex ayuda.');
  await page.screenshot({ path: 'test-results/delegar-selector.png' });
  await page.locator('#texto').fill('Repartid las partes A y B del módulo.');
  await page.locator('#enviar').click();

  // Con los dos ayudantes en marcha: barra de progreso y grafo.
  await expect.poll(() => fs.existsSync(path.join(barrera, 'gemini.ini')) && fs.existsSync(path.join(barrera, 'codex.ini')),
    { timeout: 20_000 }).toBe(true);
  const barra = page.locator('#barra-ronda');
  await expect(barra).toBeVisible();
  const anchoBarra = await page.locator('#ronda-pasos').evaluate((el) => ({ sc: el.scrollWidth, cl: el.clientWidth }));
  await page.screenshot({ path: 'test-results/delegar-barra.png' });
  const textoPasos = (await page.locator('#ronda-pasos').innerText()).replace(/\s+/g, ' ');
  // El coordinador habla dos veces (reparte e integra): la barra lo muestra al principio y al final, y cuenta 4 turnos.
  expect(textoPasos).toMatch(/Claude.*Gemini.*Codex.*Claude/);
  await expect(page.locator('#ronda-estado')).toHaveText('Turno 1 de 4');
  await expect(page.locator('#ronda-pasos .ronda-paso')).toHaveCount(4);
  expect(anchoBarra.sc).toBeLessThanOrEqual(anchoBarra.cl);

  const [grafo] = await Promise.all([page.waitForEvent('popup'), page.locator('#grafo-btn').click()]);
  await expect(grafo.locator('#modo')).toHaveText('Delegación');
  await expect(grafo.getByRole('button', { name: 'Gemini: Hablando ahora' })).toBeVisible();
  await expect(grafo.getByRole('button', { name: 'Codex: Hablando ahora' })).toBeVisible();
  await grafo.locator('#ver-dependencias').click();
  await expect(grafo.locator('#dependencias')).toContainText('Integra: tareas 1 y 2');
  await expect(grafo.locator('#dependencias .dependencia').last().locator('.fuentes .boton')).toHaveCount(2);
  await grafo.screenshot({ path: 'test-results/delegar-grafo-en-curso.png' });
  await grafo.setViewportSize({ width: 390, height: 844 });
  expect(await grafo.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await grafo.screenshot({ path: 'test-results/delegar-grafo-movil.png', fullPage: true });
  await grafo.close();

  // Resultado: los ayudantes corrieron a la vez y el coordinador integró viendo las dos tareas.
  await expect(page.locator('#chat')).toContainText('Integración final. Vi las dos tareas: True', { timeout: 40_000 });
  // El plan JSON se enseña como tarjeta, no en bruto
  await expect(page.locator('#chat .plan-tarjeta')).toHaveCount(1);
  await expect(page.locator('#chat .plan-tarjeta .plan-tarea')).toHaveCount(2);
  await expect(page.locator('#chat .plan-tarjeta')).toContainText('Escribir la parte A');
  await expect(page.locator('#chat')).not.toContainText('"depende_de"');
  await expect(page.locator('#chat')).toContainText('Gemini hizo la parte A. Vio al otro: True');
  await expect(page.locator('#chat')).toContainText('Codex hizo la parte B. Vio al otro: True');
  expect(fs.readFileSync(cuenta, 'utf-8')).toBe('2');
  const t = (n: string) => Number(fs.readFileSync(path.join(barrera, n), 'utf-8'));
  expect(t('gemini.ini')).toBeLessThan(t('codex.fin'));
  expect(t('codex.ini')).toBeLessThan(t('gemini.fin'));
});
