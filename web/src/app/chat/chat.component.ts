import { Component, computed, inject, signal } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { TemaOpcion } from '../instalador/instalador.component';
import { ApiService } from '../servicios/api.service';
import { ConversacionesService } from '../servicios/conversaciones.service';
import { BarraLateralComponent, VistaChat } from './barra-lateral.component';

interface NodoArbol {
  nombre: string;
  ruta: string;
  tipo: 'carpeta' | 'archivo';
  tamano: number | null;
  hijos?: NodoArbol[];
  truncado?: boolean;
}

interface RespuestaArbol {
  raiz: string;
  nodos: NodoArbol[];
  total_nodos: number;
  truncado: boolean;
}

export interface FilaArchivo {
  nombre: string;
  ruta: string;
  tipo: 'carpeta' | 'archivo';
  tamanoTexto: string;
  nivel: number;
  truncado: boolean;
}

const CLAVE_BARRA_PLEGADA = 'parley.barra_plegada';

function leerBarraPlegada(): boolean {
  try {
    return localStorage.getItem(CLAVE_BARRA_PLEGADA) === '1';
  } catch {
    return false;
  }
}

function guardarBarraPlegada(plegada: boolean): void {
  try {
    localStorage.setItem(CLAVE_BARRA_PLEGADA, plegada ? '1' : '0');
  } catch {
    // Almacenamiento restringido.
  }
}

function leerTemaInicial(): TemaOpcion {
  try {
    const guardado = localStorage.getItem('tema');
    if (guardado === 'claro' || guardado === 'oscuro' || guardado === 'auto') return guardado;
  } catch {
    // Almacenamiento restringido.
  }
  return 'auto';
}

function formatearTamano(bytes: number | null): string {
  if (bytes === null || bytes < 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1).replace('.', ',')} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`;
}

function aplanarArbol(nodos: NodoArbol[], nivel = 0, salida: FilaArchivo[] = []): FilaArchivo[] {
  for (const n of nodos) {
    salida.push({
      nombre: n.nombre,
      ruta: n.ruta,
      tipo: n.tipo,
      tamanoTexto: n.tipo === 'archivo' ? formatearTamano(n.tamano) : '',
      nivel,
      truncado: Boolean(n.truncado),
    });
    if (n.hijos && n.hijos.length > 0) {
      aplanarArbol(n.hijos, nivel + 1, salida);
    }
  }
  return salida;
}

@Component({
  selector: 'app-chat',
  imports: [BarraLateralComponent],
  templateUrl: './chat.component.html',
})
export class ChatComponent {
  protected readonly servicio = inject(ConversacionesService);
  private readonly api = inject(ApiService);

  readonly t = TEXTOS_ES;
  readonly vistaActiva = signal<VistaChat>('inicio');
  readonly barraPlegada = signal<boolean>(leerBarraPlegada());
  readonly tema = signal<TemaOpcion>(leerTemaInicial());

  readonly archivosCargando = signal(false);
  readonly archivosError = signal<string | null>(null);
  readonly archivosCargados = signal(false);
  readonly archivosTruncado = signal(false);
  readonly archivos = signal<FilaArchivo[]>([]);

  readonly tienePanel = computed(() => this.vistaActiva() !== 'inicio');

  alternarBarra(): void {
    const siguiente = !this.barraPlegada();
    this.barraPlegada.set(siguiente);
    guardarBarraPlegada(siguiente);
  }

  cambiarVista(vista: VistaChat): void {
    this.vistaActiva.set(vista);
    if (vista === 'archivos' && !this.archivosCargados() && !this.archivosCargando()) {
      void this.cargarArchivos();
    }
  }

  cerrarPanel(): void {
    this.vistaActiva.set('inicio');
  }

  verProyecto(nombre: string): void {
    this.servicio.elegirFiltro(nombre);
    this.vistaActiva.set('inicio');
  }

  alternarFijado(nombre: string): void {
    this.servicio.alternarFijado(nombre);
  }

  cambiarTema(opcion: TemaOpcion): void {
    this.tema.set(opcion);
    try {
      localStorage.setItem('tema', opcion);
    } catch {
      // Almacenamiento restringido.
    }
    document.documentElement.dataset['tema'] = opcion;
  }

  async cargarArchivos(): Promise<void> {
    this.archivosCargando.set(true);
    this.archivosError.set(null);
    try {
      const resp = await this.api.get<RespuestaArbol>('/documentos/arbol');
      this.archivos.set(aplanarArbol(resp.nodos ?? []));
      this.archivosTruncado.set(Boolean(resp.truncado));
      this.archivosCargados.set(true);
    } catch (e) {
      this.archivosError.set(e instanceof Error ? e.message : this.t.conversaciones.errorGenerico);
    } finally {
      this.archivosCargando.set(false);
    }
  }
}
