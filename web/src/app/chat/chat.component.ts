import { Component } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { BarraLateralComponent } from './barra-lateral.component';

@Component({
  selector: 'app-chat',
  imports: [BarraLateralComponent],
  templateUrl: './chat.component.html',
})
export class ChatComponent {
  readonly t = TEXTOS_ES;
}
