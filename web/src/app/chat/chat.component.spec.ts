import { computed, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ApiService } from '../servicios/api.service';
import { ConversacionesService, ProyectoResumen } from '../servicios/conversaciones.service';
import { ChatComponent } from './chat.component';

describe('ChatComponent', () => {
  let fixture: ComponentFixture<ChatComponent>;
  let cargar: ReturnType<typeof vi.fn>;
  let apiGet: ReturnType<typeof vi.fn>;
  let elegirFiltro: ReturnType<typeof vi.fn>;
  let alternarFijado: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    localStorage.clear();
    cargar = vi.fn().mockResolvedValue(undefined);
    apiGet = vi.fn().mockResolvedValue({
      raiz: '',
      nodos: [{ nombre: 'README.md', ruta: 'README.md', tipo: 'archivo', tamano: 512 }],
      total_nodos: 1,
      truncado: false,
    });
    elegirFiltro = vi.fn();
    alternarFijado = vi.fn();
    const resumen: ProyectoResumen[] = [
      {
        nombre: 'Parley',
        fijado: true,
        conversaciones: [
          {
            id: '1',
            titulo: 'Inicio',
            actualizada: 1000,
            mensajes: 2,
            respondiendo: false,
            proyecto: 'Parley',
          },
        ],
      },
    ];
    TestBed.configureTestingModule({
      providers: [
        {
          provide: ConversacionesService,
          useValue: {
            lista: signal([]),
            busqueda: signal(''),
            proyectoFiltro: signal(''),
            cargando: signal(false),
            error: signal(null),
            aviso: signal(''),
            visibles: computed(() => []),
            proyectos: computed(() => ['Parley']),
            proyectosFijados: computed(() => ['Parley']),
            proyectosResumen: computed(() => resumen),
            haySueltas: computed(() => false),
            cargar,
            elegirFiltro,
            alternarFijado,
            nueva: vi.fn(),
            abrir: vi.fn(),
          },
        },
        { provide: ApiService, useValue: { get: apiGet, post: vi.fn() } },
      ],
    });
    fixture = TestBed.createComponent(ChatComponent);
    fixture.detectChanges();
  });

  afterEach(() => {
    localStorage.clear();
  });

  it('muestra la barra de conversaciones a la izquierda', () => {
    const raiz = fixture.nativeElement as HTMLElement;
    expect(raiz.querySelector('aside[aria-label="Conversaciones"]')).not.toBeNull();
    expect(cargar).toHaveBeenCalledTimes(1);
  });

  it('muestra «Elige una conversación» en el área principal', () => {
    const main = (fixture.nativeElement as HTMLElement).querySelector('main');
    expect(main?.textContent).toContain('Elige una conversación');
  });

  it('tiene la marca y un enlace «Volver al chat» que salta el instalador', () => {
    const raiz = fixture.nativeElement as HTMLElement;
    expect(raiz.querySelector('header')?.textContent).toContain('Parley');
    const enlace = Array.from(raiz.querySelectorAll('a')).find(
      (a) => a.textContent?.trim() === 'Volver al chat',
    );
    expect(enlace?.getAttribute('href')).toBe('/?chat=1');
  });

  it('abre los paneles de Proyectos, Archivos y Ajustes desde los accesos de la barra', async () => {
    const raiz = fixture.nativeElement as HTMLElement;
    const navBotones = Array.from(raiz.querySelectorAll<HTMLButtonElement>('.barra-nav button'));

    navBotones[0].click();
    fixture.detectChanges();
    expect(raiz.querySelector('main')?.textContent).toContain('Proyectos');
    expect(raiz.querySelector('main')?.textContent).toContain('Parley');

    navBotones[1].click();
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(apiGet).toHaveBeenCalledWith('/documentos/arbol');
    expect(raiz.querySelector('main')?.textContent).toContain('README.md');

    navBotones[2].click();
    fixture.detectChanges();
    expect(raiz.querySelector('main')?.textContent).toContain('Ajustes rápidos');
  });
});
