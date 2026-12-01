import { TestBed } from '@angular/core/testing';
import { ApiService } from './api.service';
import { AvisosUsoService } from './avisos-uso.service';
import { RespuestaCuotas } from './avisos-uso';
import { ToastService } from './toast.service';

const CUOTA_ALTA: RespuestaCuotas = {
  claude: { ok: true, limites: [{ nombre: 'Sesión actual (5 h)', usado: 95, reinicia: null }] },
};

class NotificacionFalsa {
  static permission: NotificationPermission = 'granted';
  static pedidas = 0;
  static creadas: { titulo: string; opciones: NotificationOptions }[] = [];
  static requestPermission = vi.fn(async () => NotificacionFalsa.permission);

  constructor(titulo: string, opciones: NotificationOptions = {}) {
    NotificacionFalsa.creadas.push({ titulo, opciones });
  }
}

describe('AvisosUsoService', () => {
  let api: { get: ReturnType<typeof vi.fn> };
  let servicio: AvisosUsoService;
  let toasts: ToastService;

  beforeEach(() => {
    localStorage.clear();
    NotificacionFalsa.permission = 'granted';
    NotificacionFalsa.creadas = [];
    NotificacionFalsa.requestPermission.mockClear();
    vi.stubGlobal('Notification', NotificacionFalsa);
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });

    api = { get: vi.fn() };
    TestBed.configureTestingModule({ providers: [{ provide: ApiService, useValue: api }] });
    servicio = TestBed.inject(AvisosUsoService);
    toasts = TestBed.inject(ToastService);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
    delete (document as unknown as Record<string, unknown>)['hidden'];
  });

  it('muestra un toast con el aviso y guarda la ventana en localStorage', () => {
    const avisos = servicio.procesar(CUOTA_ALTA);

    expect(avisos).toHaveLength(1);
    const lista = toasts.toasts();
    expect(lista).toHaveLength(1);
    expect(lista[0].texto).toBe('Claude: llevas el 95 % de la sesión de 5 h.');
    expect(JSON.parse(localStorage.getItem('avisos_uso') ?? '{}')).toEqual({ 'claude:sesion': 0 });
  });

  it('no repite el aviso en la misma ventana, aunque se vuelva a consultar', () => {
    servicio.procesar(CUOTA_ALTA);
    const segundo = servicio.procesar(CUOTA_ALTA);

    expect(segundo).toEqual([]);
    expect(toasts.toasts()).toHaveLength(1);
  });

  it('no avisa ni rompe si /cuotas falla', async () => {
    api.get.mockRejectedValue(new Error('sin conexión'));

    await expect(servicio.revisar()).resolves.toEqual([]);
    expect(toasts.toasts()).toEqual([]);
  });

  it('pide /cuotas con revisar() y procesa la respuesta', async () => {
    api.get.mockResolvedValue(CUOTA_ALTA);

    const avisos = await servicio.revisar();

    expect(api.get).toHaveBeenCalledWith('/cuotas');
    expect(avisos).toHaveLength(1);
  });

  it('manda notificación del navegador si la pestaña está oculta y hay permiso', () => {
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });

    servicio.procesar(CUOTA_ALTA);

    expect(NotificacionFalsa.creadas).toHaveLength(1);
    expect(NotificacionFalsa.creadas[0].titulo).toBe('Parley: límite de uso');
    expect(NotificacionFalsa.creadas[0].opciones.body).toBe('Claude: llevas el 95 % de la sesión de 5 h.');
    expect(NotificacionFalsa.creadas[0].opciones.tag).toBe('parley-uso-claude:sesion');
  });

  it('no manda notificación con la pestaña a la vista', () => {
    servicio.procesar(CUOTA_ALTA);
    expect(NotificacionFalsa.creadas).toEqual([]);
  });

  it('no manda notificación si el permiso fue denegado', () => {
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
    NotificacionFalsa.permission = 'denied';

    servicio.procesar(CUOTA_ALTA);

    expect(NotificacionFalsa.creadas).toEqual([]);
    expect(toasts.toasts()[0].accion).toBeUndefined();
  });

  it('ofrece activar notificaciones en el toast si el permiso aún no se ha pedido', async () => {
    NotificacionFalsa.permission = 'default';

    servicio.procesar(CUOTA_ALTA);
    const accion = toasts.toasts()[0].accion;
    expect(accion?.texto).toBe('Activar avisos del navegador');

    accion?.ejecutar();
    await Promise.resolve();
    expect(NotificacionFalsa.requestPermission).toHaveBeenCalledTimes(1);
  });
});
