import { test, expect } from './servidor-aislado';

test.use({ launchOptions: { args: ['--disable-gpu'] } });

test('la memoria baja avisa sin dejar el turno en espera', async ({ page, servidor }) => {
  await page.route('**/ronda/eventos*', (r) =>
    r.fulfill({
      contentType: 'application/x-ndjson',
      body: [
        { t: 'turno', ia: 'claude', n: 0, de: 1 },
        { t: 'cola', motivo: 'memoria', libre_mb: 500, minimo_mb: 2048 },
        { t: 'cola', motivo: 'fin' },
        { t: 'ronda_fin' },
      ].map((e) => JSON.stringify(e)).join('\n') + '\n',
    }),
  );
  await page.goto(`${servidor.url}/?chat=1`);

  await page.evaluate(async () => {
    // @ts-expect-error app.js expone leerRonda y CONV en el script clásico.
    await leerRonda(CONV, 0, ['claude']);
  });

  await expect(page.locator('#toasts .toast-aviso')).toContainText('Poca memoria libre (0.5 GB): puede ir lento.');
  await expect(page.locator('#toasts .toast-aviso')).not.toContainText('esperando');
});
