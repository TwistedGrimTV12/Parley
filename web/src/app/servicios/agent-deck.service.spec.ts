import { TestBed } from '@angular/core/testing';
import { AgentDeckService } from './agent-deck.service';
import { ApiService } from './api.service';
import { NAVEGADOR, Navegador, PestanaNavegador } from './navegador';

describe('AgentDeckService', () => {
  let get: ReturnType<typeof vi.fn>;
  let post: ReturnType<typeof vi.fn>;
  let abrirPestanaEnBlanco: ReturnType<typeof vi.fn<Navegador['abrirPestanaEnBlanco']>>;
  let abrirEnNuevaPestana: ReturnType<typeof vi.fn<Navegador['abrirEnNuevaPestana']>>;
  let navegar: ReturnType<typeof vi.fn<PestanaNavegador['navegar']>>;
  let cerrarSiEnBlanco: ReturnType<typeof vi.fn<PestanaNavegador['cerrarSiEnBlanco']>>;
  let pestana: PestanaNavegador;
  let navegador: Navegador;
  let servicio: AgentDeckService;

  beforeEach(() => {
    vi.useFakeTimers();
    get = vi.fn();
    post = vi.fn();
    navegar = vi.fn<PestanaNavegador['navegar']>();
    cerrarSiEnBlanco = vi.fn<PestanaNavegador['cerrarSiEnBlanco']>();
    pestana = {
      closed: false,
      navegar,
      cerrarSiEnBlanco,
    };
    abrirPestanaEnBlanco = vi.fn<Navegador['abrirPestanaEnBlanco']>().mockReturnValue(pestana);
    abrirEnNuevaPestana = vi.fn<Navegador['abrirEnNuevaPestana']>().mockReturnValue(true);
    navegador = {
      ir: vi.fn(),
      descargar: vi.fn(),
      abrirPestanaEnBlanco,
      abrirEnNuevaPestana,
    };
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: { get, post } },
        { provide: NAVEGADOR, useValue: navegador },
      ],
    });
    servicio = TestBed.inject(AgentDeckService);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('cargarEstado() activa disponible y guarda la URL cuando agent_deck está presente', async () => {
    get.mockResolvedValue({ agent_deck: true, agent_deck_url: 'http://127.0.0.1:8420/' });

    await servicio.cargarEstado();

    expect(get).toHaveBeenCalledWith('/estado');
    expect(servicio.disponible()).toBe(true);
    expect(servicio.url()).toBe('http://127.0.0.1:8420/');
  });

  it('cargarEstado() ignora errores sin lanzar ni activar el botón', async () => {
    get.mockRejectedValue(new Error('Sin conexión'));

    await expect(servicio.cargarEstado()).resolves.toBeUndefined();
    expect(servicio.disponible()).toBe(false);
  });

  it('abrir() abre pestaña en blanco, llama POST /agent-deck/abrir, redirige y avisa si se inició', async () => {
    post.mockResolvedValue({ ok: true, url: 'http://127.0.0.1:8420/', iniciado: true });

    await servicio.abrir();

    expect(navegador.abrirPestanaEnBlanco).toHaveBeenCalledWith(
      'parley-agent-deck',
      'Iniciando Agent Deck…',
      'Iniciando Agent Deck web…',
    );
    expect(post).toHaveBeenCalledWith('/agent-deck/abrir', {});
    expect(pestana.navegar).toHaveBeenCalledWith('http://127.0.0.1:8420/');
    expect(servicio.aviso()).toEqual({ tipo: 'ok', texto: 'Agent Deck web iniciado.' });
    expect(servicio.abriendo()).toBe(false);

    vi.advanceTimersByTime(2500);
    expect(servicio.aviso()).toBeNull();
  });

  it('abrir() no muestra aviso de inicio cuando reutiliza una instancia ya abierta', async () => {
    post.mockResolvedValue({ ok: true, url: 'http://127.0.0.1:8420/', iniciado: false });

    await servicio.abrir();

    expect(pestana.navegar).toHaveBeenCalledWith('http://127.0.0.1:8420/');
    expect(servicio.aviso()).toBeNull();
  });

  it('si el navegador bloquea las ventanas emergentes, muestra un aviso con la URL', async () => {
    abrirPestanaEnBlanco.mockReturnValue(null);
    abrirEnNuevaPestana.mockReturnValue(false);
    post.mockResolvedValue({ ok: true, url: 'http://127.0.0.1:8420/', iniciado: true });

    await servicio.abrir();

    expect(navegador.abrirEnNuevaPestana).toHaveBeenCalledWith('http://127.0.0.1:8420/');
    expect(servicio.aviso()).toEqual({
      tipo: 'aviso',
      texto:
        'Agent Deck web listo en http://127.0.0.1:8420/ (permite las ventanas emergentes para abrirlo automáticamente).',
      url: 'http://127.0.0.1:8420/',
    });
  });

  it('si el servidor falla, cierra la pestaña en blanco y muestra el error', async () => {
    post.mockRejectedValue(new Error('No encuentro agent-deck instalado en este equipo.'));

    await servicio.abrir();

    expect(pestana.cerrarSiEnBlanco).toHaveBeenCalledTimes(1);
    expect(servicio.aviso()).toEqual({
      tipo: 'error',
      texto: 'No pude abrir Agent Deck web: No encuentro agent-deck instalado en este equipo.',
    });
    expect(servicio.abriendo()).toBe(false);
  });

  it('ignora clics duplicados mientras ya está abriendo', async () => {
    let resolver!: (v: { ok: boolean; url: string; iniciado: boolean }) => void;
    post.mockImplementation(
      () =>
        new Promise((r) => {
          resolver = r;
        }),
    );

    const primera = servicio.abrir();
    const segunda = servicio.abrir();
    expect(post).toHaveBeenCalledTimes(1);

    resolver({ ok: true, url: 'http://127.0.0.1:8420/', iniciado: false });
    await Promise.all([primera, segunda]);
  });
});
