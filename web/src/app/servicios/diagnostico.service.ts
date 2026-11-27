import { Injectable } from '@angular/core';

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
  private token(): string {
    const meta = document.querySelector('meta[name="chat-token"]');
    return meta?.getAttribute('content') ?? '';
  }

  async obtener(refrescar = false): Promise<DiagnosticoRespuesta> {
    const url = refrescar ? '/diagnostico?refrescar=1' : '/diagnostico';
    const resp = await fetch(url, {
      headers: { 'X-Chat-Token': this.token() },
      cache: 'no-store',
    });
    if (!resp.ok) {
      let msg = `Error ${resp.status}`;
      try {
        const body = (await resp.json()) as { error?: string };
        if (body.error) msg = body.error;
      } catch {
        // Sin cuerpo JSON
      }
      throw new Error(msg);
    }
    return (await resp.json()) as DiagnosticoRespuesta;
  }
}
