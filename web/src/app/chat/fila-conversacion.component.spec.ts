import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Conversacion, ConversacionesService } from '../servicios/conversaciones.service';
import { FilaConversacionComponent } from './fila-conversacion.component';

function conv(cambios: Partial<Conversacion> = {}): Conversacion {
  return {
    id: 'a',
    titulo: 'Plan de viaje',
    actualizada: Math.floor(Date.now() / 1000),
    mensajes: 2,
    respondiendo: false,
    proyecto: '',
    ...cambios,
  };
}

describe('FilaConversacionComponent', () => {
  let fixture: ComponentFixture<FilaConversacionComponent>;
  let raiz: HTMLElement;
  let servicio: {
    abrir: ReturnType<typeof vi.fn>;
    renombrar: ReturnType<typeof vi.fn>;
    mover: ReturnType<typeof vi.fn>;
    exportar: ReturnType<typeof vi.fn>;
    borrar: ReturnType<typeof vi.fn>;
  };

  function montar(c: Conversacion = conv(), proyectos: string[] = ['Alfa', 'Beta']): void {
    TestBed.configureTestingModule({
      providers: [{ provide: ConversacionesService, useValue: servicio }],
    });
    fixture = TestBed.createComponent(FilaConversacionComponent);
    fixture.componentRef.setInput('conversacion', c);
    fixture.componentRef.setInput('proyectos', proyectos);
    fixture.detectChanges();
    raiz = fixture.nativeElement as HTMLElement;
  }

  const etiqueta = <T extends HTMLElement>(texto: string): T | null =>
    raiz.querySelector<T>(`[aria-label="${texto}"]`);

  function pulsar(texto: string): void {
    const boton = etiqueta(texto);
    expect(boton, `falta el control «${texto}»`).not.toBeNull();
    boton!.click();
  }

  async function asentar(): Promise<void> {
    await fixture.whenStable();
    fixture.detectChanges();
  }

  function tecla(campo: HTMLElement, key: string): void {
    campo.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
  }

  function elegir(select: HTMLSelectElement, texto: string): void {
    const opcion = Array.from(select.options).find((o) => o.textContent?.trim() === texto);
    expect(opcion, `falta la opción «${texto}»`).toBeDefined();
    select.value = opcion!.value;
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }

  beforeEach(() => {
    servicio = {
      abrir: vi.fn(),
      renombrar: vi.fn().mockResolvedValue(undefined),
      mover: vi.fn().mockResolvedValue(undefined),
      exportar: vi.fn().mockResolvedValue(undefined),
      borrar: vi.fn().mockResolvedValue(undefined),
    };
  });

  it('es un elemento de lista y muestra título y metadatos', () => {
    montar(conv({ proyecto: 'Alfa', mensajes: 1 }));
    expect(raiz.getAttribute('role')).toBe('listitem');
    expect(raiz.textContent).toContain('Plan de viaje');
    expect(raiz.textContent).toContain('Alfa');
    expect(raiz.textContent).toContain('1 mensaje');
    expect(raiz.textContent).not.toContain('1 mensajes');
  });

  it('abrir llama a abrir(id)', () => {
    montar();
    pulsar('Abrir «Plan de viaje»');
    expect(servicio.abrir).toHaveBeenCalledWith('a');
  });

  it('los botones de acción no están dentro del botón de abrir', () => {
    montar();
    const abrir = etiqueta('Abrir «Plan de viaje»')!;
    expect(abrir.querySelector('button')).toBeNull();
    expect(abrir.closest('button')).toBe(abrir);
    for (const t of ['Renombrar', 'Mover', 'Exportar', 'Borrar']) {
      expect(etiqueta(`${t} «Plan de viaje»`)!.closest('button')).not.toBe(abrir);
      expect(abrir.contains(etiqueta(`${t} «Plan de viaje»`))).toBe(false);
    }
  });

  describe('renombrar', () => {
    it('muestra el campo con el título actual y Enter guarda', async () => {
      montar();
      pulsar('Renombrar «Plan de viaje»');
      fixture.detectChanges();
      const campo = etiqueta<HTMLInputElement>('Nuevo nombre de «Plan de viaje»')!;
      expect(campo.value).toBe('Plan de viaje');
      campo.value = 'Nuevo';
      tecla(campo, 'Enter');
      await asentar();
      expect(servicio.renombrar).toHaveBeenCalledWith('a', 'Nuevo');
      expect(etiqueta('Nuevo nombre de «Plan de viaje»')).toBeNull();
      expect(etiqueta('Renombrar «Plan de viaje»')).not.toBeNull();
    });

    it('Esc cancela sin llamar', async () => {
      montar();
      pulsar('Renombrar «Plan de viaje»');
      fixture.detectChanges();
      tecla(etiqueta('Nuevo nombre de «Plan de viaje»')!, 'Escape');
      await asentar();
      expect(servicio.renombrar).not.toHaveBeenCalled();
      expect(etiqueta('Nuevo nombre de «Plan de viaje»')).toBeNull();
    });

    it('Enter con el campo vacío llama a renombrar(id, "")', async () => {
      montar();
      pulsar('Renombrar «Plan de viaje»');
      fixture.detectChanges();
      const campo = etiqueta<HTMLInputElement>('Nuevo nombre de «Plan de viaje»')!;
      campo.value = '';
      tecla(campo, 'Enter');
      await asentar();
      expect(servicio.renombrar).toHaveBeenCalledWith('a', '');
    });
  });

  describe('mover', () => {
    function abrirMover(): HTMLSelectElement {
      pulsar('Mover «Plan de viaje»');
      fixture.detectChanges();
      return etiqueta<HTMLSelectElement>('Mover «Plan de viaje» a un proyecto')!;
    }

    it('ofrece la opción inicial, los proyectos, «Sin proyecto» y «Nuevo proyecto…»', () => {
      montar();
      const textos = Array.from(abrirMover().options).map((o) => o.textContent?.trim());
      expect(textos).toEqual(['Mover a…', 'Alfa', 'Beta', 'Sin proyecto', 'Nuevo proyecto…']);
    });

    it('elegir un proyecto existente llama a mover(id, proyecto)', async () => {
      montar();
      elegir(abrirMover(), 'Beta');
      await asentar();
      expect(servicio.mover).toHaveBeenCalledWith('a', 'Beta');
    });

    it('«Sin proyecto» llama a mover(id, "")', async () => {
      montar(conv({ proyecto: 'Alfa' }));
      elegir(abrirMover(), 'Sin proyecto');
      await asentar();
      expect(servicio.mover).toHaveBeenCalledWith('a', '');
    });

    it('«Nuevo proyecto…» pide un nombre y «Crear proyecto» lo crea', async () => {
      montar();
      elegir(abrirMover(), 'Nuevo proyecto…');
      fixture.detectChanges();
      expect(servicio.mover).not.toHaveBeenCalled();
      const campo = etiqueta<HTMLInputElement>('Nombre del proyecto nuevo')!;
      campo.value = 'Nuevo';
      pulsar('Crear proyecto');
      await asentar();
      expect(servicio.mover).toHaveBeenCalledWith('a', 'Nuevo');
    });

    it('«Crear proyecto» con el campo vacío no llama', async () => {
      montar();
      elegir(abrirMover(), 'Nuevo proyecto…');
      fixture.detectChanges();
      etiqueta<HTMLInputElement>('Nombre del proyecto nuevo')!.value = '   ';
      pulsar('Crear proyecto');
      await asentar();
      expect(servicio.mover).not.toHaveBeenCalled();
    });

    it('Esc vuelve a la fila normal sin cambios', async () => {
      montar();
      tecla(abrirMover(), 'Escape');
      await asentar();
      expect(servicio.mover).not.toHaveBeenCalled();
      expect(etiqueta('Mover «Plan de viaje» a un proyecto')).toBeNull();
    });
  });

  describe('exportar', () => {
    it('ofrece «Elige formato…» y al elegir JSON llama a exportar(id, "json")', async () => {
      montar();
      pulsar('Exportar «Plan de viaje»');
      fixture.detectChanges();
      const select = etiqueta<HTMLSelectElement>('Formato de exportación de «Plan de viaje»')!;
      expect(Array.from(select.options).map((o) => o.textContent?.trim())).toEqual([
        'Elige formato…',
        'Markdown (.md)',
        'JSON (.json)',
      ]);
      elegir(select, 'JSON (.json)');
      await asentar();
      expect(servicio.exportar).toHaveBeenCalledWith('a', 'json');
      expect(etiqueta('Formato de exportación de «Plan de viaje»')).toBeNull();
    });
  });

  describe('borrar', () => {
    it('pide confirmación y no borra hasta confirmar', () => {
      montar();
      pulsar('Borrar «Plan de viaje»');
      fixture.detectChanges();
      expect(raiz.textContent).toContain('¿Borrar?');
      expect(servicio.borrar).not.toHaveBeenCalled();
    });

    it('da el foco a «No, conservar»', () => {
      montar();
      pulsar('Borrar «Plan de viaje»');
      fixture.detectChanges();
      expect(document.activeElement).toBe(etiqueta('No, conservar «Plan de viaje»'));
    });

    it('«No, conservar» vuelve sin llamar', async () => {
      montar();
      pulsar('Borrar «Plan de viaje»');
      fixture.detectChanges();
      pulsar('No, conservar «Plan de viaje»');
      await asentar();
      expect(servicio.borrar).not.toHaveBeenCalled();
      expect(raiz.textContent).not.toContain('¿Borrar?');
    });

    it('«Sí, borrar» llama a borrar(id)', async () => {
      montar();
      pulsar('Borrar «Plan de viaje»');
      fixture.detectChanges();
      pulsar('Sí, borrar «Plan de viaje»');
      await asentar();
      expect(servicio.borrar).toHaveBeenCalledWith('a');
    });

    it('un doble clic rápido en «Sí, borrar» envía una sola petición', async () => {
      let resolver!: () => void;
      servicio.borrar.mockReturnValue(new Promise<void>((r) => (resolver = r)));
      montar();
      pulsar('Borrar «Plan de viaje»');
      fixture.detectChanges();
      const si = etiqueta<HTMLButtonElement>('Sí, borrar «Plan de viaje»')!;
      si.click();
      si.click();
      fixture.detectChanges();
      expect(servicio.borrar).toHaveBeenCalledTimes(1);
      expect(si.disabled).toBe(true);
      expect(etiqueta<HTMLButtonElement>('No, conservar «Plan de viaje»')!.disabled).toBe(true);
      resolver();
      await asentar();
    });
  });

  describe('errores del servidor', () => {
    const mensaje = 'Hay una IA respondiendo en esa conversación…';

    it('borrar rechazado muestra un role=alert en la fila y deja la fila usable', async () => {
      servicio.borrar.mockRejectedValue(new Error(mensaje));
      montar();
      pulsar('Borrar «Plan de viaje»');
      fixture.detectChanges();
      pulsar('Sí, borrar «Plan de viaje»');
      await asentar();
      const alerta = raiz.querySelector('[role="alert"]');
      expect(alerta?.textContent).toContain(mensaje);
      expect(raiz.textContent).toContain('Plan de viaje');
      expect(etiqueta('Borrar «Plan de viaje»')).not.toBeNull();
      expect((etiqueta('Borrar «Plan de viaje»') as HTMLButtonElement).disabled).toBe(false);
    });

    it('el error desaparece al volver a intentar', async () => {
      servicio.borrar.mockRejectedValueOnce(new Error(mensaje));
      montar();
      pulsar('Borrar «Plan de viaje»');
      fixture.detectChanges();
      pulsar('Sí, borrar «Plan de viaje»');
      await asentar();
      expect(raiz.querySelector('[role="alert"]')).not.toBeNull();
      pulsar('Borrar «Plan de viaje»');
      fixture.detectChanges();
      expect(raiz.querySelector('[role="alert"]')).toBeNull();
    });

    it.each([
      ['renombrar', 'Renombrar «Plan de viaje»'],
      ['mover', 'Mover «Plan de viaje»'],
      ['exportar', 'Exportar «Plan de viaje»'],
    ] as const)('un fallo de %s también se ve en la fila', async (metodo, boton) => {
      servicio[metodo].mockRejectedValue(new Error(mensaje));
      montar();
      pulsar(boton);
      fixture.detectChanges();
      if (metodo === 'renombrar') {
        tecla(etiqueta('Nuevo nombre de «Plan de viaje»')!, 'Enter');
      } else if (metodo === 'mover') {
        elegir(etiqueta<HTMLSelectElement>('Mover «Plan de viaje» a un proyecto')!, 'Alfa');
      } else {
        elegir(
          etiqueta<HTMLSelectElement>('Formato de exportación de «Plan de viaje»')!,
          'Markdown (.md)',
        );
      }
      await asentar();
      expect(raiz.querySelector('[role="alert"]')?.textContent).toContain(mensaje);
    });
  });

  it('muestra «Respondiendo…» cuando la conversación está respondiendo', () => {
    montar(conv({ respondiendo: true }));
    expect(raiz.textContent).toContain('Respondiendo…');
  });

  it('no muestra «Respondiendo…» en reposo', () => {
    montar();
    expect(raiz.textContent).not.toContain('Respondiendo…');
  });

  it('pinta un título con HTML como texto literal', () => {
    const titulo = '<img src=x onerror=alert(1)>';
    montar(conv({ titulo }));
    expect(raiz.textContent).toContain(titulo);
    expect(raiz.querySelector('img')).toBeNull();
  });
});
