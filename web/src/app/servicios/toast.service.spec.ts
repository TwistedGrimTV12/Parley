import { TestBed } from '@angular/core/testing';
import { ToastService } from './toast.service';

describe('ToastService', () => {
  let servicio: ToastService;

  beforeEach(() => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({});
    servicio = TestBed.inject(ToastService);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('añade el toast y lo cierra solo al cumplirse la duración', () => {
    servicio.mostrar('hola', 'aviso', 1000);
    expect(servicio.toasts().map((t) => t.texto)).toEqual(['hola']);

    vi.advanceTimersByTime(999);
    expect(servicio.toasts()).toHaveLength(1);

    vi.advanceTimersByTime(1);
    expect(servicio.toasts()).toEqual([]);
  });

  it('cerrar() quita solo el toast indicado', () => {
    const a = servicio.mostrar('a', 'aviso', 10000);
    servicio.mostrar('b', 'error', 10000);

    servicio.cerrar(a);

    expect(servicio.toasts().map((t) => t.texto)).toEqual(['b']);
    expect(servicio.toasts()[0].tipo).toBe('error');
  });

  it('guarda la acción opcional del toast', () => {
    const ejecutar = vi.fn();
    servicio.mostrar('con acción', 'aviso', 10000, { texto: 'Activar', ejecutar });

    servicio.toasts()[0].accion?.ejecutar();
    expect(ejecutar).toHaveBeenCalledTimes(1);
  });
});
