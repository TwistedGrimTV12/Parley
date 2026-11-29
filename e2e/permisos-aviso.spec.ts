import { test, expect } from './servidor-aislado';

test.describe('UI clásica: avisos del panel de permisos', () => {
  test('Gemini en modo plan lo avisa en el panel y en su botón, y desaparece al activar la edición', async ({
    page,
    servidor,
  }) => {
    await page.goto(`${servidor.url}/?chat=1`);
    const marca = page.locator('#mr-gemini-plan');
    await expect(marca).toBeVisible();
    await expect(page.locator('.modelo-rapido[data-ia="gemini"]')).toHaveAttribute('title', /Modo plan/);

    await page.locator('#ajustes').click();
    const aviso = page.locator('#aviso-gemini-plan');
    await expect(aviso).toBeVisible();
    await expect(aviso).toContainText('No puede abrir archivos');

    await page.locator('label.interruptor:has(#gemini_puede_editar)').click();
    await expect(aviso).toBeHidden();
    await expect(marca).toBeHidden();
  });

  test('el panel dice si el aislamiento del sistema está activo', async ({ page, servidor }) => {
    await page.goto(`${servidor.url}/?chat=1`);
    await page.locator('#ajustes').click();
    const aislamiento = page.locator('#aviso-aislamiento');
    await expect(aislamiento).toBeVisible();
    // El servidor de pruebas arranca con CHAT_IAS_SIN_AISLAMIENTO=1: debe decir la verdad.
    await expect(aislamiento).toContainText('Sin aislamiento del sistema');
  });
});
