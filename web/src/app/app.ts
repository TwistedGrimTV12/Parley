import { Component, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { AvisosUsoService } from './servicios/avisos-uso.service';
import { ToastsComponent } from './toasts/toasts.component';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, ToastsComponent],
  templateUrl: './app.html',
})
export class App {
  constructor() {
    // Avisos de límite de uso (sesión 5 h y semanal) para toda la aplicación.
    inject(AvisosUsoService).iniciar();
  }
}
