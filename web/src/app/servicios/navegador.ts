import { InjectionToken } from '@angular/core';

/** Acciones que dependen del navegador; se inyectan para poder probarlas sin `window`. */
export interface Navegador {
  ir(url: string): void;
  descargar(nombre: string, contenido: string, mime: string): void;
}

export const NAVEGADOR = new InjectionToken<Navegador>('NAVEGADOR', {
  providedIn: 'root',
  factory: (): Navegador => ({
    ir: (url) => window.location.assign(url),
    descargar: (nombre, contenido, mime) => {
      const url = URL.createObjectURL(new Blob([contenido], { type: mime }));
      const a = document.createElement('a');
      a.href = url;
      a.download = nombre;
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    },
  }),
});
