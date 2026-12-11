import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { test, expect } from './servidor-aislado';
import { clicChip } from './ayudas';

test.use({ permitirErroresConsola: true });

function git(repo: string, ...args: string[]) {
  return execFileSync('git', ['-C', repo, ...args], { encoding: 'utf8' }).trim();
}

function crearRepo(carpeta: string) {
  fs.mkdirSync(carpeta, { recursive: true });
  git(carpeta, 'init', '-q', '-b', 'main');
  git(carpeta, 'config', 'user.name', 'Prueba');
  git(carpeta, 'config', 'user.email', 'prueba@example.com');
  fs.writeFileSync(path.join(carpeta, 'README.md'), 'Hola\nmundo\n');
  git(carpeta, 'add', '.');
  git(carpeta, 'commit', '-q', '-m', 'inicio');
}

async function agregarIa(page, servidor, nombre: string, codigo: string) {
  const programa = path.join(servidor.carpetaTrabajo, nombre + '.py');
  fs.writeFileSync(programa, 'from pathlib import Path\n' + codigo + "print('Listo')\n");
  return page.evaluate(async datos => {
    const { ia } = await (window as any).post('/ias/agregar', datos);
    return ia.id;
  }, { nombre, comando: 'python3 ' + programa, entrada: 'stdin' });
}

test('la IA trabaja en su rama y el commit solo se hace al aprobarlo', async ({ page, servidor }) => {
  const repo = path.join(servidor.carpetaTrabajo, 'demo');
  crearRepo(repo);
  await page.goto(servidor.url + '/?chat=1');
  const ia = await agregarIa(page, servidor, 'Obrera',
    "Path('README.md').write_text('Hola\\nParley\\n')\nPath('nuevo.txt').write_text('creado en la rama')\n");
  await page.reload();
  await clicChip(page, ia);
  await page.locator('#modo').selectOption('libre');

  // Primer mensaje: crea la conversación (sin espacio aún, la IA no hace nada en el repo porque su cwd es TRABAJO)
  await page.locator('#texto').fill('/rama');
  await page.locator('#texto').press('Enter');
  await expect(page.getByText('Escribe un mensaje primero')).toBeVisible();

  // Con conversación: /rama abre el formulario
  await page.evaluate(async () => {
    const d = await (window as any).post('/mensaje', { texto: 'Arregla el README' });
    (window as any).fijarConv(d.conv);
  });
  await page.locator('#texto').fill('/rama');
  await page.locator('#texto').press('Enter');
  const panel = page.locator('#espacio-git');
  await expect(panel.locator('#eg-proyecto')).toBeFocused();
  await panel.locator('#eg-proyecto').fill('demo');
  await panel.locator('#eg-nombre').fill('Arreglar README');
  await panel.getByRole('button', { name: 'Crear rama' }).click();
  await expect(panel.locator('.eg-rama')).toHaveText(/^parley\/arreglar-readme-[0-9a-f]{6}$/);
  const rama = (await panel.locator('.eg-rama').textContent())!;
  await expect(panel.locator('.eg-resumen')).toHaveText('Sin cambios pendientes');

  // Ronda normal: la IA escribe en el worktree, no en la copia del usuario
  await page.locator('#texto').fill('Hazlo');
  await page.locator('#enviar').click();
  await expect(panel.locator('.eg-resumen')).toHaveText('2 archivos · 1 nuevo sin commit', { timeout: 15_000 });
  expect(fs.readFileSync(path.join(repo, 'README.md'), 'utf8')).toBe('Hola\nmundo\n');
  expect(fs.existsSync(path.join(repo, 'nuevo.txt'))).toBe(false);
  await expect(panel).toHaveAttribute('data-estado', 'cambios');

  await panel.getByRole('button', { name: 'Revisar y entregar' }).click();
  await panel.getByRole('button', { name: /README\.md/ }).click();
  await expect(panel.locator('.dv-menos')).toContainText('mundo');
  await expect(panel.locator('.dv-mas')).toContainText('Parley');
  await expect(panel.locator('.dv-resumen')).toContainText('+1');

  // Sin mensaje no se puede hacer commit; con mensaje sí, y queda en la rama
  const commit = panel.getByRole('button', { name: 'Hacer commit' });
  await expect(commit).toBeDisabled();
  await panel.locator('#eg-mensaje').fill('docs: saluda a Parley');
  await commit.click();
  await expect(panel.locator('.eg-resumen')).toHaveText('Sin cambios pendientes · 1 commit');
  expect(git(repo, 'log', '-1', '--format=%s', rama)).toBe('docs: saluda a Parley');
  expect(git(repo, 'log', '-1', '--format=%s', 'main')).toBe('inicio');
  await expect(panel.locator('.eg-commits')).toContainText('docs: saluda a Parley');
  await expect(panel).toHaveAttribute('data-estado', 'listo');
  // Sin remoto no se ofrece subir
  await expect(panel).toContainText('no tiene un remoto «origin»');

  // Cerrar y borrar la rama: dos pasos
  await panel.getByRole('button', { name: 'Cerrar espacio' }).click();
  await panel.locator('#eg-borrar-rama').check();
  await panel.getByRole('button', { name: 'Cerrar', exact: true }).click();
  await expect(panel).toBeHidden();
  expect(git(repo, 'branch', '--list', rama)).toBe('');
  expect(git(repo, 'worktree', 'list').split('\n')).toHaveLength(1);
});

test('capturas del panel de rama y de la comparación', async ({ page, servidor }) => {
  const repo = path.join(servidor.carpetaTrabajo, 'demo');
  crearRepo(repo);
  await page.goto(servidor.url + '/?chat=1');
  const conv = await page.evaluate(async () => {
    const d = await (window as any).post('/mensaje', { texto: 'Capturas' });
    (window as any).fijarConv(d.conv);
    await (window as any).post('/espacio-git', { conv: d.conv, proyecto: 'demo', nombre: 'Capturas' });
    return d.conv;
  });
  const espacio = await page.evaluate(async c => (await (window as any).get('/espacio-git?conv=' + c)).espacio, conv);
  fs.writeFileSync(path.join(espacio.ruta, 'README.md'), 'Hola\nmundo\ncon un cambio\n');
  fs.writeFileSync(path.join(espacio.ruta, 'docs.md'), '# Docs\n');
  await page.evaluate(() => (window as any).espacioGit.refrescar());
  const panel = page.locator('#espacio-git');
  await panel.getByRole('button', { name: 'Revisar y entregar' }).click();
  await panel.getByRole('button', { name: /README\.md/ }).click();
  await expect(panel.locator('.diff-plegable.abierta')).toBeVisible();
  for (const tema of ['dark', 'light'] as const) {
    await page.emulateMedia({ colorScheme: tema, reducedMotion: 'reduce' });
    for (const ancho of [1440, 390]) {
      await page.setViewportSize({ width: ancho, height: 900 });
      await page.waitForTimeout(150);
      await page.screenshot({ path: test.info().outputPath(`rama-${tema}-${ancho}.png`) });
    }
  }
  // tarjeta de Mejor de N simulada con el mismo visor (panel de rama plegado para no quitarle sitio)
  await panel.getByRole('button', { name: 'Ocultar' }).click();
  await page.route('**/mejor-de-n/diff?*', r => r.fulfill({ json: { antes: 'a\nb\nc\n', despues: 'a\nB\nc\nd\n' } }));
  await page.evaluate(() => {
    (window as any).pintarPropuestas({ id: 'x', avisoAislamiento: '', propuestas: [
      { ia: 'claude', cambios: [{ ruta: 'src/app.js', estado: 'modificado' }, { ruta: 'nuevo.md', estado: 'nuevo' }] },
      { ia: 'gemini', cambios: [{ ruta: 'src/app.js', estado: 'modificado' }, { ruta: 'viejo.md', estado: 'borrado' }] },
    ] }, (window as any).CONV);
  });
  const tarjeta = page.locator('.tarjeta-propuestas').last();
  await tarjeta.getByRole('button', { name: /src\/app\.js/ }).first().click();
  await expect(tarjeta.locator('.dv-mas').first()).toContainText('B');
  for (const tema of ['dark', 'light'] as const) {
    await page.emulateMedia({ colorScheme: tema, reducedMotion: 'reduce' });
    for (const ancho of [1440, 390]) {
      await page.setViewportSize({ width: ancho, height: 900 });
      await page.waitForTimeout(150);
      await tarjeta.scrollIntoViewIfNeeded();
      await tarjeta.screenshot({ path: test.info().outputPath(`mejor-de-n-${tema}-${ancho}.png`) });
    }
  }
});
