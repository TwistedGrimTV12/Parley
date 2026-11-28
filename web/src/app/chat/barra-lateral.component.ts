import { Component, OnInit, inject } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { ConversacionesService, SIN_PROYECTO } from '../servicios/conversaciones.service';
import { FilaConversacionComponent } from './fila-conversacion.component';

@Component({
  selector: 'app-barra-lateral',
  imports: [FilaConversacionComponent],
  templateUrl: './barra-lateral.component.html',
  host: { class: 'barra-host' },
})
export class BarraLateralComponent implements OnInit {
  protected readonly servicio = inject(ConversacionesService);

  readonly t = TEXTOS_ES.conversaciones;
  readonly SIN_PROYECTO = SIN_PROYECTO;

  readonly haySueltas = this.servicio.haySueltas;

  ngOnInit(): void {
    void this.servicio.cargar();
  }

  reintentar(): void {
    void this.servicio.cargar();
  }

  buscar(texto: string): void {
    this.servicio.busqueda.set(texto);
  }

  filtrar(valor: string): void {
    this.servicio.elegirFiltro(valor);
  }
}
