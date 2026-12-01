import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import {
  Comprobacion,
  DiagnosticoRespuesta,
  DiagnosticoService,
} from '../servicios/diagnostico.service';

export type TemaOpcion = 'auto' | 'claro' | 'oscuro';

const LOGOS_POR_ID: Record<string, string> = {
  claude: '/iconos/ias/claude.svg',
  gemini: '/iconos/ias/gemini.svg',
  codex: '/iconos/ias/codex.svg',
  omniroute: '/iconos/ias/openrouter.svg',
};

const IDS_IAS = new Set(['claude', 'gemini', 'codex', 'omniroute']);

@Component({
  selector: 'app-instalador',
  templateUrl: './instalador.component.html',
})
export class InstaladorComponent implements OnInit {
  private readonly servicio = inject(DiagnosticoService);

  readonly t = TEXTOS_ES;
  readonly cargando = signal(true);
  readonly error = signal<string | null>(null);
  readonly datos = signal<DiagnosticoRespuesta | null>(null);
  readonly copiadoClave = signal<string | null>(null);
  readonly tema = signal<TemaOpcion>(this.leerTemaInicial());

  readonly ias = computed(() => {
    const lista = this.datos()?.comprobaciones ?? [];
    return lista.filter((c) => IDS_IAS.has(c.id));
  });

  readonly entorno = computed(() => {
    const lista = this.datos()?.comprobaciones ?? [];
    return lista.filter((c) => !IDS_IAS.has(c.id));
  });

  readonly entornoTodoOk = computed(() => {
    const lista = this.entorno();
    return lista.length > 0 && lista.every((c) => c.estado === 'ok');
  });

  readonly pendientes = computed(() => {
    const r = this.datos()?.resumen;
    return r ? r.aviso + r.error : 0;
  });

  ngOnInit(): void {
    void this.cargar(true);
  }

  async cargar(refrescar: boolean): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      const res = await this.servicio.obtener(refrescar);
      this.datos.set(res);
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Error de conexión');
    } finally {
      this.cargando.set(false);
    }
  }

  cambiarTema(opcion: TemaOpcion): void {
    this.tema.set(opcion);
    try {
      localStorage.setItem('tema', opcion);
    } catch {
      // Ignorar si storage está bloqueado
    }
    document.documentElement.dataset['tema'] = opcion;
  }

  logoDe(id: string): string | null {
    return LOGOS_POR_ID[id] ?? null;
  }

  etiquetaEstado(item: Comprobacion): string {
    return this.t.estados[item.estado];
  }

  expandirPorDefecto(item: Comprobacion): boolean {
    return item.estado === 'error' || item.estado === 'aviso';
  }

  async copiar(clave: string, texto: string): Promise<void> {
    let copiado = false;
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(texto);
        copiado = true;
      } catch {
        copiado = false;
      }
    }
    if (!copiado) {
      const area = document.createElement('textarea');
      area.value = texto;
      area.setAttribute('readonly', '');
      area.className = 'sr-copia';
      document.body.appendChild(area);
      area.select();
      try {
        copiado = document.execCommand('copy');
      } catch {
        copiado = false;
      }
      area.remove();
    }
    if (copiado) {
      this.copiadoClave.set(clave);
      setTimeout(() => {
        if (this.copiadoClave() === clave) this.copiadoClave.set(null);
      }, 2000);
    }
  }

  irAlChat(omitir = false): void {
    if (omitir) {
      try {
        sessionStorage.setItem('parley_omitir_instalador', '1');
      } catch {
        // Ignorar si sessionStorage no está disponible
      }
      window.location.assign('/?chat=1');
      return;
    }
    window.location.assign('/');
  }

  private leerTemaInicial(): TemaOpcion {
    try {
      const guardado = localStorage.getItem('tema');
      if (guardado === 'claro' || guardado === 'oscuro' || guardado === 'auto') {
        return guardado;
      }
    } catch {
      // Ignorar
    }
    return 'auto';
  }
}
