import { Injectable, inject, signal } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { ApiService } from './api.service';
import { NAVEGADOR } from './navegador';

export interface EstadoAgentDeck {
  agent_deck?: boolean;
  agent_deck_url?: string;
}

export interface AbrirAgentDeckRespuesta {
  ok: boolean;
  url: string;
  iniciado: boolean;
}

export interface AvisoAgentDeck {
  tipo: 'ok' | 'aviso' | 'error';
  texto: string;
  url?: string;
}

/** Gestiona la disponibilidad y apertura del panel web de agent-deck desde Parley. */
@Injectable({ providedIn: 'root' })
export class AgentDeckService {
  private readonly api = inject(ApiService);
  private readonly navegador = inject(NAVEGADOR);

  readonly disponible = signal(false);
  readonly url = signal('');
  readonly abriendo = signal(false);
  readonly aviso = signal<AvisoAgentDeck | null>(null);

  private temporizador: ReturnType<typeof setTimeout> | null = null;

  async cargarEstado(): Promise<void> {
    try {
      const datos = await this.api.get<EstadoAgentDeck>('/estado');
      this.disponible.set(Boolean(datos.agent_deck));
      this.url.set(datos.agent_deck_url ?? '');
    } catch {
      // Si /estado falla, simplemente no mostramos el acceso directo.
    }
  }

  limpiarAviso(): void {
    if (this.temporizador !== null) {
      clearTimeout(this.temporizador);
      this.temporizador = null;
    }
    this.aviso.set(null);
  }

  async abrir(): Promise<void> {
    if (this.abriendo()) return;
    this.limpiarAviso();
    const t = TEXTOS_ES.agentDeck;
    // Abrir la pestaña en el mismo gesto del clic evita que el navegador la bloquee tras el POST.
    const pestana = this.navegador.abrirPestanaEnBlanco(
      'parley-agent-deck',
      t.pestanaTitulo,
      t.pestanaMensaje,
    );
    this.abriendo.set(true);
    try {
      const resp = await this.api.post<AbrirAgentDeckRespuesta>('/agent-deck/abrir', {});
      if (resp.url) this.url.set(resp.url);
      if (pestana && !pestana.closed) {
        pestana.navegar(resp.url);
      } else {
        const abierta = this.navegador.abrirEnNuevaPestana(resp.url);
        if (!abierta) {
          this.fijarAviso({ tipo: 'aviso', texto: t.popupBloqueado(resp.url), url: resp.url }, 6500);
          return;
        }
      }
      if (resp.iniciado) {
        this.fijarAviso({ tipo: 'ok', texto: t.iniciado }, 2500);
      }
    } catch (e) {
      pestana?.cerrarSiEnBlanco();
      const detalle = e instanceof Error ? e.message : String(e);
      this.fijarAviso({ tipo: 'error', texto: t.errorAbrir(detalle) });
    } finally {
      this.abriendo.set(false);
    }
  }

  private fijarAviso(aviso: AvisoAgentDeck, duracionMs?: number): void {
    this.limpiarAviso();
    this.aviso.set(aviso);
    if (duracionMs !== undefined) {
      this.temporizador = setTimeout(() => {
        this.temporizador = null;
        this.aviso.set(null);
      }, duracionMs);
    }
  }
}
