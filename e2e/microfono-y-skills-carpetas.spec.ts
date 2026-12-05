import { test, expect } from './servidor-aislado';

test.use({ launchOptions: { args: ['--disable-gpu'] } });

test('carpetas de skills: crear, asignar, renombrar, filtrar en paleta / y persistir', async ({ page, servidor }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${servidor.url}/?chat=1`);

  const skillsJson = await page.evaluate(async () => {
    const token = document.querySelector('meta[name="chat-token"]')?.getAttribute('content') || '';
    const r = await fetch('/skills', { headers: { 'X-Chat-Token': token } });
    return r.json();
  });
  expect(Array.isArray(skillsJson.skills) && skillsJson.skills.length > 0).toBeTruthy();
  const skillReal: string = skillsJson.skills[0].nombre;

  await page.locator('#ajustes').click();
  await expect(page.locator('#panel-ajustes')).toBeVisible();

  await page.locator('#skill-carpeta-nueva').fill('Favoritas');
  await page.locator('#skill-carpeta-btn').click();

  const tarjeta = page.locator('.skill-carpeta', { hasText: 'Favoritas' });
  await expect(tarjeta).toBeVisible();

  const inputSkill = tarjeta.locator('.skill-carpeta-anadir');
  await inputSkill.fill(skillReal);
  await inputSkill.press('Enter');
  await expect(tarjeta.locator('.skill-carpeta-chip', { hasText: skillReal })).toBeVisible();

  // Persistencia tras recargar
  await page.reload();
  await page.locator('#ajustes').click();
  const tarjetaRecargada = page.locator('.skill-carpeta', { hasText: 'Favoritas' });
  await expect(tarjetaRecargada.locator('.skill-carpeta-chip', { hasText: skillReal })).toBeVisible();

  // Renombrar carpeta
  await tarjetaRecargada.getByRole('button', { name: /Renombrar carpeta Favoritas/i }).click();
  const inputEditar = page.locator('.skill-carpeta[data-carpeta="Favoritas"] .skill-carpeta-editar');
  await inputEditar.fill('Diseño UI');
  await inputEditar.press('Enter');
  await expect(page.locator('.skill-carpeta', { hasText: 'Diseño UI' })).toBeVisible();

  for (const tema of ['oscuro', 'claro']) {
    await page.evaluate(t => document.documentElement.setAttribute('data-tema', t), tema);
    await page.locator('.aj-skills-carpetas').scrollIntoViewIfNeeded();
    await page.screenshot({ animations: 'disabled', path: `test-results/skills-carpetas-${tema}.png` });
  }

  await page.locator('#cerrar-ajustes').click();

  // Paleta / agrupa por carpeta y busca por nombre de carpeta
  const entrada = page.locator('#texto');
  await entrada.fill('/');
  await expect(page.locator('#paleta')).toBeVisible();
  await expect(page.locator('#paleta .grupo', { hasText: '📁 Diseño UI (1)' })).toBeVisible();

  await entrada.fill('/Diseño');
  await expect(page.locator('#paleta .opcion', { hasText: skillReal })).toBeVisible();
  await entrada.fill('');

  // Eliminar carpeta y confirmar que desaparece
  await page.locator('#ajustes').click();
  await page.locator('.skill-carpeta', { hasText: 'Diseño UI' }).getByRole('button', { name: /Eliminar carpeta/i }).click();
  await expect(page.locator('.skill-carpeta')).toHaveCount(0);
});

test('dictado por micrófono: selector, persistencia, transcripción y fallback sin Web Speech', async ({ page, servidor }) => {
  await page.addInitScript(() => {
    const calls: unknown[] = [];
    (window as unknown as { __parleyMicCalls: unknown[] }).__parleyMicCalls = calls;
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: {
        enumerateDevices: async () => [
          { kind: 'audioinput', deviceId: 'mic-1', label: 'Micrófono integrado' },
          { kind: 'audioinput', deviceId: 'mic-2', label: 'USB Condensador' },
        ],
        getUserMedia: async (constraints: unknown) => {
          calls.push(constraints);
          return { getTracks: () => [{ stop: () => {} }] };
        },
        addEventListener: () => {},
      },
    });

    class FakeSpeechRecognition {
      lang = '';
      continuous = false;
      interimResults = false;
      onresult: ((e: unknown) => void) | null = null;
      onerror: ((e: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        setTimeout(() => {
          this.onresult?.({
            results: [{ isFinal: false, 0: { transcript: 'hola' } }],
          });
        }, 30);
        setTimeout(() => {
          this.onresult?.({
            results: [{ isFinal: true, 0: { transcript: 'hola mundo' } }],
          });
        }, 60);
      }
      stop() {
        this.onend?.();
      }
    }
    (window as unknown as { SpeechRecognition: unknown }).SpeechRecognition = FakeSpeechRecognition;
  });

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${servidor.url}/?chat=1`);

  await page.locator('#dictar-menu-btn').click();
  await expect(page.locator('#dictar-popover')).toBeVisible();
  await page.locator('#microfono-select').selectOption('mic-2');
  await expect(page.locator('#dictar-estado')).toContainText('Micrófono guardado');

  for (const tema of ['oscuro', 'claro']) {
    await page.evaluate(t => document.documentElement.setAttribute('data-tema', t), tema);
    await page.screenshot({ animations: 'disabled', path: `test-results/microfono-${tema}.png` });
  }

  // Persiste tras recargar y pasa deviceId exacto a getUserMedia
  await page.reload();
  await page.locator('#dictar-menu-btn').click();
  await expect(page.locator('#microfono-select')).toHaveValue('mic-2');
  await page.keyboard.press('Escape');
  await expect(page.locator('#dictar-popover')).toBeHidden();

  await page.locator('#dictar').click();
  await expect(page.locator('#dictar')).toHaveClass(/grabando/);
  await expect(page.locator('#texto')).toHaveValue('hola mundo');

  const calls = await page.evaluate(() => (window as unknown as { __parleyMicCalls: unknown[] }).__parleyMicCalls);
  expect(calls).toEqual([{ audio: { deviceId: { exact: 'mic-2' } } }]);

  await page.locator('#dictar').click();
  await expect(page.locator('#dictar')).not.toHaveClass(/grabando/);

  // Móvil 390x844 con popover abierto
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('#dictar-menu-btn').click();
  await expect(page.locator('#dictar-popover')).toBeVisible();
  await expect(page.locator('#dictar-estado')).not.toContainText('Escuchando');
  await page.screenshot({ animations: 'disabled', path: 'test-results/microfono-movil.png' });

  // Fallback si no hay SpeechRecognition
  await page.evaluate(() => {
    delete (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition;
    delete (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition;
  });
  await page.locator('#dictar').click();
  await expect(page.locator('#dictar-estado')).toContainText('Web Speech API');
});
