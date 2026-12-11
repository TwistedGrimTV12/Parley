// Un plan que el servidor rechaza (tareas de más, dependencia inválida) no debe parecer válido en el chat.
import fs from 'node:fs';
import path from 'node:path';
import { test, expect } from './servidor-aislado';
import { clicChip, abrirQuien } from './ayudas';

const casos: Record<string, any[]> = {
  tareasDeMas: [
    { tarea: 'Parte A', departamento: 'Programación', depende_de: [] },
    { tarea: 'Parte B', departamento: 'Programación', depende_de: [] },
    { tarea: 'Parte C', departamento: 'Programación', depende_de: [] },
  ],
  depMala: [
    { tarea: 'Parte A', departamento: 'Programación', depende_de: [2] },
    { tarea: 'Parte B', departamento: 'Programación', depende_de: [] },
  ],
};
for (const [nombre, plan] of Object.entries(casos)) {
  test(`plan rechazado: ${nombre}`, async ({ page, servidor }) => {
    test.setTimeout(40_000);
    const bin = path.join(servidor.carpetaTrabajo, '..', 'bin');
    const cuenta = path.join(servidor.carpetaTrabajo, '..', 'claude-turnos');
    fs.writeFileSync(path.join(bin, 'claude'), '#!/usr/bin/env python3\nimport sys, json, os\nsys.stdin.read()\n' +
      `p = ${JSON.stringify(cuenta)}\nn = int(open(p).read()) + 1 if os.path.exists(p) else 1\nopen(p, "w").write(str(n))\n` +
      `print(json.dumps({"type":"result","result":${JSON.stringify(JSON.stringify(plan))}}))\n`, { mode: 0o755 });
    for (const b of ['agy', 'codex']) fs.writeFileSync(path.join(bin, b), '#!/usr/bin/env python3\nraise SystemExit("no debe llamarse")\n', { mode: 0o755 });
    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'claude'); await clicChip(page, 'gemini'); await clicChip(page, 'codex');
    await abrirQuien(page);
    await page.locator('#modo').selectOption('delegado');
    await page.locator('#texto').fill('Repartid.');
    await page.locator('#enviar').click();
    await expect(page.locator('#chat')).toContainText('⚠️', { timeout: 20_000 });
    await expect(page.locator('#chat .plan-tarjeta')).toHaveCount(1);
    expect(fs.readFileSync(cuenta, 'utf-8')).toBe('1');   // sin turno de integración
    await expect(page.locator("#chat .plan-tarjeta.rechazado .plan-titulo")).toContainText("rechazado");
    // Al recargar, el plan guardado sigue marcado como rechazado.
    await page.reload();
    await expect(page.locator('#chat .plan-tarjeta')).toHaveCount(1, { timeout: 10_000 });
    await expect(page.locator("#chat .plan-tarjeta.rechazado .plan-titulo")).toContainText("rechazado");
  });
}
