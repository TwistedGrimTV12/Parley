import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import {
  Comprobacion,
  DiagnosticoRespuesta,
  DiagnosticoService,
  EstadoComprobacion,
  PasoGuia,
} from '../servicios/diagnostico.service';
import { colorCssDeIa, IaRegistro, IasService, inicialDeIa, PlanIa } from '../servicios/ias.service';

export type TemaOpcion = 'auto' | 'claro' | 'oscuro';

export interface TarjetaIaDiagnostico {
  id: string;
  titulo: string;
  inicial: string;
  colorCss: string;
  plan?: PlanIa;
  estado: EstadoComprobacion;
  resumen: string;
  detalle: string;
  ruta: string;
  pasos_guia: PasoGuia[];
}

const IDS_ENTORNO = new Set(['python', 'trabajo', 'menu']);

const esEntorno = (c: Comprobacion): boolean => c.categoria === 'entorno' || IDS_ENTORNO.has(c.id);

@Component({
  selector: 'app-instalador',
  templateUrl: './instalador.component.html',
})
export class InstaladorComponent implements OnInit {
  private readonly servicio = inject(DiagnosticoService);
  private readonly iasService = inject(IasService);

  readonly t = TEXTOS_ES;
  readonly cargando = signal(true);
  readonly error = signal<string | null>(null);
  readonly datos = signal<DiagnosticoRespuesta | null>(null);
  readonly iasRegistro = signal<IaRegistro[]>([]);
  readonly copiadoClave = signal<string | null>(null);
  readonly tema = signal<TemaOpcion>(this.leerTemaInicial());

  readonly ias = computed<TarjetaIaDiagnostico[]>(() => {
    const comprobaciones = (this.datos()?.comprobaciones ?? []).filter((c) => !esEntorno(c));
    const registro = this.iasRegistro();
    const porId = new Map(registro.map((ia) => [ia.id, ia]));

    const tarjetas: TarjetaIaDiagnostico[] = comprobaciones.map((c, idx) => {
      const claveReg = c.id === 'omniroute' ? 'deepseek' : c.id;
      const reg = porId.get(c.id) ?? porId.get(claveReg);
      return {
        id: c.id,
        titulo: reg?.nombre ?? c.titulo,
        inicial: inicialDeIa(reg?.nombre ?? c.titulo, reg?.inicial),
        colorCss: colorCssDeIa(reg?.color, idx),
        plan: reg?.plan,
        estado: c.estado,
        resumen: c.resumen,
        detalle: c.detalle,
        ruta: c.ruta,
        pasos_guia: c.pasos_guia,
      };
    });

    const idsDiag = new Set(tarjetas.map((t) => t.id));
    let indiceExtra = tarjetas.length;
    for (const ia of registro) {
      if (ia.integrada || idsDiag.has(ia.id)) continue;
      const disponible = Boolean(ia.disponible);
      const estado: EstadoComprobacion = !ia.activa ? 'opcional' : disponible ? 'ok' : 'aviso';
      const resumen = !ia.activa
        ? this.t.iaPersonalizada.inactiva
        : disponible
          ? this.t.iaPersonalizada.lista
          : this.t.iaPersonalizada.noDisponible;
      tarjetas.push({
        id: ia.id,
        titulo: ia.nombre,
        inicial: inicialDeIa(ia.nombre, ia.inicial),
        colorCss: colorCssDeIa(ia.color, indiceExtra),
        plan: ia.plan,
        estado,
        resumen,
        detalle: this.t.iaPersonalizada.detalle,
        ruta: ia.comando,
        pasos_guia: [],
      });
      indiceExtra += 1;
    }

    return tarjetas;
  });

  readonly entorno = computed(() => {
    const lista = this.datos()?.comprobaciones ?? [];
    return lista.filter((c) => esEntorno(c));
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
      const [res, reg] = await Promise.all([
        this.servicio.obtener(refrescar),
        this.iasService.listar().catch(() => null),
      ]);
      this.datos.set(res);
      if (reg?.ias) {
        this.iasRegistro.set(reg.ias);
      }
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

  etiquetaEstado(item: { estado: EstadoComprobacion }): string {
    return this.t.estados[item.estado];
  }

  etiquetaPlan(plan: PlanIa): string {
    return this.t.planes[plan];
  }

  expandirPorDefecto(item: { estado: EstadoComprobacion }): boolean {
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
