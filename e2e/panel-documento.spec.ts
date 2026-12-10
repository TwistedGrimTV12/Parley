import fs from 'node:fs';
import path from 'node:path';
import { test, expect } from './servidor-aislado';

const CONV_ID = '1700000000099';

const DOC_DIFF = {
  nombre: 'session-store.ts',
  ruta: 'src/cache/session-store.ts',
  vista_tipo: 'codigo',
  tamano: 1248,
  texto: [
    "import Database from 'better-sqlite3';",
    '',
    'const CLEANUP_MS = 10 * 60 * 1000;',
    'export function createSessionStore(dbPath: string) {',
    '  return dbPath;',
    '}',
  ].join('\n'),
  diff: {
    tiene_diff: true,
    mas: 15,
    menos: 4,
    lineas: [
      '--- a/src/cache/session-store.ts',
      '+++ b/src/cache/session-store.ts',
      '@@ -1,4 +1,6 @@ Inicialización SQLite',
      " import Database from 'better-sqlite3';",
      '-const old = true;',
      '+const CLEANUP_MS = 10 * 60 * 1000;',
      '+export function createSessionStore(dbPath: string) {',
      '   return dbPath;',
      ' }',
    ],
  },
};

const DOC_MD = {
  nombre: 'resumen.md',
  ruta: 'docs/resumen.md',
  vista_tipo: 'markdown',
  tamano: 486,
  texto: '# Resumen\n\nTexto de **prueba** para vista previa.',
  diff: null,
};

for (const idioma of ['es', 'en']) {
  test(`Panel de documento (${idioma}) · abre diff desde la tarjeta, cambia de pestaña, copia y cierra con Esc devolviendo el foco`, async ({
    page,
    servidor,
  }) => {
    const ahora = Math.floor(Date.now() / 1000);
    fs.writeFileSync(
      path.join(servidor.carpetaConversaciones, `${CONV_ID}.json`),
      JSON.stringify({
        id: CONV_ID,
        titulo: 'Revisión de caché',
        titulo_fijo: 'Revisión de caché',
        creada: ahora - 60,
        actualizada: ahora - 5,
        proyecto: 'Parley',
        mensajes: [
          { autor: 'Tú', texto: 'Revisa session-store.ts', imagenes: [], archivos: [], chips: [] },
          {
            autor: 'Claude',
            texto: 'Aquí tienes el cambio y el resumen.',
            imagenes: [],
            archivos: [],
            chips: [],
            documentos: [
              {
                nombre: 'session-store.ts',
                ruta: 'src/cache/session-store.ts',
                estado: 'modificado',
                tamano: 1248,
                mas: 15,
                menos: 4,
                version: 'v2',
                antes: 'v1',
              },
              {
                nombre: 'resumen.md',
                ruta: 'docs/resumen.md',
                estado: 'creado',
                tamano: 486,
                mas: 12,
                menos: 0,
                version: 'v1',
              },
            ],
          },
        ],
      }),
      'utf-8',
    );

    await page.route('**/documento?**', async (route) => {
      const u = new URL(route.request().url());
      const ruta = u.searchParams.get('ruta') || '';
      await route.fulfill({ json: ruta.includes('resumen.md') ? DOC_MD : DOC_DIFF });
    });

    await page.addInitScript(({ id, idioma }) => {
      localStorage.setItem('idioma', idioma);
      sessionStorage.setItem('conv', id);
    }, { id: CONV_ID, idioma });

    await page.goto(`${servidor.url}/?chat=1`);

    const tarjetaDiff = page.locator('.doc-tarjeta').nth(0);
    const tarjetaMd = page.locator('.doc-tarjeta').nth(1);
    await expect(tarjetaDiff).toBeVisible();
    await expect(tarjetaDiff).toContainText('src/cache/session-store.ts');
    await expect(tarjetaDiff).toContainText('+15');
    await expect(tarjetaDiff).toContainText('−4');

    // Abrir documento modificado -> abre en Cambios y marca la tarjeta .abierto
    await tarjetaDiff.click();
    const panel = page.locator('#panel-doc');
    await expect(panel).toBeVisible();
    await expect(page.locator('body')).toHaveClass(/\bcon-panel\b/);
    await expect(tarjetaDiff).toHaveClass(/\babierto\b/);

    if (idioma === 'en') {
      await expect(panel.locator('#doc-copiar')).toHaveAttribute('title', 'Copy content');
      await expect(panel.locator('#doc-copiar')).toHaveAttribute('aria-label', 'Copy content');
      await expect(panel.getByRole('button', { name: 'Close document panel' })).toBeVisible();
      await expect(panel.getByRole('tablist', { name: 'Document view' })).toBeVisible();
      await expect(panel.locator('#doc-estado')).toContainText('Modified');
    }

    const tabCambios = panel.locator('[data-doc-vista="cambios"]');
    const tabTexto = panel.locator('[data-doc-vista="texto"]');
    const tabPrevia = panel.locator('[data-doc-vista="previa"]');
    await expect(tabCambios).toBeVisible();
    await expect(tabCambios).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#doc-deltas')).toContainText('+15');
    await expect(page.locator('#doc-deltas')).toContainText('−4');
    await expect(panel.locator('.doc-diff-bloque')).toHaveCount(1);
    await expect(panel.locator('.doc-diff-fila.es-mas')).toHaveCount(2);
    await expect(panel.locator('.doc-diff-fila.es-menos')).toHaveCount(1);

    // Cambiar a Texto -> renderiza líneas numeradas
    await tabTexto.click();
    await expect(tabTexto).toHaveAttribute('aria-selected', 'true');
    await expect(tabCambios).toHaveAttribute('aria-selected', 'false');
    await expect(panel.locator('.doc-codigo .doc-nlinea').first()).toHaveText('1');

    // Cambiar a Vista previa -> actualiza aria-selected
    await tabPrevia.click();
    await expect(tabPrevia).toHaveAttribute('aria-selected', 'true');
    await expect(tabTexto).toHaveAttribute('aria-selected', 'false');

    // Copiar en pie muestra feedback "Copiado"
    const pieCopiar = page.locator('#doc-pie-copiar');
    await expect(pieCopiar).toBeVisible();
    await pieCopiar.click();
    await expect(pieCopiar).toHaveText(idioma === 'en' ? 'Copied' : 'Copiado');

    // Escape cierra el panel, quita body.con-panel y .abierto, y devuelve foco a la tarjeta
    await page.keyboard.press('Escape');
    await expect(panel).toBeHidden();
    await expect(page.locator('body')).not.toHaveClass(/\bcon-panel\b/);
    await expect(tarjetaDiff).not.toHaveClass(/\babierto\b/);
    await expect(tarjetaDiff).toBeFocused();

    // Documento markdown creado -> abre en Vista previa, oculta Cambios y renderiza .doc-md
    await tarjetaMd.click();
    await expect(panel).toBeVisible();
    await expect(tabPrevia).toHaveAttribute('aria-selected', 'true');
    await expect(tabCambios).toBeHidden();
    await expect(panel.locator('.doc-md h3')).toHaveText('Resumen');
    await expect(panel.locator('.doc-md strong')).toHaveText('prueba');
  });
}
