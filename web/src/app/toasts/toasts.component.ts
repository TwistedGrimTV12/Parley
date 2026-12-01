import { Component, inject } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { ToastService } from '../servicios/toast.service';

/**
 * Pila de avisos temporales, fija en la esquina inferior derecha.
 * Sus estilos están en src/styles.css: la CSP del servidor (`style-src 'self'`) bloquea los <style> en línea.
 */
@Component({
  selector: 'app-toasts',
  templateUrl: './toasts.component.html',
})
export class ToastsComponent {
  protected readonly servicio = inject(ToastService);
  protected readonly textos = TEXTOS_ES.avisos;
}
