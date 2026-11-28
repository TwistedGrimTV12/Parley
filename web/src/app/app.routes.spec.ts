import { routes } from './app.routes';
import { ChatComponent } from './chat/chat.component';
import { InstaladorComponent } from './instalador/instalador.component';

describe('rutas', () => {
  it('el instalador sigue siendo la ruta raíz', () => {
    expect(routes.find((r) => r.path === '')?.component).toBe(InstaladorComponent);
  });

  it('existe la ruta chat con su título', () => {
    const ruta = routes.find((r) => r.path === 'chat');
    expect(ruta?.component).toBe(ChatComponent);
    expect(ruta?.title).toBe('Parley — Conversaciones');
  });

  it('el comodín va al final y redirige a la raíz', () => {
    const ultima = routes[routes.length - 1];
    expect(ultima.path).toBe('**');
    expect(ultima.redirectTo).toBe('');
  });
});
