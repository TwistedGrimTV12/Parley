import { Component, OnInit, computed, inject } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { AgentDeckService } from '../servicios/agent-deck.service';

@Component({
  selector: 'app-boton-agent-deck',
  templateUrl: './boton-agent-deck.component.html',
})
export class BotonAgentDeckComponent implements OnInit {
  readonly servicio = inject(AgentDeckService);
  readonly t = TEXTOS_ES.agentDeck;

  readonly tituloBoton = computed(() => {
    const url = this.servicio.url();
    return url ? this.t.tituloConUrl(url) : this.t.titulo;
  });

  ngOnInit(): void {
    void this.servicio.cargarEstado();
  }

  abrir(): void {
    void this.servicio.abrir();
  }
}
