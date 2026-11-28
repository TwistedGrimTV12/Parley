import { Component } from '@angular/core';
import { BotonAgentDeckComponent } from '../compartido/boton-agent-deck.component';
import { TEXTOS_ES } from '../i18n/es';
import { BarraLateralComponent } from './barra-lateral.component';

@Component({
  selector: 'app-chat',
  imports: [BarraLateralComponent, BotonAgentDeckComponent],
  templateUrl: './chat.component.html',
})
export class ChatComponent {
  readonly t = TEXTOS_ES;
}
