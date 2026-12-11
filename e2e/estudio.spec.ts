import fs from 'node:fs';
import path from 'node:path';
import { test, expect, ServidorAislado } from './servidor-aislado';
import type { Page } from '@playwright/test';

// Modo Estudiante con IAs falsas (scripts de Python registrados como IAs propias): no gasta cupo.
test.use({ permitirErroresConsola: true });

const TEMARIO = [{
  titulo: 'Qué es el agua',
  resumen: 'Resumen de la primera lección.',
  citas: [{ archivo: 'curso/apuntes.md', desde: 2, hasta: 3 }],
}];

async function prepararCarpeta(servidor: ServidorAislado) {
  const curso = path.join(servidor.carpetaTrabajo, 'curso');
  fs.mkdirSync(curso);
  fs.writeFileSync(path.join(curso, 'apuntes.md'), '# Apuntes\nEl agua hierve a 100 °C.\nCongela a 0 °C.\nFin.\n');
  const scripts = path.dirname(servidor.carpetaTrabajo);   // fuera de la carpeta de trabajo: no sale en el selector
  const ok = path.join(scripts, 'ia-estudio-ok.py');
  fs.writeFileSync(ok, `import sys, json\nsys.stdin.read()\nprint(json.dumps(${JSON.stringify(TEMARIO)}))\n`);
  const lenta = path.join(scripts, 'ia-estudio-lenta.py');
  fs.writeFileSync(lenta, 'import sys, time\nsys.stdin.read()\ntime.sleep(60)\n');
  return { ok, lenta };
}

async function registrarIa(page: Page, nombre: string, script: string) {
  await page.evaluate(async datos => { await (window as any).post('/ias/agregar', datos); },
    { nombre, comando: 'python3 ' + script, entrada: 'stdin' });
}

async function abrirEstudio(page: Page) {
  const abrir = page.locator('#bl-abrir');
  if (await abrir.isVisible()) await abrir.click();
  await page.locator('#bl-estudio').click();
  await expect(page.locator('#estudio')).toBeVisible();
  await expect(page.locator('#est-carpeta option[value="curso"]')).toHaveCount(1);
}

test('crea una ruta, avisa la cobertura y muestra la cita copiada por el servidor', async ({ page, servidor }) => {
  const { ok } = await prepararCarpeta(servidor);
  await page.goto(servidor.url + '/?chat=1');
  await registrarIa(page, 'Falsa', ok);
  await page.reload();
  await abrirEstudio(page);
  await page.locator('#est-carpeta').selectOption('curso');
  await page.locator('#est-ia').selectOption({ label: 'Falsa' });
  await page.getByRole('button', { name: 'Crear ruta de estudio' }).click();

  await expect(page.locator('#estudio-titulo')).toHaveText('curso');
  await expect(page.locator('.est-cobertura')).toContainText('Leídos 1 de 1 archivos');
  await expect(page.locator('.est-cobertura-parcial')).toHaveCount(0);
  const leccion = page.locator('.est-leccion');
  await expect(leccion).toHaveCount(1);
  await expect(leccion.locator('h3')).toHaveText('1. Qué es el agua');
  await expect(leccion.locator('figcaption')).toContainText('curso/apuntes.md · líneas 2-3');
  await expect(leccion.locator('pre')).toHaveText('El agua hierve a 100 °C.\nCongela a 0 °C.');
  await page.locator('#estudio').screenshot({ path: test.info().outputPath('leccion.png') });

  // La ruta queda guardada y la lista la muestra con su cobertura.
  await page.locator('#estudio-volver').click();
  const guardada = page.locator('.est-ruta');
  await expect(guardada).toHaveCount(1);
  await expect(guardada).toContainText('1 lecciones');
  await expect(guardada).toContainText('Leídos 1 de 1 archivos');
  await guardada.click();
  await expect(page.locator('.est-leccion h3')).toHaveText('1. Qué es el agua');
});

test('⏹ Parar detiene la preparación y deja la pantalla usable sin ruta nueva', async ({ page, servidor }) => {
  const { lenta } = await prepararCarpeta(servidor);
  await page.goto(servidor.url + '/?chat=1');
  await registrarIa(page, 'Lenta', lenta);
  await page.reload();
  await abrirEstudio(page);
  await page.locator('#est-carpeta').selectOption('curso');
  await page.locator('#est-ia').selectOption({ label: 'Lenta' });
  // Retiene la petición: simula un servidor que aún lee la carpeta y no ha mandado el id de la conversación.
  let soltar!: () => void;
  const retenida = new Promise<void>(r => { soltar = r; });
  await page.route('**/estudio/crear', async route => { await retenida; await route.continue(); });
  await page.getByRole('button', { name: 'Crear ruta de estudio' }).click();

  await expect(page.locator('.est-estado')).toContainText('Leyendo la carpeta');
  await expect(page.locator('.est-parar')).toBeVisible();
  await expect(page.locator('.est-parar')).toBeDisabled();   // sin id, ⏹ no podría parar nada
  soltar();

  await expect(page.locator('.est-estado')).toContainText('La IA está armando el temario');
  // Cerrar y reabrir el panel redibuja el formulario: la carpeta elegida no se pierde.
  await page.locator('#estudio-cerrar').click();
  await page.locator('#bl-estudio').click();
  await expect(page.locator('#est-carpeta')).toHaveValue('curso');
  await expect(page.locator('#est-carpeta')).toBeDisabled();
  const parar = page.locator('.est-parar');
  await expect(parar).toBeVisible();
  await expect(parar).toBeEnabled();
  await parar.click();

  await expect(page.getByRole('button', { name: 'Crear ruta de estudio' })).toBeEnabled();
  await expect(page.locator('.est-parar')).toBeHidden();
  await expect(page.locator('.est-ruta')).toHaveCount(0);
  await expect(page.locator('.est-vacio')).toBeVisible();
  const aviso = page.locator('.toast', { hasText: 'Se detuvo la preparación de la ruta' });
  await expect(aviso).toBeVisible();
  await expect(aviso).toHaveClass(/toast-aviso/);   // lo pidió el usuario: no es un error
  await expect(page.locator('#est-carpeta')).toHaveValue('curso');
});

test('con más de 60 archivos avisa que la IA no vio toda la carpeta', async ({ page, servidor }) => {
  const curso = path.join(servidor.carpetaTrabajo, 'curso');
  fs.mkdirSync(curso);
  for (let i = 1; i <= 61; i++) {
    const n = String(i).padStart(2, '0');
    fs.writeFileSync(path.join(curso, `tema-${n}.md`), `# Tema ${n}\nContenido del tema ${n}.\nOtra línea.\n`);
  }
  // IA falsa: cita el primer archivo que aparezca en el índice que recibe, sea cual sea el reparto.
  const script = path.join(path.dirname(servidor.carpetaTrabajo), 'ia-estudio-parcial.py');
  fs.writeFileSync(script, [
    'import sys, json, re',
    'texto = sys.stdin.read()',
    "m = re.search(r'curso/tema-\\d+\\.md', texto)",
    "print(json.dumps([{'titulo': 'Tema', 'resumen': 'Resumen.', 'citas': [{'archivo': m.group(0), 'desde': 1, 'hasta': 2}]}]))",
    '',
  ].join('\n'));
  await page.goto(servidor.url + '/?chat=1');
  await registrarIa(page, 'Parcial', script);
  await page.reload();
  await abrirEstudio(page);
  await page.locator('#est-carpeta').selectOption('curso');
  await page.locator('#est-ia').selectOption({ label: 'Parcial' });
  await page.getByRole('button', { name: 'Crear ruta de estudio' }).click();

  await expect(page.locator('#estudio-titulo')).toHaveText('curso');
  await expect(page.locator('.est-cobertura-parcial')).toContainText('Leídos 60 de 61 archivos');
  await page.locator('#estudio-volver').click();
  await expect(page.locator('.est-ruta')).toContainText('Leídos 60 de 61 archivos');
});

test('una ruta guardada antes del aviso de cobertura se abre y dice que la cobertura es desconocida', async ({ page, servidor }) => {
  // Ruta «antigua»: el JSON no trae `cobertura`. El servidor guarda las rutas en <programa>/estudio.
  const carpetaRutas = path.join(path.dirname(servidor.carpetaTrabajo), 'programa', 'estudio');
  fs.mkdirSync(carpetaRutas, { recursive: true });
  fs.writeFileSync(path.join(carpetaRutas, 'abc123def456.json'), JSON.stringify({
    id: 'abc123def456', carpeta: 'curso', ia: 'Claude', creada: Math.floor(Date.now() / 1000) - 3600,
    lecciones: [{ n: 1, titulo: 'Lección vieja', resumen: 'Resumen antiguo.', citas: [] }],
  }));
  await page.goto(servidor.url + '/?chat=1');
  const abrir = page.locator('#bl-abrir');
  if (await abrir.isVisible()) await abrir.click();
  await page.locator('#bl-estudio').click();

  await expect(page.locator('.est-ruta')).toHaveCount(1);
  await expect(page.locator('.est-ruta')).toContainText('Cobertura desconocida');
  await page.locator('.est-ruta').click();
  await expect(page.locator('.est-cobertura')).toContainText('Cobertura desconocida');
  await expect(page.locator('.est-cobertura-parcial')).toHaveCount(0);
  await expect(page.getByText('Lección vieja')).toBeVisible();
});
