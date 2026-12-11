import fs from 'node:fs';
import path from 'node:path';
import { test, expect } from './servidor-aislado';
import { clicChip, abrirQuien } from './ayudas';

// Tres «CLIs» distintas, una por proveedor y con su formato real de salida. Los dos constructores se esperan
// con archivos-bandera: solo cuentan «vi al otro» si el proceso del otro seguía vivo a la vez.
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
time.sleep(2.5)   # margen para mirar el grafo con los dos «Hablando»
(b / "${yo}.fin").write_text(str(time.time()))
`;
}

test('Colmena con CLIs distintas: dos constructores corren a la vez y el grafo lo muestra', async ({ page, servidor }) => {
  test.setTimeout(60_000);
  const bin = path.join(servidor.carpetaTrabajo, '..', 'bin');
  const barrera = path.join(servidor.carpetaTrabajo, '..', 'barrera');

  // Claude (planificador): devuelve el plan en su formato stream-json.
  fs.writeFileSync(path.join(bin, 'claude'), '#!/usr/bin/env python3\nimport sys, json\nsys.stdin.read()\n' +
    `print(json.dumps({"type":"result","result":${JSON.stringify(PLAN)}}))\n`, { mode: 0o755 });
  // Gemini (agy): formato {"event":"result",...}.
  fs.writeFileSync(path.join(bin, 'agy'), '#!/usr/bin/env python3\nimport sys, json\nsys.stdin.read()\n' +
    esperaMutua('gemini', 'codex', barrera) +
    'print(json.dumps({"event":"result","result":{"status":"SUCCESS","response":"Gemini hizo la parte A. Vio al otro: %s" % visto}}))\n', { mode: 0o755 });
  // Codex: formato JSONL de eventos.
  fs.writeFileSync(path.join(bin, 'codex'), '#!/usr/bin/env python3\nimport sys, json\nsys.stdin.read()\n' +
    esperaMutua('codex', 'gemini', barrera) +
    'print(json.dumps({"type":"item.completed","item":{"id":"i1","type":"agent_message","text":"Codex hizo la parte B. Vio al otro: %s" % visto}}))\n' +
    'print(json.dumps({"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":5}}))\n', { mode: 0o755 });

  await page.goto(`${servidor.url}/?chat=1`);
  await clicChip(page, 'claude');
  await clicChip(page, 'gemini');
  await clicChip(page, 'codex');
  await abrirQuien(page);
  await page.locator('#modo').selectOption('colmena');
  await expect(page.locator('#equipo-resumen')).toHaveText('Claude planifica · Gemini construye · Codex construye.');
  await page.screenshot({ path: 'test-results/colmena-selector.png' });
  await page.locator('#texto').fill('Haced las partes A y B del módulo.');
  await page.locator('#enviar').click();

  // Con los dos trabajando, el grafo debe mostrarlos «Hablando» y en la misma oleada.
  await expect.poll(() => fs.existsSync(path.join(barrera, 'gemini.ini')) && fs.existsSync(path.join(barrera, 'codex.ini')),
    { timeout: 20_000 }).toBe(true);
  const [grafo] = await Promise.all([page.waitForEvent('popup'), page.locator('#grafo-btn').click()]);
  await expect(grafo.locator('#modo')).toHaveText('Colmena (tareas a la vez)');
  await expect(grafo.locator('#flujo .nodo', { hasText: 'a la vez' })).toHaveCount(2);
  await expect(grafo.getByRole('button', { name: 'Gemini: Hablando ahora' })).toBeVisible();
  await expect(grafo.getByRole('button', { name: 'Codex: Hablando ahora' })).toBeVisible();
  await expect(grafo.locator('#flujo .nodo', { hasText: 'a la vez' }).first()).not.toContainText('A La Vez');
  await grafo.screenshot({ path: 'test-results/colmena-grafo-en-curso.png' });
  await grafo.setViewportSize({ width: 390, height: 844 });
  expect(await grafo.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await grafo.screenshot({ path: 'test-results/colmena-grafo-movil.png', fullPage: true });
  await grafo.close();

  // Resultado final en el chat: cada uno vio al otro en marcha (si fueran en serie, uno no vería al otro).
  // El plan JSON se enseña como tarjeta, no en bruto
  await expect(page.locator('#chat .plan-tarjeta')).toHaveCount(1);
  await expect(page.locator('#chat .plan-tarjeta .plan-tarea')).toHaveCount(2);
  await expect(page.locator('#chat .plan-tarjeta')).toContainText('Escribir la parte A');
  await expect(page.locator('#chat')).not.toContainText('"depende_de"');
  await expect(page.locator('#chat')).toContainText('Gemini hizo la parte A. Vio al otro: True', { timeout: 30_000 });
  await expect(page.locator('#chat')).toContainText('Codex hizo la parte B. Vio al otro: True');
  const t = (n: string) => Number(fs.readFileSync(path.join(barrera, n), 'utf-8'));
  expect(t('gemini.ini')).toBeLessThan(t('codex.fin'));
  expect(t('codex.ini')).toBeLessThan(t('gemini.fin'));
});
