import { Routes } from '@angular/router';
import { TEXTOS_ES } from './i18n/es';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () =>
      import('./instalador/instalador.component').then((m) => m.InstaladorComponent),
  },
  {
    path: 'chat',
    loadComponent: () => import('./chat/chat.component').then((m) => m.ChatComponent),
    title: TEXTOS_ES.chat.titulo,
  },
  { path: '**', redirectTo: '' },
];
