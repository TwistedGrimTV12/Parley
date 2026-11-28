import { Routes } from '@angular/router';
import { InstaladorComponent } from './instalador/instalador.component';

export const routes: Routes = [
  { path: '', component: InstaladorComponent },
  { path: '**', redirectTo: '' },
];
