import { Injectable } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';

/** Cliente HTTP del servidor local: añade el token de sesión y traduce los errores. */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private token(): string {
    const meta = document.querySelector('meta[name="chat-token"]');
    return meta?.getAttribute('content') ?? '';
  }

  async get<T>(url: string): Promise<T> {
    const resp = await fetch(url, {
      headers: { 'X-Chat-Token': this.token() },
      cache: 'no-store',
    });
    return this.leer<T>(resp);
  }

  async post<T>(url: string, cuerpo: unknown): Promise<T> {
    const resp = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Chat-Token': this.token() },
      cache: 'no-store',
      body: JSON.stringify(cuerpo),
    });
    return this.leer<T>(resp);
  }

  private async leer<T>(resp: Response): Promise<T> {
    if (resp.status === 403) throw new Error(TEXTOS_ES.errores.sesionCaducada);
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
    return (await resp.json()) as T;
  }
}
