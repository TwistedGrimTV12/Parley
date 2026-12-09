import { test, expect } from './servidor-aislado';
import { abrirAjustes, clicChip } from './ayudas';

test.describe('UI clásica: avisos del panel de permisos', () => {
  test('Gemini en modo plan lo avisa en el panel y en su botón, y desaparece al activar la edición', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'gemini');
    await page.keyboard.press('Escape');
    const marca = page.locator('#mr-gemini-plan');
    await expect(marca).toBeVisible();
    await expect(page.locator('.modelo-rapido[data-ia="gemini"]')).toHaveAttribute('title', /Modo plan/);

    await abrirAjustes(page);
    const aviso = page.locator('#aviso-gemini-plan');
    await expect(aviso).toBeVisible();
    await expect(aviso).toContainText('No puede abrir archivos');

    await page.locator('label.interruptor:has(#gemini_puede_editar)').click();
    await expect(aviso).toBeHidden();
    await expect(marca).toBeHidden();
  });

  test('el panel dice si el aislamiento del sistema está activo', async ({ page, servidor }) => {
    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'gemini');
    await page.keyboard.press('Escape');
    await abrirAjustes(page);
    const aislamiento = page.locator('#aviso-aislamiento');
    await expect(aislamiento).toBeVisible();
    // El servidor de pruebas arranca con CHAT_IAS_SIN_AISLAMIENTO=1: debe decir la verdad.
    await expect(aislamiento).toContainText('Sin aislamiento del sistema');
  });

  test('muestra las capacidades reales por IA y las refresca al guardar permisos', async ({ page, servidor }) => {
    let geminiEdita = false;
    await page.route('**/cuotas*', (r) =>
      r.fulfill({ json: { claude: { ok: false, error: 'mock' }, gemini: { ok: false, error: 'mock' }, actualizado: 0 } }),
    );
    await page.route('**/modelos*', (r) =>
      r.fulfill({ json: { claude: [], gemini: [], codex: [], deepseek: [], aistudio: [] } }),
    );
    await page.route('**/config', async (r) => {
      const cuerpo = JSON.parse(r.request().postData() || '{}');
      geminiEdita = Boolean(cuerpo.gemini_puede_editar);
      await r.fulfill({ json: { ...cuerpo, skills_fijas: [], idioma_ias: '' } });
    });
    await page.route('**/estado', async (r) => {
      await r.fulfill({
        json: {
          claude: true,
          gemini: true,
          codex: true,
          deepseek: false,
          aistudio: false,
          respondiendo: {},
          config: {
            claude_modelo: '',
            claude_esfuerzo: '',
            gemini_modelo: '',
            codex_modelo: '',
            codex_esfuerzo: '',
            deepseek_modelo: '',
            deepseek_esfuerzo: '',
            aistudio_modelo: '',
            aistudio_esfuerzo: '',
            claude_puede_editar: true,
            gemini_puede_editar: geminiEdita,
            codex_puede_editar: true,
            acceso_pc: false,
            sin_permisos: false,
            windows_permitir_shell: false,
            recursos: 'normal',
            skills_fijas: [],
            idioma_ias: '',
          },
          aislamiento: {
            disponible: false,
            activo: false,
            motor: 'desactivado',
            es_windows: false,
            motivo: 'Desactivado explícitamente mediante CHAT_IAS_SIN_AISLAMIENTO=1.',
          },
          capacidades: {
            claude: { lee: true, edita: true, ejecuta: false, aislado: false, motivo: 'Puede leer; edita y no ejecuta comandos.' },
            gemini: geminiEdita
              ? { lee: true, edita: true, ejecuta: true, aislado: false, motivo: 'Con permiso de edición también ejecuta comandos (agy no los separa).' }
              : { lee: false, edita: false, ejecuta: false, aislado: false, motivo: 'Modo plan: sin herramientas, solo responde con lo que va en el prompt.' },
            codex: { lee: true, edita: true, ejecuta: true, aislado: true, motivo: 'Edita dentro de su sandbox propio.' },
            deepseek: { lee: false, edita: false, ejecuta: false, aislado: true, motivo: 'Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada.' },
            aistudio: { lee: false, edita: false, ejecuta: false, aislado: true, motivo: 'Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada.' },
          },
        },
      });
    });

    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'gemini');
    await page.keyboard.press('Escape');
    await abrirAjustes(page);

    await expect(page.locator('#fila-windows-shell')).toBeHidden();
    const bloque = page.locator('#bloque-capacidades');
    await expect(bloque).toBeVisible();
    for (const ia of ['claude', 'gemini', 'codex', 'deepseek', 'aistudio']) {
      await expect(bloque.locator(`.cap-fila[data-ia="${ia}"]`)).toBeVisible();
    }

    const filaGemini = bloque.locator('.cap-fila[data-ia="gemini"]');
    await expect(filaGemini).toContainText('— Edita');
    await expect(filaGemini).toContainText('— Comandos');
    await expect(page.locator('#capacidades-pendiente')).toBeHidden();

    await page.locator('label.interruptor:has(#gemini_puede_editar)').click();
    await expect(page.locator('#capacidades-pendiente')).toBeVisible();

    const esperaEstado = page.waitForResponse(
      (res) => res.url().endsWith('/estado') && res.request().method() === 'GET' && res.status() === 200,
    );
    await page.locator('#guardar-ajustes').click();
    await esperaEstado;

    await expect(page.locator('#capacidades-pendiente')).toBeHidden();
    await expect(filaGemini).toContainText('✓ Edita');
    await expect(filaGemini).toContainText('⚠️ Comandos');
  });

  test('en Windows muestra el permiso de shell, el bloqueo de comandos y mantiene Gemini en plan', async ({
    page,
    servidor,
  }) => {
    await page.route('**/estado', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          claude: true,
          gemini: true,
          codex: true,
          deepseek: false,
          aistudio: false,
          respondiendo: {},
          config: {
            claude_modelo: '',
            claude_esfuerzo: '',
            gemini_modelo: '',
            codex_modelo: '',
            codex_esfuerzo: '',
            deepseek_modelo: '',
            deepseek_esfuerzo: '',
            aistudio_modelo: '',
            aistudio_esfuerzo: '',
            claude_puede_editar: true,
            gemini_puede_editar: true,
            codex_puede_editar: true,
            acceso_pc: true,
            sin_permisos: true,
            windows_permitir_shell: false,
            recursos: 'normal',
            skills_fijas: [],
            idioma_ias: '',
          },
          aislamiento: {
            disponible: false,
            activo: false,
            motor: 'ninguno',
            es_windows: true,
            motivo:
              'En Windows no hay sandbox del sistema: solo cuenta el sandbox propio de cada CLI. ' +
              'Las reglas de denegación no frenan un shell, así que con acceso al PC la ejecución de comandos está desactivada salvo que la actives.',
          },
          capacidades: {
            claude: {
              lee: true,
              edita: true,
              ejecuta: false,
              aislado: false,
              motivo:
                'Puede leer; edita y no ejecuta comandos. Windows: no hay sandbox del sistema; las reglas de denegación no frenan un shell. Shell desactivada (Windows con acceso al PC): actívala en Ajustes si aceptas el riesgo.',
            },
            gemini: {
              lee: false,
              edita: false,
              ejecuta: false,
              aislado: false,
              motivo:
                'Modo plan: sin herramientas, solo responde con lo que va en el prompt. Shell desactivada (Windows con acceso al PC): actívala en Ajustes si aceptas el riesgo.',
            },
            codex: {
              lee: true,
              edita: true,
              ejecuta: true,
              aislado: true,
              motivo: 'Edita dentro de su sandbox propio.',
            },
            deepseek: {
              lee: false,
              edita: false,
              ejecuta: false,
              aislado: true,
              motivo: 'Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada.',
            },
            aistudio: {
              lee: false,
              edita: false,
              ejecuta: false,
              aislado: true,
              motivo: 'Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada.',
            },
          },
        }),
      });
    });

    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'gemini');
    await page.keyboard.press('Escape');
    await abrirAjustes(page);

    await expect(page.locator('#fila-windows-shell')).toBeVisible();
    await expect(page.locator('#aviso-aislamiento')).toContainText('Sin aislamiento del sistema');
    await expect(page.locator('#aviso-aislamiento')).toContainText('Windows');
    await expect(page.locator('.cap-fila[data-ia="claude"] .cap-chip.bloqueada')).toContainText('🔒 Comandos');

    const avisoPlan = page.locator('#aviso-gemini-plan');
    await expect(avisoPlan).toBeVisible();
    await expect(avisoPlan).toContainText('Windows con acceso al PC');

    await page.locator('label.interruptor:has(#windows_permitir_shell)').click();
    await expect(avisoPlan).toBeHidden();
  });

  test('avisa en Linux sin bubblewrap cuando la edición de Gemini se degrada a modo plan', async ({
    page,
    servidor,
  }) => {
    let geminiEdita = false;
    await page.route('**/cuotas*', (r) =>
      r.fulfill({ json: { claude: { ok: false, error: 'mock' }, gemini: { ok: false, error: 'mock' }, actualizado: 0 } }),
    );
    await page.route('**/modelos*', (r) =>
      r.fulfill({ json: { claude: [], gemini: [], codex: [], deepseek: [], aistudio: [] } }),
    );
    await page.route('**/config', async (r) => {
      const cuerpo = JSON.parse(r.request().postData() || '{}');
      geminiEdita = Boolean(cuerpo.gemini_puede_editar);
      await r.fulfill({ json: { ...cuerpo, skills_fijas: [], idioma_ias: '' } });
    });
    await page.route('**/estado', async (r) => {
      await r.fulfill({
        json: {
          claude: true,
          gemini: true,
          codex: true,
          deepseek: false,
          aistudio: false,
          respondiendo: {},
          config: {
            claude_modelo: '',
            claude_esfuerzo: '',
            gemini_modelo: '',
            codex_modelo: '',
            codex_esfuerzo: '',
            deepseek_modelo: '',
            deepseek_esfuerzo: '',
            aistudio_modelo: '',
            aistudio_esfuerzo: '',
            claude_puede_editar: true,
            gemini_puede_editar: geminiEdita,
            codex_puede_editar: true,
            acceso_pc: false,
            sin_permisos: false,
            windows_permitir_shell: false,
            recursos: 'normal',
            skills_fijas: [],
            idioma_ias: '',
          },
          aislamiento: {
            disponible: false,
            activo: false,
            motor: 'ninguno',
            es_windows: false,
            motivo: 'No está instalado bubblewrap (bwrap).',
          },
          capacidades: {
            claude: { lee: true, edita: true, ejecuta: false, aislado: false, motivo: 'Puede leer; edita y no ejecuta comandos.' },
            gemini: geminiEdita
              ? {
                  lee: false,
                  edita: false,
                  ejecuta: false,
                  aislado: false,
                  motivo:
                    'Modo plan: sin herramientas, solo responde con lo que va en el prompt. La edición está pedida, pero sin aislamiento del sistema agy tendría shell libre: sigue en modo plan.',
                }
              : {
                  lee: false,
                  edita: false,
                  ejecuta: false,
                  aislado: false,
                  motivo: 'Modo plan: sin herramientas, solo responde con lo que va en el prompt.',
                },
            codex: { lee: true, edita: true, ejecuta: true, aislado: true, motivo: 'Edita dentro de su sandbox propio.' },
            deepseek: { lee: false, edita: false, ejecuta: false, aislado: true, motivo: 'Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada.' },
            aistudio: { lee: false, edita: false, ejecuta: false, aislado: true, motivo: 'Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada.' },
          },
        },
      });
    });

    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'gemini');
    await page.keyboard.press('Escape');
    await abrirAjustes(page);

    const avisoPlan = page.locator('#aviso-gemini-plan');
    const marca = page.locator('#mr-gemini-plan');
    await expect(avisoPlan).toBeVisible();
    await expect(avisoPlan).toContainText('activa «Gemini puede editar»');

    await page.locator('label.interruptor:has(#gemini_puede_editar)').click();
    await expect(avisoPlan).toBeVisible();
    await expect(avisoPlan).toHaveClass(/\baj-aviso\b/);
    await expect(avisoPlan).toContainText('bubblewrap');
    await expect(marca).toBeVisible();

    const esperaEstado = page.waitForResponse(
      (res) => res.url().endsWith('/estado') && res.request().method() === 'GET' && res.status() === 200,
    );
    await page.locator('#guardar-ajustes').click();
    await esperaEstado;

    const filaGemini = page.locator('#bloque-capacidades .cap-fila[data-ia="gemini"]');
    await expect(filaGemini.locator('.cap-chip.bloqueada')).toHaveText(['🔒 Edita', '🔒 Comandos']);
    await expect(avisoPlan).toBeVisible();
    await expect(avisoPlan).toContainText('bubblewrap');
    await expect(avisoPlan).not.toContainText('activa «Gemini puede editar»');
  });

  test('en Windows sin acceso al PC avisa de la degradación de Gemini y se quita al permitir comandos', async ({
    page,
    servidor,
  }) => {
    await page.route('**/cuotas*', (r) =>
      r.fulfill({ json: { claude: { ok: false, error: 'mock' }, gemini: { ok: false, error: 'mock' }, actualizado: 0 } }),
    );
    await page.route('**/modelos*', (r) =>
      r.fulfill({ json: { claude: [], gemini: [], codex: [], deepseek: [], aistudio: [] } }),
    );
    await page.route('**/estado', async (r) => {
      await r.fulfill({
        json: {
          claude: true,
          gemini: true,
          codex: true,
          deepseek: false,
          aistudio: false,
          respondiendo: {},
          config: {
            claude_modelo: '',
            claude_esfuerzo: '',
            gemini_modelo: '',
            codex_modelo: '',
            codex_esfuerzo: '',
            deepseek_modelo: '',
            deepseek_esfuerzo: '',
            aistudio_modelo: '',
            aistudio_esfuerzo: '',
            claude_puede_editar: true,
            gemini_puede_editar: true,
            codex_puede_editar: true,
            acceso_pc: false,
            sin_permisos: false,
            windows_permitir_shell: false,
            recursos: 'normal',
            skills_fijas: [],
            idioma_ias: '',
          },
          aislamiento: {
            disponible: false,
            activo: false,
            motor: 'ninguno',
            es_windows: true,
            motivo:
              'En Windows no hay sandbox del sistema: solo cuenta el sandbox propio de cada CLI. ' +
              'Las reglas de denegación no frenan un shell, así que con acceso al PC la ejecución de comandos está desactivada salvo que la actives.',
          },
          capacidades: {
            claude: {
              lee: true,
              edita: true,
              ejecuta: false,
              aislado: false,
              motivo:
                'Puede leer; edita y no ejecuta comandos. Windows: no hay sandbox del sistema; las reglas de denegación no frenan un shell.',
            },
            gemini: {
              lee: false,
              edita: false,
              ejecuta: false,
              aislado: false,
              motivo:
                'Modo plan: sin herramientas, solo responde con lo que va en el prompt. La edición está pedida, pero sin aislamiento del sistema agy tendría shell libre: sigue en modo plan.',
            },
            codex: { lee: true, edita: true, ejecuta: true, aislado: true, motivo: 'Edita dentro de su sandbox propio.' },
            deepseek: { lee: false, edita: false, ejecuta: false, aislado: true, motivo: 'Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada.' },
            aistudio: { lee: false, edita: false, ejecuta: false, aislado: true, motivo: 'Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada.' },
          },
        },
      });
    });

    await page.goto(`${servidor.url}/?chat=1`);
    await clicChip(page, 'gemini');
    await page.keyboard.press('Escape');
    await abrirAjustes(page);

    await expect(page.locator('#fila-windows-shell')).toBeVisible();
    const avisoPlan = page.locator('#aviso-gemini-plan');
    await expect(avisoPlan).toBeVisible();
    await expect(avisoPlan).toHaveClass(/\baj-aviso\b/);
    await expect(avisoPlan).toContainText('Windows no hay aislamiento del sistema');
    await expect(page.locator('#bloque-capacidades .cap-fila[data-ia="gemini"] .cap-chip.bloqueada')).toHaveText([
      '🔒 Edita',
      '🔒 Comandos',
    ]);

    await page.locator('label.interruptor:has(#windows_permitir_shell)').click();
    await expect(avisoPlan).toBeHidden();
  });
});

test.describe('05 · Popover de permisos', () => {
  test('cambia permisos al momento y pide confirmar los peligrosos', async ({ page, servidor }) => {
    await page.goto(`${servidor.url}/?chat=1`);
    const pastilla = page.locator('#permisos-pastilla');
    await pastilla.click();
    const pop = page.locator('#permisos-popover');
    await expect(pop).toBeVisible();
    await expect(pastilla).toHaveAttribute('aria-expanded', 'true');
    await expect(page.locator('#pp-nivel')).toHaveText('Estándar');
    const claude = pop.locator('[data-permiso="claude_puede_editar"]');
    const gemini = pop.locator('[data-permiso="gemini_puede_editar"]');
    await expect(claude).toHaveAttribute('aria-checked', 'true');
    await expect(gemini).toHaveAttribute('aria-checked', 'false');

    // Cancelar la confirmación no cambia nada ni llama a /config.
    let posts = 0;
    page.on('request', (r) => { if (r.method() === 'POST' && r.url().endsWith('/config')) posts++; });
    await gemini.click();
    const confirmar = pop.locator('.pp-confirmar');
    await expect(confirmar).toBeVisible();
    await confirmar.locator('.pp-no').click();
    await expect(confirmar).toBeHidden();
    await expect(gemini).toHaveAttribute('aria-checked', 'false');
    expect(posts).toBe(0);

    // Confirmar guarda solo ese campo.
    await gemini.click();
    const peticion = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/config'));
    await confirmar.locator('.pp-si').click();
    expect(JSON.parse((await peticion).postData() || '{}')).toEqual({ gemini_puede_editar: true });
    await expect(gemini).toHaveAttribute('aria-checked', 'true');
    await expect(page.locator('#pp-nivel')).toHaveText('Ampliado');
    await expect(page.locator('#mr-gemini-plan')).toBeHidden();

    // Uno normal se guarda sin confirmar.
    await claude.click();
    await expect(claude).toHaveAttribute('aria-checked', 'false');

    // Esc cierra y devuelve el foco a la pastilla.
    await page.keyboard.press('Escape');
    await expect(pop).toBeHidden();
    await expect(pastilla).toBeFocused();

    // Ajustes refleja lo guardado.
    await page.locator('#bl-ajustes').click();
    await expect(page.locator('#gemini_puede_editar')).toBeChecked();
    await expect(page.locator('#claude_puede_editar')).not.toBeChecked();
  });

  test('«Permisos» de la barra lateral abre el popover', async ({ page, servidor }) => {
    await page.goto(`${servidor.url}/?chat=1`);
    await page.locator('#bl-permisos').click();
    await expect(page.locator('#permisos-popover')).toBeVisible();
    await expect(page.locator('#panel-ajustes')).toBeHidden();
    await page.locator('#pp-ir-ajustes').click();
    await expect(page.locator('#permisos-popover')).toBeHidden();
    await expect(page.locator('.aj-permisos')).toBeVisible();
  });
});
