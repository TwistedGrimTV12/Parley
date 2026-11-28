import { Injectable, computed, inject, signal } from '@angular/core';
import { ApiService } from './api.service';
import { NAVEGADOR } from './navegador';

/** Mismo centinela que `app.js`: «Sin proyecto». La cadena vacía significa «todos». */
export const SIN_PROYECTO = '\u0000sin';

const CLAVE_PROYECTO = 'proyecto';
const CLAVE_CONVERSACION = 'conv';

export interface Conversacion {
  id: string;
  titulo: string;
  actualizada: number;
  mensajes: number;
  respondiendo: boolean;
  proyecto: string;
}

export type FormatoExport = 'md' | 'json';

function leerSesion(clave: string): string {
  try {
    return sessionStorage.getItem(clave) ?? '';
  } catch {
    return '';
  }
}

function escribirSesion(clave: string, valor: string): void {
  try {
    sessionStorage.setItem(clave, valor);
  } catch {
    // Almacenamiento restringido: el filtro solo vive en memoria.
  }
}

@Injectable({ providedIn: 'root' })
export class ConversacionesService {
  private readonly api = inject(ApiService);
  private readonly navegador = inject(NAVEGADOR);

  readonly lista = signal<Conversacion[]>([]);
  readonly busqueda = signal('');
  readonly proyectoFiltro = signal(leerSesion(CLAVE_PROYECTO));
  readonly cargando = signal(false);
  readonly error = signal<string | null>(null);

  readonly proyectos = computed(() =>
    [...new Set(this.lista().map((c) => c.proyecto).filter((p) => p !== ''))].sort((a, b) =>
      a.localeCompare(b, 'es'),
    ),
  );

  /** «Sin proyecto» solo tiene sentido si hay proyectos y alguna conversación suelta (como en el chat viejo). */
  readonly haySueltas = computed(
    () => this.proyectos().length > 0 && this.lista().some((c) => c.proyecto === ''),
  );

  readonly visibles = computed(() => {
    const texto = this.busqueda().toLowerCase();
    const filtro = this.proyectoFiltro();
    return this.lista().filter((c) => {
      if (filtro === SIN_PROYECTO && c.proyecto !== '') return false;
      if (filtro !== '' && filtro !== SIN_PROYECTO && c.proyecto !== filtro) return false;
      return c.titulo.toLowerCase().includes(texto);
    });
  });

  async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      const datos = await this.api.get<{ conversaciones?: Conversacion[] }>('/conversaciones');
      this.lista.set(datos.conversaciones ?? []);
      this.reconciliarFiltro();
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : String(e));
    } finally {
      this.cargando.set(false);
    }
  }

  elegirFiltro(valor: string): void {
    this.proyectoFiltro.set(valor);
    escribirSesion(CLAVE_PROYECTO, valor);
  }

  async renombrar(id: string, titulo: string): Promise<void> {
    const r = await this.api.post<{ titulo: string }>('/renombrar-conversacion', { id, titulo });
    this.actualizar(id, { titulo: r.titulo });
  }

  async mover(id: string, proyecto: string): Promise<void> {
    const r = await this.api.post<{ proyecto: string }>('/mover-conversacion', { id, proyecto });
    this.actualizar(id, { proyecto: r.proyecto });
    this.reconciliarFiltro();
  }

  async exportar(id: string, formato: FormatoExport): Promise<void> {
    const r = await this.api.post<{ nombre: string; contenido: string }>(
      '/exportar-conversacion',
      { id, formato },
    );
    this.navegador.descargar(
      r.nombre,
      r.contenido,
      formato === 'json' ? 'application/json' : 'text/markdown',
    );
  }

  async borrar(id: string): Promise<void> {
    await this.api.post('/borrar-conversacion', { id });
    this.lista.update((l) => l.filter((c) => c.id !== id));
    this.reconciliarFiltro();
  }

  abrir(id: string): void {
    escribirSesion(CLAVE_CONVERSACION, id);
    // Con «?chat=1» el chat viejo no redirige al instalador si falta algún CLI.
    this.navegador.ir('/?chat=1');
  }

  /** Si el filtro activo ya no tiene opción en el selector (se vació el proyecto), vuelve a «Todos». */
  private reconciliarFiltro(): void {
    const filtro = this.proyectoFiltro();
    if (filtro === '') return;
    const existe = filtro === SIN_PROYECTO ? this.haySueltas() : this.proyectos().includes(filtro);
    if (!existe) this.elegirFiltro('');
  }

  private actualizar(id: string, cambios: Partial<Conversacion>): void {
    this.lista.update((l) => l.map((c) => (c.id === id ? { ...c, ...cambios } : c)));
  }
}
