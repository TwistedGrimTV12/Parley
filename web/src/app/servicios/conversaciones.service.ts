import { Injectable, computed, inject, signal } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { ApiService } from './api.service';
import { NAVEGADOR } from './navegador';

/** Mismo centinela que `app.js`: «Sin proyecto». La cadena vacía significa «todos». */
export const SIN_PROYECTO = '\u0000sin';

const CLAVE_PROYECTO = 'proyecto';
const CLAVE_CONVERSACION = 'conv';
const CLAVE_FIJADOS = 'parley.proyectos_fijados';
const MAX_FIJADOS_POR_DEFECTO = 5;

export interface Conversacion {
  id: string;
  titulo: string;
  actualizada: number;
  mensajes: number;
  respondiendo: boolean;
  proyecto: string;
}

export interface ProyectoResumen {
  nombre: string;
  fijado: boolean;
  conversaciones: Conversacion[];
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

function borrarSesion(clave: string): void {
  try {
    sessionStorage.removeItem(clave);
  } catch {
    // Almacenamiento restringido.
  }
}

/** Devuelve `null` si el usuario todavía no personalizó sus proyectos fijados. */
function leerFijados(): string[] | null {
  try {
    const crudo = localStorage.getItem(CLAVE_FIJADOS);
    if (crudo === null) return null;
    const datos: unknown = JSON.parse(crudo);
    if (!Array.isArray(datos)) return null;
    return datos.filter((x): x is string => typeof x === 'string' && x !== '');
  } catch {
    return null;
  }
}

function escribirFijados(nombres: string[]): void {
  try {
    localStorage.setItem(CLAVE_FIJADOS, JSON.stringify(nombres));
  } catch {
    // Almacenamiento restringido: los fijados viven solo en memoria.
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
  /** Último resultado de una acción, para anunciarlo a lectores de pantalla (no se pinta). */
  readonly aviso = signal('');
  /** `null` = aún sin preferencia guardada (se fijan automáticamente los primeros proyectos). */
  private readonly fijadosGuardados = signal<string[] | null>(leerFijados());

  readonly proyectos = computed(() =>
    [...new Set(this.lista().map((c) => c.proyecto).filter((p) => p !== ''))].sort((a, b) =>
      a.localeCompare(b, 'es'),
    ),
  );

  /** Proyectos fijados efectivos, filtrados a los que aún existen. */
  readonly proyectosFijados = computed(() => {
    const todos = this.proyectos();
    const guardados = this.fijadosGuardados();
    if (guardados === null) return todos.slice(0, MAX_FIJADOS_POR_DEFECTO);
    const existentes = new Set(todos);
    return guardados.filter((p) => existentes.has(p));
  });

  readonly proyectosResumen = computed<ProyectoResumen[]>(() => {
    const fijadosSet = new Set(this.proyectosFijados());
    const porProyecto = new Map<string, Conversacion[]>();
    for (const c of this.lista()) {
      if (c.proyecto === '') continue;
      const grupo = porProyecto.get(c.proyecto);
      if (grupo) grupo.push(c);
      else porProyecto.set(c.proyecto, [c]);
    }
    return this.proyectos().map((nombre) => ({
      nombre,
      fijado: fijadosSet.has(nombre),
      conversaciones: porProyecto.get(nombre) ?? [],
    }));
  });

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

  alternarFijado(proyecto: string): void {
    if (proyecto === '') return;
    const actuales = this.proyectosFijados();
    const yaFijado = actuales.includes(proyecto);
    const siguientes = yaFijado
      ? actuales.filter((p) => p !== proyecto)
      : [...actuales, proyecto];
    this.fijadosGuardados.set(siguientes);
    escribirFijados(siguientes);
    this.aviso.set(
      yaFijado
        ? TEXTOS_ES.conversaciones.avisoDesfijado(proyecto)
        : TEXTOS_ES.conversaciones.avisoFijado(proyecto),
    );
  }

  async renombrar(id: string, titulo: string): Promise<void> {
    const r = await this.api.post<{ titulo: string }>('/renombrar-conversacion', { id, titulo });
    this.actualizar(id, { titulo: r.titulo });
    this.aviso.set(TEXTOS_ES.conversaciones.avisoRenombrada(r.titulo));
  }

  async mover(id: string, proyecto: string): Promise<void> {
    const r = await this.api.post<{ proyecto: string }>('/mover-conversacion', { id, proyecto });
    const titulo = this.tituloDe(id);
    this.actualizar(id, { proyecto: r.proyecto });
    this.reconciliarFiltro();
    const t = TEXTOS_ES.conversaciones;
    this.aviso.set(t.avisoMovida(titulo, r.proyecto === '' ? t.sinProyecto : r.proyecto));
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
    this.aviso.set(TEXTOS_ES.conversaciones.avisoExportada(r.nombre));
  }

  async borrar(id: string): Promise<void> {
    await this.api.post('/borrar-conversacion', { id });
    const titulo = this.tituloDe(id);
    this.lista.update((l) => l.filter((c) => c.id !== id));
    this.reconciliarFiltro();
    this.aviso.set(TEXTOS_ES.conversaciones.avisoBorrada(titulo));
  }

  abrir(id: string): void {
    escribirSesion(CLAVE_CONVERSACION, id);
    // Con «?chat=1» el chat viejo no redirige al instalador si falta algún CLI.
    this.navegador.ir('/?chat=1');
  }

  nueva(): void {
    borrarSesion(CLAVE_CONVERSACION);
    this.navegador.ir('/?chat=1');
  }

  /** Si el filtro activo ya no tiene opción en el selector (se vació el proyecto), vuelve a «Todos». */
  private reconciliarFiltro(): void {
    const filtro = this.proyectoFiltro();
    if (filtro === '') return;
    const existe = filtro === SIN_PROYECTO ? this.haySueltas() : this.proyectos().includes(filtro);
    if (!existe) this.elegirFiltro('');
  }

  private tituloDe(id: string): string {
    return this.lista().find((c) => c.id === id)?.titulo ?? '';
  }

  private actualizar(id: string, cambios: Partial<Conversacion>): void {
    this.lista.update((l) => l.map((c) => (c.id === id ? { ...c, ...cambios } : c)));
  }
}
