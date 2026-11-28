import { Injectable, inject } from '@angular/core';
import { ApiService } from './api.service';

export type EstadoComprobacion = 'ok' | 'aviso' | 'error' | 'opcional';

export interface PasoGuia {
  titulo: string;
  descripcion: string;
  comando?: string;
}

export interface Comprobacion {
  id: string;
  titulo: string;
  categoria: 'esencial' | 'opcional' | 'entorno';
  esencial: boolean;
  estado: EstadoComprobacion;
  version: string;
  ruta: string;
  autenticado: boolean | null;
  resumen: string;
  detalle: string;
  pasos_guia: PasoGuia[];
}

export interface DiagnosticoRespuesta {
  version_parley: string;
  todo_esencial_ok: boolean;
  listo_para_chatear: boolean;
  resumen: {
    ok: number;
    aviso: number;
    error: number;
    opcional: number;
  };
  comprobado_en: number;
  comprobaciones: Comprobacion[];
}

@Injectable({ providedIn: 'root' })
export class DiagnosticoService {
  private readonly api = inject(ApiService);

  obtener(refrescar = false): Promise<DiagnosticoRespuesta> {
    const url = refrescar ? '/diagnostico?refrescar=1' : '/diagnostico';
    return this.api.get<DiagnosticoRespuesta>(url);
  }
}
