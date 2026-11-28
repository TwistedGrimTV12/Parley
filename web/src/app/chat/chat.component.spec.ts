import { computed, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AgentDeckService } from '../servicios/agent-deck.service';
import { ConversacionesService } from '../servicios/conversaciones.service';
import { ChatComponent } from './chat.component';

describe('ChatComponent', () => {
  let fixture: ComponentFixture<ChatComponent>;
  let cargar: ReturnType<typeof vi.fn>;
  let agentDeckDisponible: ReturnType<typeof signal<boolean>>;

  beforeEach(() => {
    cargar = vi.fn().mockResolvedValue(undefined);
    agentDeckDisponible = signal(false);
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
            proyectos: computed(() => []),
            haySueltas: computed(() => false),
            cargar,
            elegirFiltro: vi.fn(),
          },
        },
        {
          provide: AgentDeckService,
          useValue: {
            disponible: agentDeckDisponible,
            url: signal(''),
            abriendo: signal(false),
            aviso: signal(null),
            cargarEstado: vi.fn().mockResolvedValue(undefined),
            abrir: vi.fn().mockResolvedValue(undefined),
            limpiarAviso: vi.fn(),
          },
        },
      ],
    });
    fixture = TestBed.createComponent(ChatComponent);
    fixture.detectChanges();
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

  it('muestra el botón Agent Deck en la cabecera cuando está disponible', () => {
    const raiz = fixture.nativeElement as HTMLElement;
    expect(raiz.querySelector('button.btn-agent-deck')).toBeNull();

    agentDeckDisponible.set(true);
    fixture.detectChanges();
    expect(raiz.querySelector('button.btn-agent-deck')?.textContent?.trim()).toBe('Agent Deck');
  });
});
