import { routes } from './app.routes';
import { ChatComponent } from './chat/chat.component';
import { InstaladorComponent } from './instalador/instalador.component';

describe('rutas', () => {
  it('el instalador se carga de forma diferida en la ruta raíz', async () => {
    const ruta = routes.find((r) => r.path === '');
    expect(ruta?.component).toBeUndefined();
    expect(await ruta?.loadComponent?.()).toBe(InstaladorComponent);
  });

  it('el chat se carga de forma diferida con su título', async () => {
    const ruta = routes.find((r) => r.path === 'chat');
    expect(ruta?.component).toBeUndefined();
    expect(await ruta?.loadComponent?.()).toBe(ChatComponent);
    expect(ruta?.title).toBe('Parley — Conversaciones');
  });

  it('el comodín va al final y redirige a la raíz', () => {
    const ultima = routes[routes.length - 1];
    expect(ultima.path).toBe('**');
    expect(ultima.redirectTo).toBe('');
  });
});
