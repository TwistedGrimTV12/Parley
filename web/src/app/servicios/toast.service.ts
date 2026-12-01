import { Injectable, signal } from '@angular/core';

export type TipoToast = 'aviso' | 'error' | 'info';

export interface AccionToast {
  texto: string;
  ejecutar: () => void;
}

export interface Toast {
  id: number;
  texto: string;
  tipo: TipoToast;
  accion?: AccionToast;
}

/** Avisos temporales que no ensucian el chat. Se cierran solos tras `duracion` ms. */
@Injectable({ providedIn: 'root' })
export class ToastService {
  readonly toasts = signal<Toast[]>([]);
  private siguiente = 1;

  mostrar(texto: string, tipo: TipoToast = 'aviso', duracion = 4500, accion?: AccionToast): number {
    const id = this.siguiente++;
    this.toasts.update((lista) => [...lista, { id, texto, tipo, accion }]);
    setTimeout(() => this.cerrar(id), duracion);
    return id;
  }

  cerrar(id: number): void {
    this.toasts.update((lista) => lista.filter((t) => t.id !== id));
  }
}
