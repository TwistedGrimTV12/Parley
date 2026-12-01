import { inject, Injectable } from '@angular/core';
import { TEXTOS_ES } from '../i18n/es';
import { ApiService } from './api.service';
import {
  AvisoUso,
  CLAVE_ALMACEN,
  decidirAvisos,
  limitesDeCuotas,
  RespuestaCuotas,
  textoAviso,
  VistosAvisos,
} from './avisos-uso';
import { ToastService } from './toast.service';

/** Mismo ritmo que la UI clásica: consulta /cuotas cada 5 minutos. */
const INTERVALO_MS = 5 * 60 * 1000;
/** Mismo tiempo en pantalla que el toast de la UI clásica. */
const DURACION_TOAST_MS = 12000;

/**
 * Avisa de los límites de uso en Angular: toast siempre y notificación del navegador
 * cuando la pestaña está oculta y el usuario ha dado permiso.
 * Comparte la clave `avisos_uso` de localStorage con la UI clásica: cada aviso sale una vez,
 * aunque las dos interfaces estén abiertas a la vez.
 */
@Injectable({ providedIn: 'root' })
export class AvisosUsoService {
  private readonly api = inject(ApiService);
  private readonly toast = inject(ToastService);
  private readonly textos = TEXTOS_ES.avisos;
  private iniciado = false;

  /** Arranca la comprobación inmediata y periódica. Llamadas repetidas no hacen nada. */
  iniciar(): void {
    if (this.iniciado) return;
    this.iniciado = true;
    void this.revisar();
    setInterval(() => void this.revisar(), INTERVALO_MS);
  }

  /** Pide /cuotas y avisa de lo que toque. Si la petición falla, no avisa de nada. */
  async revisar(): Promise<AvisoUso[]> {
    let datos: RespuestaCuotas;
    try {
      datos = await this.api.get<RespuestaCuotas>('/cuotas');
    } catch {
      return [];
    }
    return this.procesar(datos);
  }

  /** Lógica pura de la revisión, separada de la red para poder probarla. */
  procesar(datos: RespuestaCuotas): AvisoUso[] {
    const { avisos, vistos } = decidirAvisos(limitesDeCuotas(datos), this.leerVistos());
    if (!avisos.length) return avisos;
    this.guardarVistos(vistos);
    for (const aviso of avisos) this.avisar(aviso);
    return avisos;
  }

  /** Solo si el navegador lo soporta y aún no se ha decidido. Debe llamarse desde un clic. */
  async pedirPermisoNotificaciones(): Promise<NotificationPermission | 'no-soportado'> {
    if (typeof Notification === 'undefined') return 'no-soportado';
    return Notification.requestPermission();
  }

  private avisar(aviso: AvisoUso): void {
    const texto = textoAviso(aviso, this.textos);
    const accion = this.puedePedirPermiso()
      ? { texto: this.textos.activarNotificaciones, ejecutar: () => void this.pedirPermisoNotificaciones() }
      : undefined;
    this.toast.mostrar(texto, 'aviso', DURACION_TOAST_MS, accion);
    this.notificarSiOculta(aviso.clave, texto);
  }

  private notificarSiOculta(clave: string, texto: string): void {
    if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return;
    if (!document.hidden) return; // con la pestaña a la vista basta el toast
    new Notification(this.textos.notificacionTitulo, { body: texto, tag: `parley-uso-${clave}` });
  }

  private puedePedirPermiso(): boolean {
    return typeof Notification !== 'undefined' && Notification.permission === 'default';
  }

  private leerVistos(): VistosAvisos {
    try {
      return JSON.parse(localStorage.getItem(CLAVE_ALMACEN) ?? '{}') ?? {};
    } catch {
      return {};
    }
  }

  private guardarVistos(vistos: VistosAvisos): void {
    try {
      localStorage.setItem(CLAVE_ALMACEN, JSON.stringify(vistos));
    } catch {
      // Sin almacenamiento: avisará cada vez, como en la UI clásica.
    }
  }
}
