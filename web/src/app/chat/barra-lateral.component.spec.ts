import { computed, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Conversacion, ConversacionesService, SIN_PROYECTO } from '../servicios/conversaciones.service';
import { BarraLateralComponent } from './barra-lateral.component';

function conv(id: string, titulo: string, proyecto = ''): Conversacion {
  return { id, titulo, actualizada: 1000, mensajes: 2, respondiendo: false, proyecto };
}

describe('BarraLateralComponent', () => {
  let fixture: ComponentFixture<BarraLateralComponent>;
  let raiz: HTMLElement;
  let cargar: ReturnType<typeof vi.fn>;
  let elegirFiltro: ReturnType<typeof vi.fn>;
  let lista: ReturnType<typeof signal<Conversacion[]>>;
  let busqueda: ReturnType<typeof signal<string>>;
  let proyectoFiltro: ReturnType<typeof signal<string>>;
  let cargando: ReturnType<typeof signal<boolean>>;
  let error: ReturnType<typeof signal<string | null>>;
  let aviso: ReturnType<typeof signal<string>>;

  function montar(): void {
    const visibles = computed(() => {
      const texto = busqueda().toLowerCase();
      return lista().filter((c) => c.titulo.toLowerCase().includes(texto));
    });
    const proyectos = computed(() =>
      [...new Set(lista().map((c) => c.proyecto).filter((p) => p !== ''))].sort(),
    );
    const haySueltas = computed(
      () => proyectos().length > 0 && lista().some((c) => c.proyecto === ''),
    );
    TestBed.configureTestingModule({
      providers: [
        {
          provide: ConversacionesService,
          useValue: {
            lista, busqueda, proyectoFiltro, cargando, error, aviso, visibles, proyectos, haySueltas,
            cargar, elegirFiltro,
            abrir: vi.fn(), renombrar: vi.fn(), mover: vi.fn(), exportar: vi.fn(), borrar: vi.fn(),
          },
        },
      ],
    });
    fixture = TestBed.createComponent(BarraLateralComponent);
    fixture.detectChanges();
    raiz = fixture.nativeElement as HTMLElement;
  }

  const q = <T extends HTMLElement>(sel: string): T | null => raiz.querySelector<T>(sel);
  const filas = (): NodeListOf<Element> => raiz.querySelectorAll('app-fila-conversacion');

  beforeEach(() => {
    cargar = vi.fn().mockResolvedValue(undefined);
    elegirFiltro = vi.fn();
    lista = signal<Conversacion[]>([]);
    busqueda = signal('');
    proyectoFiltro = signal('');
    cargando = signal(false);
    error = signal<string | null>(null);
    aviso = signal('');
  });

  it('es un aside «Conversaciones» y llama a cargar() una sola vez al iniciar', () => {
    montar();
    expect(q('aside[aria-label="Conversaciones"]')).not.toBeNull();
    expect(cargar).toHaveBeenCalledTimes(1);
  });

  it('muestra un estado accesible mientras carga', () => {
    cargando.set(true);
    montar();
    const estado = q('.barra-cargando[role="status"]');
    expect(estado?.textContent).toContain('Cargando conversaciones…');
  });

  it('pinta una fila por cada conversación visible, dentro de una lista', () => {
    lista.set([conv('a', 'Uno'), conv('b', 'Dos'), conv('c', 'Tres')]);
    montar();
    const lst = q('[role="list"][aria-label="Lista de conversaciones"]')!;
    expect(lst.querySelectorAll('app-fila-conversacion').length).toBe(3);
    expect(filas()[0].getAttribute('role')).toBe('listitem');
  });

  it('escribir en el buscador actualiza busqueda y filtra las filas', () => {
    lista.set([conv('a', 'Viaje a Lima'), conv('b', 'Receta')]);
    montar();
    const buscador = q<HTMLInputElement>('[aria-label="Buscar conversaciones"]')!;
    expect(buscador.getAttribute('type')).toBe('search');
    buscador.value = 'lima';
    buscador.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
    expect(busqueda()).toBe('lima');
    expect(filas().length).toBe(1);
  });

  describe('aviso para lectores de pantalla', () => {
    it('hay una región role=status educada, siempre presente, aunque vacía', () => {
      montar();
      const region = q('[data-aviso]')!;
      expect(region.getAttribute('role')).toBe('status');
      expect(region.getAttribute('aria-live')).toBe('polite');
      expect(region.textContent?.trim()).toBe('');
    });

    it('muestra el aviso del servicio', () => {
      montar();
      aviso.set('«Plan» borrada.');
      fixture.detectChanges();
      expect(q('[data-aviso]')!.textContent?.trim()).toBe('«Plan» borrada.');
    });
  });

  describe('filtro de proyecto', () => {
    const opciones = (): string[] =>
      Array.from(q<HTMLSelectElement>('[aria-label="Filtrar por proyecto"]')!.options).map((o) =>
        o.textContent!.trim(),
      );

    it('ofrece «Todos los proyectos», los proyectos y «Sin proyecto» si hay sueltas', () => {
      lista.set([conv('a', 'Uno', 'Beta'), conv('b', 'Dos', 'Alfa'), conv('c', 'Tres')]);
      montar();
      expect(opciones()).toEqual(['Todos los proyectos', 'Alfa', 'Beta', 'Sin proyecto']);
    });

    it('no ofrece «Sin proyecto» si todas tienen proyecto', () => {
      lista.set([conv('a', 'Uno', 'Alfa')]);
      montar();
      expect(opciones()).toEqual(['Todos los proyectos', 'Alfa']);
    });

    it('no ofrece «Sin proyecto» si no existe ningún proyecto', () => {
      lista.set([conv('a', 'Uno')]);
      montar();
      expect(opciones()).toEqual(['Todos los proyectos']);
    });

    it('cambiar el select llama a elegirFiltro(valor), con el centinela para «Sin proyecto»', () => {
      lista.set([conv('a', 'Uno', 'Alfa'), conv('b', 'Dos')]);
      montar();
      const select = q<HTMLSelectElement>('[aria-label="Filtrar por proyecto"]')!;
      select.value = 'Alfa';
      select.dispatchEvent(new Event('change', { bubbles: true }));
      expect(elegirFiltro).toHaveBeenLastCalledWith('Alfa');
      select.value = SIN_PROYECTO;
      select.dispatchEvent(new Event('change', { bubbles: true }));
      expect(elegirFiltro).toHaveBeenLastCalledWith(SIN_PROYECTO);
    });

    it('refleja el filtro guardado', () => {
      lista.set([conv('a', 'Uno', 'Alfa'), conv('b', 'Dos', 'Beta')]);
      proyectoFiltro.set('Beta');
      montar();
      expect(q<HTMLSelectElement>('[aria-label="Filtrar por proyecto"]')!.value).toBe('Beta');
    });
  });

  describe('estados vacíos', () => {
    it('sin conversaciones guardadas', () => {
      montar();
      expect(raiz.textContent).toContain(
        'Aún no hay conversaciones guardadas. Se guardan solas desde tu próximo mensaje.',
      );
      expect(q('[role="list"]')).toBeNull();
    });

    it('con datos pero sin coincidencias', () => {
      lista.set([conv('a', 'Uno')]);
      busqueda.set('zzz');
      montar();
      expect(raiz.textContent).toContain('Ninguna coincide.');
      expect(raiz.textContent).not.toContain('Aún no hay conversaciones');
    });

    it('no muestra el vacío mientras carga', () => {
      cargando.set(true);
      montar();
      expect(raiz.textContent).not.toContain('Aún no hay conversaciones');
    });
  });

  describe('error de carga', () => {
    it('muestra un role=alert con el texto y «Reintentar» vuelve a cargar', () => {
      error.set('Falta la clave de esta sesión. Recarga la página del chat.');
      montar();
      expect(q('[role="alert"]')?.textContent).toContain('Falta la clave de esta sesión.');
      expect(raiz.textContent).not.toContain('Aún no hay conversaciones');
      const boton = Array.from(raiz.querySelectorAll('button')).find(
        (b) => b.textContent?.trim() === 'Reintentar',
      );
      expect(boton, 'falta el botón Reintentar').toBeDefined();
      boton!.click();
      expect(cargar).toHaveBeenCalledTimes(2);
    });

    it('sin error no hay alerta', () => {
      montar();
      expect(q('[role="alert"]')).toBeNull();
    });
  });
});
