import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AgentDeckService, AvisoAgentDeck } from '../servicios/agent-deck.service';
import { BotonAgentDeckComponent } from './boton-agent-deck.component';

describe('BotonAgentDeckComponent', () => {
  let disponible: ReturnType<typeof signal<boolean>>;
  let url: ReturnType<typeof signal<string>>;
  let abriendo: ReturnType<typeof signal<boolean>>;
  let aviso: ReturnType<typeof signal<AvisoAgentDeck | null>>;
  let cargarEstado: ReturnType<typeof vi.fn>;
  let abrir: ReturnType<typeof vi.fn>;
  let limpiarAviso: ReturnType<typeof vi.fn>;
  let fixture: ComponentFixture<BotonAgentDeckComponent>;

  beforeEach(() => {
    disponible = signal(false);
    url = signal('');
    abriendo = signal(false);
    aviso = signal<AvisoAgentDeck | null>(null);
    cargarEstado = vi.fn().mockResolvedValue(undefined);
    abrir = vi.fn().mockResolvedValue(undefined);
    limpiarAviso = vi.fn(() => aviso.set(null));

    TestBed.configureTestingModule({
      providers: [
        {
          provide: AgentDeckService,
          useValue: { disponible, url, abriendo, aviso, cargarEstado, abrir, limpiarAviso },
        },
      ],
    });
    fixture = TestBed.createComponent(BotonAgentDeckComponent);
    fixture.detectChanges();
  });

  it('consulta el estado al iniciar y oculta el botón cuando no está disponible', () => {
    expect(cargarEstado).toHaveBeenCalledTimes(1);
    expect((fixture.nativeElement as HTMLElement).querySelector('button')).toBeNull();
  });

  it('muestra el botón con su URL en title cuando está disponible y llama a abrir al pulsar', () => {
    disponible.set(true);
    url.set('http://127.0.0.1:8420/');
    fixture.detectChanges();

    const btn = (fixture.nativeElement as HTMLElement).querySelector(
      'button.btn-agent-deck',
    ) as HTMLButtonElement;
    expect(btn).not.toBeNull();
    expect(btn.textContent?.trim()).toBe('Agent Deck');
    expect(btn.title).toBe('Abrir Agent Deck web (http://127.0.0.1:8420/)');

    btn.click();
    expect(abrir).toHaveBeenCalledTimes(1);
  });

  it('desactiva el botón y cambia el texto mientras se está abriendo', () => {
    disponible.set(true);
    abriendo.set(true);
    fixture.detectChanges();

    const btn = (fixture.nativeElement as HTMLElement).querySelector(
      'button.btn-agent-deck',
    ) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    expect(btn.textContent?.trim()).toBe('Abriendo…');
  });

  it('muestra el aviso de error como alert y permite cerrarlo', () => {
    disponible.set(true);
    aviso.set({ tipo: 'error', texto: 'No pude abrir Agent Deck web: fallo' });
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const alerta = el.querySelector('[role="alert"]');
    expect(alerta?.textContent).toContain('No pude abrir Agent Deck web: fallo');

    const cerrar = el.querySelector('button.agent-deck-cerrar') as HTMLButtonElement;
    cerrar.click();
    fixture.detectChanges();
    expect(limpiarAviso).toHaveBeenCalledTimes(1);
    expect(el.querySelector('[role="alert"]')).toBeNull();
  });

  it('muestra un enlace directo cuando el popup fue bloqueado', () => {
    disponible.set(true);
    aviso.set({
      tipo: 'aviso',
      texto: 'Agent Deck web listo en http://127.0.0.1:8420/',
      url: 'http://127.0.0.1:8420/',
    });
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const status = el.querySelector('[role="status"]');
    expect(status?.textContent).toContain('Agent Deck web listo');
    const enlace = status?.querySelector('a') as HTMLAnchorElement;
    expect(enlace?.getAttribute('href')).toBe('http://127.0.0.1:8420/');
    expect(enlace?.getAttribute('target')).toBe('_blank');
  });
});
