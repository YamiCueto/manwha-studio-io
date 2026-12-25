import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () =>
      import('./features/editor/editor-shell.component').then((m) => m.EditorShellComponent),
  },
  {
    path: '**',
    redirectTo: '',
  },
];
