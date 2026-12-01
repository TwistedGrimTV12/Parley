import fs from 'node:fs';
import { test, expect, CONVERSACIONES_BASE } from './servidor-aislado';

test.describe('Barra lateral de conversaciones (/app/chat)', () => {
  test('carga la ruta profunda, muestra la lista en orden y escapa HTML en el título', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    await expect(page).toHaveTitle('Parley — Conversaciones');
    await expect(page.getByRole('complementary', { name: 'Conversaciones' })).toBeVisible();
    await expect(page.getByRole('main')).toContainText('Elige una conversación');
    await expect(page.getByRole('link', { name: 'Volver al chat' })).toHaveAttribute(
      'href',
      '/?chat=1',
    );

    const lista = page.getByRole('list', { name: 'Lista de conversaciones' });
    const filas = lista.getByRole('listitem');
    await expect(filas).toHaveCount(3);

    await expect(filas.nth(0)).toContainText('Plan de migración');
    await expect(filas.nth(1)).toContainText('<img src=x onerror=alert(1)>');
    await expect(filas.nth(2)).toContainText('Notas sueltas (alpha.*)');

    await expect(filas.nth(1).locator('img')).toHaveCount(0);
  });

  test('busca por texto literal (incluidos caracteres de regex) y filtra por proyecto', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    const buscador = page.getByRole('searchbox', { name: 'Buscar conversaciones' });
    const filtro = page.getByLabel('Filtrar por proyecto');
    const filas = page.getByRole('list', { name: 'Lista de conversaciones' }).getByRole('listitem');

    await expect(filas).toHaveCount(3);

    await buscador.fill('(alpha.*)');
    await expect(filas).toHaveCount(1);
    await expect(filas.first()).toContainText('Notas sueltas (alpha.*)');

    await buscador.fill('no-existe-esta-frase');
    await expect(filas).toHaveCount(0);
    await expect(page.getByText('Ninguna coincide.')).toBeVisible();

    await buscador.fill('');
    await expect(filas).toHaveCount(3);

    await filtro.selectOption('Parley');
    await expect(filas).toHaveCount(1);
    await expect(filas.first()).toContainText('Plan de migración');

    await filtro.selectOption({ label: 'Sin proyecto' });
    await expect(filas).toHaveCount(1);
    await expect(filas.first()).toContainText('Notas sueltas (alpha.*)');

    // El filtro se recuerda en sessionStorage tras recargar
    await page.reload();
    await expect(filas).toHaveCount(1);
    await expect(filas.first()).toContainText('Notas sueltas (alpha.*)');

    await filtro.selectOption({ label: 'Todos los proyectos' });
    await expect(filas).toHaveCount(3);
  });

  test('renombra con Enter, cancela con Esc y persiste tras recargar', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    const tituloOriginal = 'Plan de migración';
    const fila = page
      .getByRole('list', { name: 'Lista de conversaciones' })
      .getByRole('listitem')
      .first();
    await expect(fila).toContainText(tituloOriginal);

    await fila.getByRole('button', { name: `Renombrar «${tituloOriginal}»` }).click();
    const campo = fila.getByRole('textbox', { name: `Nuevo nombre de «${tituloOriginal}»` });
    await expect(campo).toBeFocused();
    await campo.fill('Cancelado con Esc');
    await campo.press('Escape');
    await expect(fila).toContainText(tituloOriginal);
    await expect(fila.getByRole('button', { name: `Renombrar «${tituloOriginal}»` })).toBeFocused();
    await expect(page.locator('[data-aviso]')).toHaveText('');

    await fila.getByRole('button', { name: `Renombrar «${tituloOriginal}»` }).click();
    await campo.fill('Migración en marcha');
    await campo.press('Enter');

    await expect(
      page.getByRole('button', { name: 'Abrir «Migración en marcha»' }),
    ).toBeVisible();
    await expect(
      fila.getByRole('button', { name: 'Renombrar «Migración en marcha»' }),
    ).toBeFocused();
    const aviso = page.locator('[data-aviso]');
    await expect(aviso).toHaveAttribute('role', 'status');
    await expect(aviso).toHaveAttribute('aria-live', 'polite');
    await expect(aviso).toHaveText('Conversación renombrada a «Migración en marcha».');

    await page.reload();
    await expect(
      page.getByRole('button', { name: 'Abrir «Migración en marcha»' }),
    ).toBeVisible();
  });

  test('mueve a proyecto existente, a proyecto nuevo y a «Sin proyecto»', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    const titulo = 'Notas sueltas (alpha.*)';
    const fila = page
      .getByRole('list', { name: 'Lista de conversaciones' })
      .getByRole('listitem')
      .filter({ hasText: titulo });

    await fila.getByRole('button', { name: `Mover «${titulo}»` }).click();
    const selectMover = fila.getByLabel(`Mover «${titulo}» a un proyecto`);
    const btnConfirmarMover = fila.getByRole('button', { name: `Mover «${titulo}»` });
    await expect(selectMover).toBeFocused();
    await expect(btnConfirmarMover).toBeDisabled();

    // Recorrer opciones con teclado no ejecuta el movimiento hasta confirmar con el botón
    await selectMover.press('ArrowDown');
    await expect(selectMover).toBeVisible();

    await selectMover.selectOption('Trabajo');
    await btnConfirmarMover.click();
    await expect(fila).toContainText('Trabajo');
    await expect(fila.getByRole('button', { name: `Mover «${titulo}»` })).toBeFocused();
    await expect(page.locator('[data-aviso]')).toHaveText(`«${titulo}» movida a «Trabajo».`);

    await fila.getByRole('button', { name: `Mover «${titulo}»` }).click();
    await selectMover.selectOption({ label: 'Nuevo proyecto…' });
    await expect(selectMover).toBeFocused();

    const campoNuevo = fila.getByRole('textbox', { name: 'Nombre del proyecto nuevo' });
    await campoNuevo.fill('Cocina');
    await fila.getByRole('button', { name: `Mover «${titulo}»` }).click();

    await expect(fila).toContainText('Cocina');
    await expect(fila.getByRole('button', { name: `Mover «${titulo}»` })).toBeFocused();
    await expect(page.locator('[data-aviso]')).toHaveText(`«${titulo}» movida a «Cocina».`);
    const filtro = page.getByLabel('Filtrar por proyecto');
    await expect(filtro.locator('option', { hasText: 'Cocina' })).toHaveCount(1);

    await page.reload();
    const filaRecargada = page
      .getByRole('list', { name: 'Lista de conversaciones' })
      .getByRole('listitem')
      .filter({ hasText: titulo });
    await expect(filaRecargada).toContainText('Cocina');

    await filaRecargada.getByRole('button', { name: `Mover «${titulo}»` }).click();
    await filaRecargada.getByLabel(`Mover «${titulo}» a un proyecto`).selectOption({ label: 'Sin proyecto' });
    await filaRecargada.getByRole('button', { name: `Mover «${titulo}»` }).click();
    await expect(filaRecargada).not.toContainText('Cocina');
    await expect(page.locator('[data-aviso]')).toHaveText(`«${titulo}» movida a «Sin proyecto».`);
  });

  test('exporta a Markdown (.md) y JSON (.json) bajo la CSP real', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    const titulo = 'Plan de migración';
    const fila = page
      .getByRole('list', { name: 'Lista de conversaciones' })
      .getByRole('listitem')
      .filter({ hasText: titulo });

    await fila.getByRole('button', { name: `Exportar «${titulo}»` }).click();
    const selectFormato = fila.getByLabel(`Formato de exportación de «${titulo}»`);
    const btnConfirmarExportar = fila.getByRole('button', { name: `Exportar «${titulo}»` });
    await expect(selectFormato).toBeFocused();
    await expect(btnConfirmarExportar).toBeDisabled();

    await selectFormato.selectOption({ label: 'Markdown (.md)' });
    const [descargaMd] = await Promise.all([
      page.waitForEvent('download'),
      btnConfirmarExportar.click(),
    ]);
    await expect(fila.getByRole('button', { name: `Exportar «${titulo}»` })).toBeFocused();
    expect(descargaMd.suggestedFilename()).toMatch(/\.md$/);
    await expect(page.locator('[data-aviso]')).toHaveText(
      `Exportada como «${descargaMd.suggestedFilename()}».`,
    );
    const rutaMd = await descargaMd.path();
    const contenidoMd = fs.readFileSync(rutaMd!, 'utf-8');
    expect(contenidoMd).toContain('# Plan de migración');
    expect(contenidoMd).toContain('Empezamos por la barra lateral de conversaciones.');

    await fila.getByRole('button', { name: `Exportar «${titulo}»` }).click();
    await fila.getByLabel(`Formato de exportación de «${titulo}»`).selectOption({ label: 'JSON (.json)' });
    const [descargaJson] = await Promise.all([
      page.waitForEvent('download'),
      fila.getByRole('button', { name: `Exportar «${titulo}»` }).click(),
    ]);
    await expect(fila.getByRole('button', { name: `Exportar «${titulo}»` })).toBeFocused();
    expect(descargaJson.suggestedFilename()).toMatch(/\.json$/);
    await expect(page.locator('[data-aviso]')).toHaveText(
      `Exportada como «${descargaJson.suggestedFilename()}».`,
    );
    const rutaJson = await descargaJson.path();
    const parsed = JSON.parse(fs.readFileSync(rutaJson!, 'utf-8'));
    expect(parsed.id).toBe('1700000000003');
    expect(parsed.titulo).toBe('Plan de migración');
    expect(parsed.mensajes).toHaveLength(2);
  });

  test('borra con confirmación, enfoca «No, conservar» primero y persiste tras recargar', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    const titulo = 'Plan de migración';
    const filas = page.getByRole('list', { name: 'Lista de conversaciones' }).getByRole('listitem');
    const fila = filas.filter({ hasText: titulo });

    await fila.getByRole('button', { name: `Borrar «${titulo}»` }).click();
    await expect(fila).toContainText('¿Borrar?');

    const btnConservar = fila.getByRole('button', { name: `No, conservar «${titulo}»` });
    const btnSiBorrar = fila.getByRole('button', { name: `Sí, borrar «${titulo}»` });
    await expect(btnConservar).toBeFocused();

    await btnConservar.click();
    await expect(filas).toHaveCount(3);
    await expect(fila.getByRole('button', { name: `Borrar «${titulo}»` })).toBeFocused();
    await expect(page.locator('[data-aviso]')).toHaveText('');

    await fila.getByRole('button', { name: `Borrar «${titulo}»` }).click();
    await btnSiBorrar.click();

    await expect(filas).toHaveCount(2);
    await expect(page.getByRole('button', { name: `Abrir «${titulo}»` })).toHaveCount(0);
    await expect(
      page.getByRole('button', { name: `Abrir «${CONVERSACIONES_BASE[1].titulo}»` }),
    ).toBeFocused();
    await expect(page.locator('[data-aviso]')).toHaveText(`«${titulo}» borrada.`);

    await page.reload();
    await expect(filas).toHaveCount(2);
    await expect(page.getByRole('button', { name: `Abrir «${titulo}»` })).toHaveCount(0);
  });

  test('restablece el filtro a «Todos los proyectos» al vaciar el proyecto filtrado', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    const filtro = page.getByLabel('Filtrar por proyecto');
    const filas = page.getByRole('list', { name: 'Lista de conversaciones' }).getByRole('listitem');
    const titulo = 'Plan de migración';

    await filtro.selectOption('Parley');
    await expect(filas).toHaveCount(1);

    const fila = filas.first();
    await fila.getByRole('button', { name: `Mover «${titulo}»` }).click();
    await fila.getByLabel(`Mover «${titulo}» a un proyecto`).selectOption('Trabajo');
    await fila.getByRole('button', { name: `Mover «${titulo}»` }).click();

    await expect(filtro).toHaveValue('');
    await expect(filas).toHaveCount(3);
    await expect(filtro.locator('option', { hasText: 'Parley' })).toHaveCount(0);

    await page.reload();
    await expect(filtro).toHaveValue('');
    await expect(filas).toHaveCount(3);
  });

  test('muestra el indicador «Respondiendo…» cuando una conversación está activa', async ({
    page,
    servidor,
  }) => {
    await page.route('**/conversaciones', async (route) => {
      const resp = await route.fetch();
      const json = await resp.json();
      json.conversaciones[0].respondiendo = true;
      await route.fulfill({ response: resp, json });
    });

    await page.goto(`${servidor.url}/app/chat`);
    const primera = page
      .getByRole('list', { name: 'Lista de conversaciones' })
      .getByRole('listitem')
      .first();
    await expect(primera).toContainText('Respondiendo…');
  });

  test('abre una conversación y aterriza en /?chat=1 con su historial cargado', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);
    const titulo = 'Plan de migración';
    await page.getByRole('button', { name: `Abrir «${titulo}»` }).click();

    await page.waitForURL(`${servidor.url}/?chat=1`);
    const log = page.getByRole('log', { name: 'Conversación' });
    await expect(log).toContainText('Plan de migración');
    await expect(log).toContainText('Empezamos por la barra lateral de conversaciones.');
  });

  test('en ancho estrecho (< 900px) oculta el hueco derecho y muestra las acciones', async ({
    page,
    servidor,
  }) => {
    await page.setViewportSize({ width: 600, height: 800 });
    await page.goto(`${servidor.url}/app/chat`);

    await expect(page.getByRole('complementary', { name: 'Conversaciones' })).toBeVisible();
    await expect(page.getByRole('main')).toBeHidden();
    await expect(
      page.getByRole('button', { name: `Renombrar «${CONVERSACIONES_BASE[0].titulo}»` }),
    ).toBeVisible();
  });

  test('despliega proyectos fijados, filtra con «Ver todo» y recuerda al desfijar', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    const seccionFijados = page.locator('section[aria-label="Fijados"]');
    await expect(seccionFijados).toBeVisible();

    const btnParley = seccionFijados.getByRole('button', { name: 'Parley', exact: true });
    await btnParley.click();
    await expect(seccionFijados.getByRole('button', { name: 'Plan de migración' })).toBeVisible();

    await seccionFijados.getByRole('button', { name: 'Ver todas las conversaciones de «Parley»' }).click();
    const filas = page.getByRole('list', { name: 'Lista de conversaciones' }).getByRole('listitem');
    await expect(filas).toHaveCount(1);
    await expect(filas.first()).toContainText('Plan de migración');

    await seccionFijados.getByRole('button', { name: 'Desfijar proyecto «Parley»' }).click();
    await expect(btnParley).toHaveCount(0);

    await page.reload();
    await expect(
      page.locator('section[aria-label="Fijados"]').getByRole('button', { name: 'Parley', exact: true }),
    ).toHaveCount(0);
  });

  test('pliega y despliega la barra y abre los paneles de Proyectos, Archivos y Ajustes', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);

    await page.getByRole('button', { name: 'Proyectos' }).click();
    await expect(page.getByRole('main')).toContainText('Fija los proyectos que más usas');

    await page.getByRole('button', { name: 'Archivos' }).click();
    await expect(page.getByRole('main')).toContainText('Archivos del espacio de trabajo');

    await page.getByRole('button', { name: 'Ajustes' }).click();
    await expect(page.getByRole('main')).toContainText('Ajustes rápidos');

    await page.getByRole('button', { name: 'Plegar barra lateral' }).click();
    await expect(page.getByRole('button', { name: 'Desplegar barra lateral' })).toBeVisible();
    await expect(page.locator('section[aria-label="Recientes"]')).toHaveCount(0);

    await page.getByRole('button', { name: 'Buscar conversaciones' }).click();
    await expect(page.getByRole('searchbox', { name: 'Buscar conversaciones' })).toBeFocused();
  });

  test('«+ Nueva» abre /?chat=1 sin retomar la conversación anterior', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);
    await page.evaluate(() => sessionStorage.setItem('conv', '1700000000003'));

    await page.getByRole('button', { name: 'Nueva conversación' }).click();
    await page.waitForURL(`${servidor.url}/?chat=1`);
    const convGuardada = await page.evaluate(() => sessionStorage.getItem('conv'));
    expect(convGuardada).toBeNull();
  });
});

test.describe('Errores visibles en la fila', () => {
  test.use({ permitirErroresConsola: true });

  test('muestra el error 409 dentro de la fila al borrar y permite seguir usándola', async ({
    page,
    servidor,
  }) => {
    const mensaje409 = 'Hay una IA respondiendo en esa conversación. Párala (⏹) o espera.';
    await page.route('**/borrar-conversacion', (route) =>
      route.fulfill({
        status: 409,
        contentType: 'application/json',
        body: JSON.stringify({ error: mensaje409 }),
      }),
    );

    await page.goto(`${servidor.url}/app/chat`);
    const titulo = 'Plan de migración';
    const fila = page
      .getByRole('list', { name: 'Lista de conversaciones' })
      .getByRole('listitem')
      .filter({ hasText: titulo });

    await fila.getByRole('button', { name: `Borrar «${titulo}»` }).click();
    await fila.getByRole('button', { name: `Sí, borrar «${titulo}»` }).click();

    await expect(fila.getByRole('alert')).toHaveText(mensaje409);
    await expect(page.locator('[data-aviso]')).toHaveText('');
    await expect(fila.getByRole('button', { name: `Abrir «${titulo}»` })).toBeVisible();
    await expect(fila.getByRole('button', { name: `Renombrar «${titulo}»` })).toBeVisible();
    await expect(fila.getByRole('button', { name: `Borrar «${titulo}»` })).toBeFocused();
  });

  test('muestra el aviso de recarga ante un 403 sin cuerpo', async ({ page, servidor }) => {
    await page.route('**/renombrar-conversacion', (route) =>
      route.fulfill({ status: 403, body: '' }),
    );

    await page.goto(`${servidor.url}/app/chat`);
    const titulo = 'Plan de migración';
    const fila = page
      .getByRole('list', { name: 'Lista de conversaciones' })
      .getByRole('listitem')
      .first();
    await expect(fila).toContainText(titulo);

    await fila.getByRole('button', { name: `Renombrar «${titulo}»` }).click();
    const campo = fila.getByRole('textbox', { name: `Nuevo nombre de «${titulo}»` });
    await campo.fill('Otro nombre');
    await campo.press('Enter');

    await expect(fila.getByRole('alert')).toHaveText(
      'La sesión con el servidor ya no es válida (¿se reinició?). Recarga la página.',
    );
    await expect(page.locator('[data-aviso]')).toHaveText('');
    await expect(fila.getByRole('button', { name: `Abrir «${titulo}»` })).toBeVisible();
  });
});

test.describe('Estado vacío', () => {
  test.use({ semilla: [] });

  test('muestra el mensaje de barra vacía cuando no hay conversaciones', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/chat`);
    await expect(
      page.getByText('Aún no hay conversaciones guardadas. Se guardan solas desde tu próximo mensaje.'),
    ).toBeVisible();
  });
});

test.describe('Regresión de /app/ y /', () => {
  test('/app/ (instalador) sigue cargando el diagnóstico y sus controles', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/app/`);

    await expect(page.getByRole('heading', { name: 'Parley', exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Tus IAs' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Volver al chat' })).toHaveAttribute(
      'href',
      '/?chat=1',
    );
  });

  test('/?chat=1 (chat viejo) sigue cargando el compositor y el botón Historial', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/?chat=1`);

    await expect(page.getByRole('log', { name: 'Conversación' })).toBeVisible();
    await expect(page.locator('#texto')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Enviar' })).toBeVisible();
    await expect(page.locator('#historial-btn')).toBeVisible();
  });
});
