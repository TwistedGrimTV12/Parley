import { Component, inject } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { ToastService } from '../servicios/toast.service';

/** Pila de avisos temporales, fija en la esquina inferior derecha. */
@Component({
  selector: 'app-toasts',
  templateUrl: './toasts.component.html',
  styles: `
    .toasts {
      position: fixed;
      right: 1rem;
      bottom: 1rem;
      z-index: 1000;
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
      max-width: min(26rem, calc(100vw - 2rem));
    }
    .toast {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      padding: 0.6rem 0.75rem;
      border-radius: 0.5rem;
      background: #1f2328;
      color: #f6f8fa;
      box-shadow: 0 4px 16px rgb(0 0 0 / 0.25);
      font-size: 0.9rem;
    }
    .toast--error { background: #8c1d18; }
    .toast__texto { flex: 1; }
    .toast__accion, .toast__cerrar {
      border: 0;
      background: transparent;
      color: inherit;
      cursor: pointer;
      font: inherit;
      text-decoration: underline;
      padding: 0.2rem 0.3rem;
    }
    .toast__cerrar { text-decoration: none; font-size: 1.1rem; line-height: 1; }
  `,
})
export class ToastsComponent {
  protected readonly servicio = inject(ToastService);
  protected readonly textos = TEXTOS_ES.avisos;
}
