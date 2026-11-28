import { Routes } from '@angular/router';
import { ChatComponent } from './chat/chat.component';
import { TEXTOS_ES } from './i18n/es';
import { InstaladorComponent } from './instalador/instalador.component';

export const routes: Routes = [
  { path: '', component: InstaladorComponent },
  { path: 'chat', component: ChatComponent, title: TEXTOS_ES.chat.titulo },
  { path: '**', redirectTo: '' },
];
