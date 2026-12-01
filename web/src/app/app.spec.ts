import { TestBed } from '@angular/core/testing';
import { InstaladorComponent } from './instalador/instalador.component';
import { DiagnosticoRespuesta, DiagnosticoService } from './servicios/diagnostico.service';

const RESPUESTA_LISTA: DiagnosticoRespuesta = {
  version_parley: '0.1.0',
  todo_esencial_ok: true,
  listo_para_chatear: true,
  resumen: { ok: 5, aviso: 0, error: 0, opcional: 1 },
  comprobado_en: 1795821629,
  comprobaciones: [
    {
      id: 'python',
      titulo: 'Python 3',
      categoria: 'esencial',
      esencial: true,
      estado: 'ok',
      version: '3.14.10',
      ruta: '/usr/bin/python3',
      autenticado: null,
      resumen: 'Listo · Python 3.14.10',
      detalle: 'Python estándar listo.',
      pasos_guia: [],
    },
    {
      id: 'claude',
      titulo: 'Claude Code',
      categoria: 'esencial',
      esencial: true,
      estado: 'ok',
      version: '2.1.332',
      ruta: '/home/u/.local/bin/claude',
      autenticado: true,
      resumen: 'v2.1.332 · sesión iniciada',
      detalle: 'Claude listo.',
      pasos_guia: [],
    },
    {
      id: 'gemini',
      titulo: 'Gemini (Antigravity)',
      categoria: 'esencial',
      esencial: true,
      estado: 'ok',
      version: '1.5.18',
      ruta: '/home/u/.local/bin/agy',
      autenticado: true,
      resumen: 'v1.5.18 · sesión activa',
      detalle: 'Gemini listo.',
      pasos_guia: [],
    },
    {
      id: 'omniroute',
      titulo: 'OpenRouter free (OmniRoute)',
      categoria: 'opcional',
      esencial: false,
      estado: 'opcional',
      version: '',
      ruta: '',
      autenticado: null,
      resumen: 'No activo (opcional)',
      detalle: 'Opcional.',
      pasos_guia: [
        {
          titulo: 'Arranca OmniRoute',
          descripcion: 'Proxy local.',
          comando: 'omniroute serve --daemon --no-open',
        },
      ],
    },
  ],
};

const RESPUESTA_PENDIENTE: DiagnosticoRespuesta = {
  version_parley: '0.1.0',
  todo_esencial_ok: false,
  listo_para_chatear: true,
  resumen: { ok: 3, aviso: 1, error: 0, opcional: 1 },
  comprobado_en: 1795821629,
  comprobaciones: [
    RESPUESTA_LISTA.comprobaciones[0],
    {
      id: 'claude',
      titulo: 'Claude Code',
      categoria: 'esencial',
      esencial: true,
      estado: 'aviso',
      version: '2.1.332',
      ruta: '/home/u/.local/bin/claude',
      autenticado: false,
      resumen: 'Instalado · falta iniciar sesión',
      detalle: 'Inicia sesión.',
      pasos_guia: [
        {
          titulo: 'Inicia sesión con tu cuenta de Claude',
          descripcion: 'Abre el acceso web.',
          comando: 'claude auth login',
        },
      ],
    },
    RESPUESTA_LISTA.comprobaciones[2],
    RESPUESTA_LISTA.comprobaciones[3],
  ],
};

describe('InstaladorComponent', () => {
  it('muestra estado listo y botón Ir al chat cuando todo esencial pasa', async () => {
    await TestBed.configureTestingModule({
      imports: [InstaladorComponent],
      providers: [
        {
          provide: DiagnosticoService,
          useValue: { obtener: async () => RESPUESTA_LISTA },
        },
      ],
    }).compileComponents();

    const fixture = TestBed.createComponent(InstaladorComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('h2')?.textContent).toContain('Todo está listo para empezar');
    expect(el.querySelector('.btn-primario')?.textContent).toContain('Ir al chat');
  });

  it('expande guía con comando copiable y refresca al pulsar Volver a comprobar', async () => {
    const llamadas: boolean[] = [];
    await TestBed.configureTestingModule({
      imports: [InstaladorComponent],
      providers: [
        {
          provide: DiagnosticoService,
          useValue: {
            obtener: async (refrescar: boolean) => {
              llamadas.push(refrescar);
              return llamadas.length === 1 ? RESPUESTA_PENDIENTE : RESPUESTA_LISTA;
            },
          },
        },
      ],
    }).compileComponents();

    const fixture = TestBed.createComponent(InstaladorComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('h2')?.textContent).toContain('Ya puedes chatear');
    expect(el.textContent).toContain('claude auth login');
    expect(el.querySelector('.btn-primario')?.textContent).toContain('Ir al chat');

    const btn = Array.from(el.querySelectorAll('.inst-hero-acciones button')).find((b) =>
      b.textContent?.includes('Volver a comprobar'),
    ) as HTMLButtonElement | undefined;
    expect(btn).toBeTruthy();
    btn!.click();
    await fixture.whenStable();
    fixture.detectChanges();

    expect(llamadas).toEqual([true, true]);
    expect(el.querySelector('h2')?.textContent).toContain('Todo está listo para empezar');
  });

  it('muestra Volver a comprobar como acción principal cuando no hay ninguna IA lista', async () => {
    const sinIAs: DiagnosticoRespuesta = {
      ...RESPUESTA_PENDIENTE,
      todo_esencial_ok: false,
      listo_para_chatear: false,
    };
    await TestBed.configureTestingModule({
      imports: [InstaladorComponent],
      providers: [
        {
          provide: DiagnosticoService,
          useValue: { obtener: async () => sinIAs },
        },
      ],
    }).compileComponents();

    const fixture = TestBed.createComponent(InstaladorComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('h2')?.textContent).toContain('Conecta al menos una IA para empezar');
    expect(el.querySelector('.btn-primario')?.textContent).toContain('Volver a comprobar');
    expect(el.querySelector('.inst-hero-acciones')?.textContent).toContain('Entrar al chat de todas formas');
  });
});
