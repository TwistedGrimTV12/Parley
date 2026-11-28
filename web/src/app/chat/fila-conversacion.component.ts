import {
  Component,
  ElementRef,
  EnvironmentInjector,
  Injector,
  afterNextRender,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import {
  Conversacion,
  ConversacionesService,
  FormatoExport,
  SIN_PROYECTO,
} from '../servicios/conversaciones.service';
import { cuando } from './fecha';

type Modo = 'normal' | 'renombrando' | 'moviendo' | 'exportando' | 'confirmando';

/** Valor interno de la opción «Nuevo proyecto…»; no puede coincidir con un nombre real. */
const NUEVO_PROYECTO = '\u0000nuevo';

@Component({
  selector: 'app-fila-conversacion',
  templateUrl: './fila-conversacion.component.html',
  host: { role: 'listitem', class: 'conv-fila' },
})
export class FilaConversacionComponent {
  private readonly servicio = inject(ConversacionesService);
  private readonly anfitrion = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);
  /** Del módulo, no de la fila: el foco hay que devolverlo aunque la fila se destruya. */
  private readonly injectorApp = inject(EnvironmentInjector);

  readonly conversacion = input.required<Conversacion>();
  readonly proyectos = input.required<string[]>();

  readonly t = TEXTOS_ES.conversaciones;
  readonly SIN_PROYECTO = SIN_PROYECTO;
  readonly NUEVO_PROYECTO = NUEVO_PROYECTO;

  readonly modo = signal<Modo>('normal');
  readonly error = signal<string | null>(null);
  readonly ocupado = signal(false);
  /** Lo elegido en el select de «Mover» y de «Exportar»; solo se ejecuta al pulsar el botón. */
  readonly destino = signal('');
  readonly formato = signal('');
  readonly nombreNuevo = signal('');
  readonly pidiendoNombreProyecto = computed(() => this.destino() === NUEVO_PROYECTO);

  readonly meta = computed(() => {
    const c = this.conversacion();
    const partes = [c.proyecto, this.t.mensajes(c.mensajes), cuando(c.actualizada)];
    return partes.filter((p) => p !== '').join(' · ');
  });

  renombrar(): void {
    this.entrar('renombrando', '[data-foco="nombre"]', true);
  }

  mover(): void {
    this.destino.set('');
    this.nombreNuevo.set('');
    this.entrar('moviendo', '[data-foco="mover"]');
  }

  exportar(): void {
    this.formato.set('');
    this.entrar('exportando', '[data-foco="exportar"]');
  }

  borrar(): void {
    this.entrar('confirmando', '[data-foco="conservar"]');
  }

  cancelar(): void {
    const anterior = this.modo();
    this.modo.set('normal');
    this.enfocar(`[data-accion="${anterior}"]`);
  }

  async guardarNombre(titulo: string): Promise<void> {
    const id = this.conversacion().id;
    await this.ejecutar(() => this.servicio.renombrar(id, titulo));
  }

  /** Ejecuta «Mover» con lo que haya elegido el select (y el nombre, si es un proyecto nuevo). */
  async confirmarMover(): Promise<void> {
    const valor = this.destino();
    if (valor === '') return;
    let proyecto = valor === SIN_PROYECTO ? '' : valor;
    if (valor === NUEVO_PROYECTO) {
      proyecto = this.nombreNuevo().trim();
      if (proyecto === '') {
        this.enfocar('[data-foco="proyecto-nuevo"]');
        return;
      }
    }
    const id = this.conversacion().id;
    await this.ejecutar(() => this.servicio.mover(id, proyecto));
  }

  async confirmarExportar(): Promise<void> {
    const valor = this.formato();
    if (valor !== 'md' && valor !== 'json') return;
    const id = this.conversacion().id;
    await this.ejecutar(() => this.servicio.exportar(id, valor as FormatoExport));
  }

  async confirmarBorrado(): Promise<void> {
    const id = this.conversacion().id;
    await this.ejecutar(() => this.servicio.borrar(id));
  }

  /**
   * Con un IME (japonés, chino, coreano…) el Enter y el Esc que confirman o cancelan la
   * composición también llegan como `keydown`; no deben guardar ni cerrar la edición.
   * Safari manda el Enter final con `isComposing` ya a false pero `keyCode` 229.
   */
  componiendo(ev: Event): boolean {
    const tecla = ev as KeyboardEvent;
    return tecla.isComposing || tecla.keyCode === 229;
  }

  abrir(): void {
    this.servicio.abrir(this.conversacion().id);
  }

  private entrar(modo: Modo, selectorFoco: string, seleccionar = false): void {
    this.error.set(null);
    this.modo.set(modo);
    this.enfocar(selectorFoco, seleccionar);
  }

  /** Una sola petición a la vez: un segundo clic mientras se envía no hace nada. */
  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    if (this.ocupado()) return;
    const origen = this.modo();
    const respaldo = this.respaldoDeFoco();
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await accion();
    } catch (e) {
      this.error.set(e instanceof Error && e.message ? e.message : this.t.errorGenerico);
    } finally {
      this.modo.set('normal');
      this.ocupado.set(false);
    }
    this.devolverFoco(origen, respaldo);
  }

  /** Dónde mandar el foco si esta fila desaparece (borrada o filtrada): la vecina o el buscador. */
  private respaldoDeFoco(): () => HTMLElement | null {
    const fila = this.anfitrion.nativeElement;
    const vecina = fila.nextElementSibling ?? fila.previousElementSibling;
    const barra = fila.closest('aside');
    return () =>
      (vecina?.isConnected ? vecina.querySelector<HTMLElement>('.conv-abrir') : null) ??
      barra?.querySelector<HTMLElement>('input[type="search"]') ??
      null;
  }

  /** Tras la acción el foco no puede quedarse en <body>: vuelve al botón que la abrió o, si la fila ya no está, a su vecina. */
  private devolverFoco(origen: Modo, respaldo: () => HTMLElement | null): void {
    afterNextRender(
      () => {
        const fila = this.anfitrion.nativeElement;
        const destino = fila.isConnected
          ? fila.querySelector<HTMLElement>(`[data-accion="${origen}"]`)
          : respaldo();
        destino?.focus();
      },
      { injector: this.injectorApp },
    );
  }

  private enfocar(selector: string, seleccionar = false): void {
    afterNextRender(
      () => {
        const el = this.anfitrion.nativeElement.querySelector<HTMLElement>(selector);
        el?.focus();
        if (seleccionar && el instanceof HTMLInputElement) el.select();
      },
      { injector: this.injector },
    );
  }
}
