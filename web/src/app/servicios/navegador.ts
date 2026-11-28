import { InjectionToken } from '@angular/core';

/** Referencia mínima a una pestaña abierta en el gesto del clic, para redirigirla luego. */
export interface PestanaNavegador {
  readonly closed: boolean;
  navegar(url: string): void;
  cerrarSiEnBlanco(): void;
}

/** Acciones que dependen del navegador; se inyectan para poder probarlas sin `window`. */
export interface Navegador {
  ir(url: string): void;
  descargar(nombre: string, contenido: string, mime: string): void;
  abrirPestanaEnBlanco(nombre: string, titulo: string, mensaje: string): PestanaNavegador | null;
  abrirEnNuevaPestana(url: string): boolean;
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
    abrirPestanaEnBlanco: (nombre, titulo, mensaje) => {
      const win = window.open('', nombre);
      if (!win) return null;
      try {
        win.opener = null;
        if (win.location.href === 'about:blank') {
          win.document.title = titulo;
          win.document.body.textContent = mensaje;
        }
      } catch {
        // Ignorar si el navegador restringe acceso a la ventana recién abierta.
      }
      return {
        get closed() {
          return win.closed;
        },
        navegar: (url: string) => {
          win.location.href = url;
          win.focus?.();
        },
        cerrarSiEnBlanco: () => {
          try {
            if (!win.closed && win.location.href === 'about:blank') win.close();
          } catch {
            // Ignorar si ya no es accesible.
          }
        },
      };
    },
    abrirEnNuevaPestana: (url) => window.open(url, '_blank', 'noopener') !== null,
  }),
});
