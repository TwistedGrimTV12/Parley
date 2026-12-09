import { Page } from '@playwright/test';

// El popover «Quién responde» empieza cerrado y se cierra al pulsar fuera: se abre solo si hace falta.
export async function abrirQuien(page: Page) {
  const pop = page.locator('#quien-popover');
  if (await pop.isHidden()) await page.locator('#quien-pastilla').click();
  await pop.waitFor({ state: 'visible' });
}

export async function clicChip(page: Page, ia: string) {
  await abrirQuien(page);
  await page.locator(`.quien-chip[data-valor="${ia}"]`).click();
}

// El historial y «Nuevo chat» viven en la barra lateral; en pantalla estrecha es un cajón que hay que abrir.
async function abrirCajon(page: Page, sel: string) {
  const el = page.locator(sel);
  const abrir = page.locator('#bl-abrir');   // solo se muestra con el cajón cerrado en pantalla estrecha
  if (await abrir.isVisible()) await abrir.click();
  await el.waitFor({ state: 'visible' });
  return el;
}
export async function abrirHistorial(page: Page) { await (await abrirCajon(page, '#bl-historial')).click(); }
export async function nuevoChat(page: Page) { await (await abrirCajon(page, '#bl-nuevo')).click(); }
export async function abrirAjustes(page: Page) { await (await abrirCajon(page, '#bl-ajustes')).click(); }
