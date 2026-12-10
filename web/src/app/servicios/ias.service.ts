import { Injectable, inject } from '@angular/core';
import { ApiService } from './api.service';

export type PlanIa = 'pago' | 'gratuita';
export type MetricaIa = 'cuota' | 'tokens' | 'sin_datos';
export type TipoIa = 'cli' | 'omniroute' | 'personalizada';
export type EntradaIa = 'argumento' | 'stdin';
export type ColorIa = 'c1' | 'c2' | 'c3' | 'c4' | 'c5' | 'c6' | 'c7' | 'c8' | 'c9' | 'c10';

export interface IaRegistro {
  id: string;
  nombre: string;
  inicial: string;
  color: ColorIa | string;
  plan: PlanIa;
  metrica: MetricaIa;
  tipo: TipoIa;
  solo_texto: boolean;
  integrada: boolean;
  comando: string;
  entrada: EntradaIa | null;
  activa: boolean;
  disponible?: boolean;
}

export interface RespuestaIas {
  ias: IaRegistro[];
  max_personalizadas: number;
  colores: string[];
}

export interface RespuestaMutacionIa {
  ok: boolean;
  ia?: IaRegistro;
  ias: IaRegistro[];
}

export interface ResultadoPruebaIa {
  ok: boolean;
  salida?: string;
  error?: string;
}

export interface DatosAgregarIa {
  nombre: string;
  comando: string;
  entrada?: EntradaIa;
  plan?: PlanIa;
  color?: string;
}

export interface DatosEditarIa {
  id: string;
  nombre?: string;
  comando?: string;
  entrada?: EntradaIa;
  plan?: PlanIa;
  color?: string;
}

const COLORES_VALIDOS = new Set<string>(['c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8', 'c9', 'c10']);

/** Resuelve `var(--ia-cN)` para un código de color del registro o por índice cíclico. */
export function colorCssDeIa(color?: string | null, indice = 0): string {
  if (color && COLORES_VALIDOS.has(color)) return `var(--ia-${color})`;
  const slot = (((indice % 10) + 10) % 10) + 1;
  return `var(--ia-c${slot})`;
}

/** Obtiene la inicial del monograma a partir de la inicial declarada o del nombre visible. */
export function inicialDeIa(nombre: string, inicial?: string | null): string {
  const declarada = (inicial ?? '').trim();
  if (declarada) return declarada.slice(0, 1).toUpperCase();
  const limpia = nombre.trim();
  const alnum = limpia.match(/[A-Za-zÀ-ÿ0-9]/);
  return (alnum ? alnum[0] : limpia.slice(0, 1) || 'I').toUpperCase();
}

/** Cliente del registro único de IAs (/ias y /ias/*). */
@Injectable({ providedIn: 'root' })
export class IasService {
  private readonly api = inject(ApiService);

  listar(): Promise<RespuestaIas> {
    return this.api.get<RespuestaIas>('/ias');
  }

  agregar(datos: DatosAgregarIa): Promise<RespuestaMutacionIa> {
    return this.api.post<RespuestaMutacionIa>('/ias/agregar', datos);
  }

  editar(datos: DatosEditarIa): Promise<RespuestaMutacionIa> {
    return this.api.post<RespuestaMutacionIa>('/ias/editar', datos);
  }

  activar(id: string, activa: boolean): Promise<RespuestaMutacionIa> {
    return this.api.post<RespuestaMutacionIa>('/ias/activar', { id, activa });
  }

  quitar(id: string): Promise<RespuestaMutacionIa> {
    return this.api.post<RespuestaMutacionIa>('/ias/quitar', { id });
  }

  probar(comando: string, entrada: EntradaIa): Promise<ResultadoPruebaIa> {
    return this.api.post<ResultadoPruebaIa>('/ias/probar', { comando, entrada });
  }
}
