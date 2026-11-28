import {
  Component,
  ElementRef,
  Injector,
  OnInit,
  afterNextRender,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import {
  Conversacion,
  ConversacionesService,
  SIN_PROYECTO,
} from '../servicios/conversaciones.service';
import { FilaConversacionComponent } from './fila-conversacion.component';

export type VistaChat = 'inicio' | 'proyectos' | 'archivos' | 'ajustes';

export interface ProyectoFijadoVista {
  nombre: string;
  ultimas: Conversacion[];
  total: number;
}

const MAX_CHATS_EN_FIJADO = 3;

@Component({
  selector: 'app-barra-lateral',
  imports: [FilaConversacionComponent],
  templateUrl: './barra-lateral.component.html',
  host: {
    class: 'barra-host',
    '[class.barra-host--plegada]': 'plegada()',
  },
})
export class BarraLateralComponent implements OnInit {
  protected readonly servicio = inject(ConversacionesService);
  private readonly anfitrion = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);

  readonly vistaActiva = input<VistaChat>('inicio');
  readonly plegada = input<boolean>(false);

  readonly elegirVista = output<VistaChat>();
  readonly alternarPlegada = output<void>();

  readonly t = TEXTOS_ES.conversaciones;
  readonly SIN_PROYECTO = SIN_PROYECTO;

  readonly haySueltas = this.servicio.haySueltas;
  readonly fijadosAbiertos = signal(true);
  readonly recientesAbiertos = signal(true);
  readonly proyectosDesplegados = signal<ReadonlySet<string>>(new Set());

  readonly fijadosDetalle = computed<ProyectoFijadoVista[]>(() => {
    const porNombre = new Map(
      this.servicio.proyectosResumen().map((p) => [p.nombre, p.conversaciones]),
    );
    return this.servicio.proyectosFijados().map((nombre) => {
      const convs = porNombre.get(nombre) ?? [];
      return {
        nombre,
        ultimas: convs.slice(0, MAX_CHATS_EN_FIJADO),
        total: convs.length,
      };
    });
  });

  ngOnInit(): void {
    void this.servicio.cargar();
  }

  reintentar(): void {
    void this.servicio.cargar();
  }

  nueva(): void {
    this.servicio.nueva();
  }

  buscar(texto: string): void {
    this.servicio.busqueda.set(texto);
  }

  limpiarBusqueda(): void {
    this.servicio.busqueda.set('');
    this.enfocarBuscador();
  }

  limpiarConEscape(ev: Event): void {
    if (this.servicio.busqueda() === '') return;
    ev.preventDefault();
    this.servicio.busqueda.set('');
  }

  abrirBusqueda(): void {
    if (this.plegada()) {
      this.alternarPlegada.emit();
    }
    this.enfocarBuscador();
  }

  filtrar(valor: string): void {
    this.servicio.elegirFiltro(valor);
  }

  pulsarVista(vista: Exclude<VistaChat, 'inicio'>): void {
    this.elegirVista.emit(this.vistaActiva() === vista ? 'inicio' : vista);
  }

  alternarFijados(): void {
    this.fijadosAbiertos.update((v) => !v);
  }

  alternarRecientes(): void {
    this.recientesAbiertos.update((v) => !v);
  }

  estaDesplegado(proyecto: string): boolean {
    return this.proyectosDesplegados().has(proyecto);
  }

  alternarProyecto(proyecto: string): void {
    this.proyectosDesplegados.update((actual) => {
      const siguiente = new Set(actual);
      if (siguiente.has(proyecto)) siguiente.delete(proyecto);
      else siguiente.add(proyecto);
      return siguiente;
    });
  }

  verTodoProyecto(proyecto: string): void {
    this.servicio.elegirFiltro(proyecto);
    this.recientesAbiertos.set(true);
    if (this.vistaActiva() !== 'inicio') {
      this.elegirVista.emit('inicio');
    }
  }

  desfijarProyecto(proyecto: string): void {
    this.servicio.alternarFijado(proyecto);
  }

  abrirDesdeProyecto(id: string): void {
    this.servicio.abrir(id);
  }

  private enfocarBuscador(): void {
    afterNextRender(
      () => {
        this.anfitrion.nativeElement
          .querySelector<HTMLInputElement>('input[type="search"]')
          ?.focus();
      },
      { injector: this.injector },
    );
  }
}
