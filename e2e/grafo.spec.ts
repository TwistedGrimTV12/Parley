import fs from 'node:fs';
import path from 'node:path';
import { abrirQuien, clicChip } from './ayudas';
import type { Page } from '@playwright/test';
import { test, expect } from './servidor-aislado';

test.use({ launchOptions: { args: ['--disable-gpu'] } });

type Nodo = Record<string, unknown>;

function nodo(n: number, ia: string, nombre: string, extra: Nodo = {}): Nodo {
  return {
    n, ia, nombre, rol: '', estado: 'ok', segundos: 4.2, continuaciones: 0,
    herramientas: 0, modelo: '', nota: '', ...extra,
  };
}

// Misma forma que devuelve Ronda.grafo() en servidor.py.
const RONDA_COMPLETA = {
  modo: 'revisar', activa: false, motivo: 'fin',
  nodos: [
    nodo(0, 'claude', 'Claude', { rol: 'ejecutor', segundos: 12.4, modelo: 'claude-sonnet-5-5', herramientas: 3 }),
    nodo(1, 'gemini', 'Gemini', { rol: 'revisor', estado: 'omitido', segundos: 0, nota: 'No hubo cambios que revisar.' }),
    nodo(2, 'codex', 'Codex', { rol: 'consejero', estado: 'ok', segundos: 65, continuaciones: 1 }),
  ],
};

const RONDA_FALLO = {
  modo: 'libre', activa: false, motivo: 'error',
  nodos: [
    nodo(0, 'claude', 'Claude'),
    nodo(1, 'codex', 'Codex', { estado: 'error', nota: 'La CLI se cerró sin respuesta.' }),
    nodo(2, 'gemini', 'Gemini', { estado: 'sin_turno', segundos: 0, nota: 'La ronda terminó antes de que le tocara.' }),
  ],
};

const RONDA_EN_CURSO = {
  modo: 'consejo', activa: true, motivo: '',
  nodos: [nodo(0, 'claude', 'Claude'), nodo(1, 'gemini', 'Gemini', { estado: 'curso', segundos: 2 }),
    nodo(2, 'codex', 'Codex', { estado: 'espera', segundos: 0 })],
};

async function simular(page: Page, cuerpo: unknown, estado = 200) {
  const peticiones: string[] = [];
  await page.route('**/ronda/grafo*', (r) => {
    peticiones.push(r.request().url());
    return r.fulfill({ status: estado, json: cuerpo });
  });
  return peticiones;
}

test('pinta pedido, un nodo por IA y cierre, y el panel explica el omitido', async ({ page, servidor }) => {
  await simular(page, RONDA_COMPLETA);
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);

  const nodos = page.locator('#flujo .nodo');
  await expect(nodos).toHaveCount(5);                       // Tú + 3 IAs + Cierre
  await expect(nodos.nth(0)).toContainText('Tú');
  await expect(nodos.nth(4)).toHaveAttribute('aria-label', 'Cierre: Terminó');
  await expect(page.locator('#modo')).toHaveText('Ejecutar y revisar');
  await expect(page.locator('#progreso')).toContainText('3 de 3');
  await expect(page.locator('#progreso')).not.toContainText('en marcha');

  await expect(nodos.nth(1)).toHaveClass(/\bok\b/);
  await expect(nodos.nth(2)).toHaveClass(/\bomitido\b/);
  await expect(nodos.nth(2)).toHaveAttribute('aria-label', 'Gemini: Omitido');

  await expect(page.locator('#det-vacio')).toBeVisible();
  await nodos.nth(2).click();
  await expect(page.locator('#det-vacio')).toBeHidden();
  await expect(page.locator('#det-titulo')).toHaveText('Gemini');
  await expect(page.locator('#det-lista')).toContainText('No hubo cambios que revisar.');

  await nodos.nth(1).click();
  await expect(page.locator('#det-lista')).toContainText('claude-sonnet-5-5');
  await expect(page.locator('#det-lista')).toContainText('Herramientas');

  await nodos.nth(3).click();
  await expect(page.locator('#det-lista')).toContainText('1 (llegó al límite de tiempo)');
  await expect(page.locator('#det-lista')).toContainText('1:05');

  await nodos.nth(4).click();
  await expect(page.locator('#det-lista')).toContainText('Ronda completa');
});

test('un turno que falló se marca y el cierre lo refleja', async ({ page, servidor }) => {
  await simular(page, RONDA_FALLO);
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);

  const nodos = page.locator('#flujo .nodo');
  await expect(nodos).toHaveCount(5);
  await expect(nodos.nth(2)).toHaveClass(/\berror\b/);
  await expect(nodos.nth(3)).toHaveClass(/\bsin_turno\b/);
  await expect(nodos.nth(4)).toHaveAttribute('aria-label', 'Cierre: Falló');
  await expect(page.locator('#flujo .union.rota')).toHaveCount(1);
  await nodos.nth(2).click();
  await expect(page.locator('#det-lista')).toContainText('La CLI se cerró sin respuesta.');
  await nodos.nth(4).click();
  await expect(page.locator('#det-lista')).toContainText('La ronda falló');
});

test('una ronda en curso se vuelve a pedir sola hasta que termina', async ({ page, servidor }) => {
  let llamadas = 0;
  await page.route('**/ronda/grafo*', (r) => {
    llamadas += 1;
    return r.fulfill({ json: llamadas < 2 ? RONDA_EN_CURSO : RONDA_COMPLETA });
  });
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);

  await expect(page.locator('#progreso')).toContainText('en marcha');
  await expect(page.locator('#flujo .nodo.curso')).toHaveCount(1);
  await expect(page.locator('#flujo .union.viva')).toHaveCount(1);
  await expect(page.locator('#flujo .nodo').last()).toHaveAttribute('aria-label', 'Cierre: Esperando su turno');

  // Al terminar deja de preguntar: el siguiente ciclo (1,5 s) trae la ronda completa y ya no hay más.
  await expect(page.locator('#flujo .nodo').last()).toHaveAttribute('aria-label', 'Cierre: Terminó');
  await expect(page.locator('#progreso')).not.toContainText('en marcha');
  const total = llamadas;
  await page.waitForTimeout(2_000);
  expect(llamadas).toBe(total);
});

test('el texto que viene del servidor se pinta como texto, no como HTML', async ({ page, servidor }) => {
  const malo = '<img src=x onerror=alert(1)>';
  await simular(page, {
    ...RONDA_FALLO,
    nodos: [nodo(0, 'claude', malo, { estado: 'error', nota: malo, modelo: malo })],
  });
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);
  await page.locator('#flujo .nodo').nth(1).click();
  await expect(page.locator('#det-titulo')).toHaveText(malo);
  await expect(page.locator('#det-lista')).toContainText(malo);
  await expect(page.locator('#flujo img[src="x"]')).toHaveCount(0);
  // El fixture `page` comprueba además que no saltó ningún diálogo ni error de JS.
});

test.describe('respuestas de error esperadas', () => {
  // El navegador anota en consola cada 404/403 de fetch: aquí son justo lo que se prueba.
  test.use({ permitirErroresConsola: true });

test('contra el servidor real: sin ronda explica que no hay ninguna', async ({ page, servidor }) => {
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);
  await expect(page.locator('#aviso')).toBeVisible();
  await expect(page.locator('#aviso')).toContainText('todavía no tiene ninguna ronda');
  await expect(page.locator('#flujo .nodo')).toHaveCount(0);
});

test('sin conversación en la URL avisa de que falta', async ({ page, servidor }) => {
  await page.goto(`${servidor.url}/grafo`);
  await expect(page.locator('#aviso')).toContainText('Falta la conversación');
});

test('sesión caducada: mensaje claro, sin romper', async ({ page, servidor }) => {
  await simular(page, { error: 'prohibido' }, 403);
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);
  await expect(page.locator('#aviso')).toContainText('La sesión caducó');
});
});

test('sin la cookie de sesión el servidor no sirve la vista', async ({ browser, servidor }) => {
  const contexto = await browser.newContext();     // sin la cookie que añade el arnés
  const pagina = await contexto.newPage();
  const resp = await pagina.goto(`${servidor.url}/grafo?conv=1700000000003`);
  expect(resp?.status()).toBeGreaterThanOrEqual(400);
  await contexto.close();
});

test('el botón «Grafo» abre la vista de la conversación en otra pestaña', async ({ page, servidor }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${servidor.url}/?chat=1`);
  await page.locator('#bl-recientes .bl-item-conv', { hasText: 'Plan de migración' }).click();

  await page.context().route('**/ronda/grafo*', (r) => r.fulfill({ json: RONDA_COMPLETA }));
  const [nueva] = await Promise.all([
    page.context().waitForEvent('page'),
    page.locator('#grafo-btn').click(),
  ]);
  await nueva.waitForLoadState('domcontentloaded');
  expect(new URL(nueva.url()).pathname).toBe('/grafo');
  expect(new URL(nueva.url()).searchParams.get('conv')).toBe('1700000000003');
  await expect(nueva.locator('h1')).toHaveText('Grafo de la ronda');
  await expect(nueva.locator('#flujo .nodo')).toHaveCount(5);
  await nueva.close();
});

test('capturas en oscuro, claro y móvil', async ({ page, servidor }) => {
  await simular(page, RONDA_COMPLETA);
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);
  await expect(page.locator('#flujo .nodo')).toHaveCount(5);
  await page.locator('#flujo .nodo').nth(2).click();
  for (const tema of ['oscuro', 'claro']) {
    await page.evaluate((t) => document.documentElement.setAttribute('data-tema', t), tema);
    await page.screenshot({ animations: 'disabled', path: `test-results/grafo-${tema}.png` });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  // Nada se sale del ancho: sin scroll horizontal en móvil.
  const desborde = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(desborde).toBeLessThanOrEqual(0);
  await page.screenshot({ animations: 'disabled', path: 'test-results/grafo-movil.png' });
});

test('seis IAs mantienen las flechas entre nodos al cambiar de fila', async ({ page, servidor }) => {
  const nombres = ['Claude', 'Gemini', 'Codex', 'OpenRouter', 'AI Studio', 'IA local'];
  await simular(page, { ...RONDA_COMPLETA, nodos: nombres.map((nombre, i) => nodo(i, 'local', nombre)) });
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);
  await expect(page.locator('#flujo .nodo')).toHaveCount(8);
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    const filas = await page.locator('#flujo li').evaluateAll(items => {
      const inicio = items[0].getBoundingClientRect().left;
      return items.map(item => {
        const primero = item.getBoundingClientRect().left === inicio;
        const union = item.querySelector('.union');
        const rect = union?.getBoundingClientRect();
        const visible = !!rect && document.elementFromPoint(rect.x + rect.width / 2, rect.y + 1) === union;
        return { primero, visible };
      });
    });
    expect(filas.filter(fila => fila.primero).length).toBeGreaterThan(1);
    for (const fila of filas) expect(fila.visible).toBe(!fila.primero);
    expect(await page.locator('.lienzo-wrap').evaluate(el => el.scrollWidth - el.clientWidth)).toBe(0);
    await page.screenshot({ path: `test-results/grafo-seis-${width}.png`, fullPage: true });
  }
});

test('la orden auditada muestra la tarea, su dependencia y el veredicto con cita', async ({ page, servidor }) => {
  await simular(page, { activa: false, motivo: 'fin', modo: 'auditado', nodos: [
    nodo(0, 'deepseek', 'OpenRouter free', { rol: 'planificador' }),
    nodo(1, 'gemini', 'Gemini', { rol: 'constructor', tarea: 'Corregir el filtro', departamento: 'Corrección', depende_de: [] }),
    nodo(2, 'claude', 'Claude', { rol: 'constructor', tarea: 'Probar el filtro', departamento: 'Testing', depende_de: [1] }),
    nodo(3, 'codex', 'Codex', { rol: 'auditor', nota: 'PASS — Caso cubierto.\nfiltro.py:2' }),
  ] });
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);
  await expect(page.locator('#modo')).toHaveText('Orquestado con auditoría');
  await page.getByRole('button', { name: 'Claude: Terminó' }).click();
  const panel = page.getByRole('complementary', { name: 'Detalle del nodo' });
  await expect(panel).toContainText('Testing');
  await expect(panel).toContainText('Probar el filtro');
  await expect(panel).toContainText('Depende deGemini');
  await page.getByRole('button', { name: 'Dependencias', exact: true }).click();
  const relaciones = page.locator('#dependencias li');
  await expect(relaciones).toHaveCount(3);
  await expect(relaciones.nth(1)).toContainText('Tarea 1 · Gemini');
  await expect(relaciones.nth(1)).toContainText('Probar el filtro');
  await expect(relaciones.last().locator('.fuentes button')).toHaveCount(2);
  await page.screenshot({ animations: 'disabled', path: 'test-results/orquestado-dependencia.png' });
  await page.getByRole('button', { name: 'Codex: Terminó' }).click();
  await expect(panel).toContainText('filtro.py:2');
});

test('desde el chat, el planificador entrega la tarea y el grafo muestra el resultado real', async ({ page, servidor }) => {
  const bin = path.join(servidor.carpetaTrabajo, '..', 'bin');
  const tarea = 'Explicar cómo abrir el grafo';
  const plan = JSON.stringify([{ tarea, departamento: 'Documentación', depende_de: [] }]);
  fs.writeFileSync(path.join(bin, 'claude'), '#!/usr/bin/env python3\nimport sys\nsys.stdin.read()\n' +
    'print(' + JSON.stringify(JSON.stringify({ type: 'result', result: plan })) + ')\n');
  fs.writeFileSync(path.join(bin, 'agy'), '#!/usr/bin/env python3\nimport sys, json\n' +
    'asignada = "Ejecuta esta parte del pedido del usuario: Explicar" in sys.stdin.read()\n' +
    'print(json.dumps({"event":"result","result":{"status":"SUCCESS","response":"Tarea recibida" if asignada else "Sin tarea"}}))\n');
  await page.goto(`${servidor.url}/?chat=1`);
  await clicChip(page, 'claude');
  await clicChip(page, 'gemini');
  await abrirQuien(page);
  await page.locator('#modo').selectOption('orquestado');
  await expect(page.locator('#equipo-resumen')).toHaveText('Claude planifica · Gemini ejecuta.');
  await page.locator('#texto').fill('Documenta el grafo.');
  await page.locator('#enviar').click();
  await expect(page.locator('#chat')).toContainText('Tarea recibida');
  if (await page.locator('#bl-abrir').isVisible()) await page.locator('#bl-abrir').click();
  const [grafo] = await Promise.all([page.waitForEvent('popup'), page.locator('#grafo-btn').click()]);
  await grafo.getByRole('button', { name: 'Dependencias', exact: true }).click();
  await expect(grafo.locator('#dependencias')).toContainText(tarea);
  await grafo.close();
});

test('Colmena: las tareas de una misma oleada se marcan «a la vez» y no llevan flecha entre sí', async ({ page, servidor }) => {
  await simular(page, { activa: true, motivo: '', modo: 'colmena', nodos: [
    nodo(0, 'deepseek', 'OpenRouter free', { rol: 'planificador' }),
    nodo(1, 'claude', 'Claude', { rol: 'constructor', estado: 'curso', tarea: 'Parte A', departamento: 'Programación', depende_de: [], grupo: 1 }),
    nodo(2, 'gemini', 'Gemini', { rol: 'constructor', estado: 'curso', tarea: 'Parte B', departamento: 'Programación', depende_de: [], grupo: 1 }),
    nodo(3, 'codex', 'Codex', { rol: 'constructor', estado: 'espera', segundos: 0, tarea: 'Unir A y B', departamento: 'Testing', depende_de: [1, 2], grupo: 2 }),
  ] });
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);
  await expect(page.locator('#modo')).toHaveText('Colmena (tareas a la vez)');
  await expect(page.locator('#flujo .nodo', { hasText: 'a la vez' })).toHaveCount(2);
  // Seis nodos tendrían cinco flechas; Claude→Gemini (misma oleada) no la lleva.
  await expect(page.locator('#flujo .union')).toHaveCount(4);
  await page.getByRole('button', { name: 'Gemini: Hablando ahora' }).click();
  await expect(page.getByRole('complementary', { name: 'Detalle del nodo' })).toContainText('1, a la vez con Claude');
  await page.getByRole('button', { name: 'Codex: Esperando su turno' }).click();
  await expect(page.getByRole('complementary', { name: 'Detalle del nodo' })).toContainText('2, sola');
});

test('Colmena con 3 constructores y auditor: dependencias sin desbordar en escritorio y móvil', async ({ page, servidor }) => {
  await simular(page, { activa: false, motivo: 'fin', modo: 'colmena_auditada', nodos: [
    nodo(0, 'deepseek', 'OpenRouter free', { rol: 'planificador' }),
    nodo(1, 'claude', 'Claude', { rol: 'constructor', tarea: 'Parte A con un título bastante largo para forzar el salto de línea', departamento: 'Programación', depende_de: [], grupo: 1 }),
    nodo(2, 'gemini', 'Gemini', { rol: 'constructor', tarea: 'Parte B', departamento: 'Programación', depende_de: [], grupo: 1 }),
    nodo(3, 'codex', 'Codex', { rol: 'constructor', tarea: 'Parte C', departamento: 'Programación', depende_de: [], grupo: 1 }),
    nodo(4, 'claude', 'Claude', { rol: 'constructor', tarea: 'Unir A, B y C', departamento: 'Testing', depende_de: [1, 2, 3], grupo: 2 }),
    nodo(5, 'codex', 'Codex', { rol: 'auditor', nota: 'PASS — Todo cubierto.\nunir.py:1' }),
  ] });
  await page.goto(`${servidor.url}/grafo?conv=1700000000003`);
  await expect(page.locator('#flujo .nodo', { hasText: 'a la vez' })).toHaveCount(3);
  await page.getByRole('button', { name: 'Dependencias', exact: true }).click();
  const filas = page.locator('#dependencias li');
  await expect(filas).toHaveCount(5);
  await expect(filas.nth(3).locator('.fuentes button')).toHaveCount(3);
  await expect(filas.last().locator('.fuentes button')).toHaveCount(4);
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.locator('.lienzo-wrap').evaluate(el => el.scrollWidth - el.clientWidth)).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    const fuera = await page.locator('#dependencias li').evaluateAll(items => items.filter(li => {
      const r = li.getBoundingClientRect();
      return r.left < 0 || r.right > window.innerWidth + 1 || [...li.querySelectorAll('button')].some(b => b.getBoundingClientRect().right > window.innerWidth + 1);
    }).length);
    expect(fuera).toBe(0);
    await page.screenshot({ animations: 'disabled', path: `test-results/colmena-dependencias-${width}.png`, fullPage: true });
  }
});
