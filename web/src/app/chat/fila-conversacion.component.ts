import {
  Component,
  ElementRef,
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

  readonly conversacion = input.required<Conversacion>();
  readonly proyectos = input.required<string[]>();

  readonly t = TEXTOS_ES.conversaciones;
  readonly SIN_PROYECTO = SIN_PROYECTO;
  readonly NUEVO_PROYECTO = NUEVO_PROYECTO;

  readonly modo = signal<Modo>('normal');
  readonly error = signal<string | null>(null);
  readonly ocupado = signal(false);
  readonly pidiendoNombreProyecto = signal(false);

  readonly meta = computed(() => {
    const c = this.conversacion();
    const partes = [c.proyecto, this.t.mensajes(c.mensajes), cuando(c.actualizada)];
    return partes.filter((p) => p !== '').join(' · ');
  });

  renombrar(): void {
    this.entrar('renombrando', '[data-foco="nombre"]', true);
  }

  mover(): void {
    this.pidiendoNombreProyecto.set(false);
    this.entrar('moviendo', '[data-foco="mover"]');
  }

  exportar(): void {
    this.entrar('exportando', '[data-foco="exportar"]');
  }

  borrar(): void {
    this.entrar('confirmando', '[data-foco="conservar"]');
  }

  cancelar(): void {
    const anterior = this.modo();
    this.modo.set('normal');
    this.pidiendoNombreProyecto.set(false);
    this.enfocar(`[data-accion="${anterior}"]`);
  }

  async guardarNombre(titulo: string): Promise<void> {
    const id = this.conversacion().id;
    await this.ejecutar(() => this.servicio.renombrar(id, titulo));
  }

  async elegirProyecto(valor: string): Promise<void> {
    if (valor === '') return;
    if (valor === NUEVO_PROYECTO) {
      this.pidiendoNombreProyecto.set(true);
      this.enfocar('[data-foco="proyecto-nuevo"]');
      return;
    }
    const id = this.conversacion().id;
    const proyecto = valor === SIN_PROYECTO ? '' : valor;
    await this.ejecutar(() => this.servicio.mover(id, proyecto));
  }

  async crearProyecto(nombre: string): Promise<void> {
    const limpio = nombre.trim();
    if (limpio === '') return;
    const id = this.conversacion().id;
    await this.ejecutar(() => this.servicio.mover(id, limpio));
  }

  async elegirFormato(valor: string): Promise<void> {
    if (valor !== 'md' && valor !== 'json') return;
    const id = this.conversacion().id;
    await this.ejecutar(() => this.servicio.exportar(id, valor as FormatoExport));
  }

  async confirmarBorrado(): Promise<void> {
    const id = this.conversacion().id;
    await this.ejecutar(() => this.servicio.borrar(id));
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
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await accion();
      this.modo.set('normal');
      this.pidiendoNombreProyecto.set(false);
    } catch (e) {
      this.error.set(e instanceof Error && e.message ? e.message : this.t.errorGenerico);
      this.modo.set('normal');
      this.pidiendoNombreProyecto.set(false);
    } finally {
      this.ocupado.set(false);
    }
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
