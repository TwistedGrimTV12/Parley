/**
 * Avisos de límite de uso (portado de avisos-uso.js de la UI clásica).
 * Sesión de 5 h: aviso al llegar al 90 %. Cuota semanal: aviso al pasar del 50 %.
 * Cada aviso sale una sola vez por ventana; la ventana se identifica por la hora de reinicio.
 * La lógica es pura (sin DOM ni red) para poder probarla con Vitest.
 */

export const UMBRAL_SESION = 90;
export const UMBRAL_SEMANA = 50;
export const CLAVE_ALMACEN = 'avisos_uso';

const SESION_CLAUDE = 'Sesión actual (5 h)';
const SESION_AGY = 'Five Hour Limit Remaining';
const SEMANA_AGY = 'Weekly Limit Remaining';
const SEMANA_CLAUDE_PREFIJO = 'Semanal';

export interface LimiteClaude {
  nombre: string;
  /** Porcentaje ya usado. */
  usado: number;
  /** Instante de reinicio en segundos Unix. */
  reinicia?: number | null;
}

export interface LimiteGemini {
  nombre: string;
  /** Antigravity informa lo que QUEDA, no lo usado. */
  restante: number;
  reinicia?: number | null;
}

export interface CuotaGenericaIa {
  ok: boolean;
  limites?: LimiteClaude[];
}

export interface RespuestaCuotas {
  claude?: { ok: boolean; limites?: LimiteClaude[] };
  gemini?: { ok: boolean; grupos?: { grupo: string; limites: LimiteGemini[] }[] };
  [iaId: string]:
    | { ok: boolean; limites?: LimiteClaude[]; grupos?: { grupo: string; limites: LimiteGemini[] }[] }
    | undefined;
}

export interface LimiteAviso {
  ia: string;
  tipo: 'sesion' | 'semana';
  usado: number;
  reinicia: number | null;
}

export interface AvisoUso extends LimiteAviso {
  /** Clave de ventana: `ia:tipo`. Sirve también como etiqueta de la notificación. */
  clave: string;
}

export type VistosAvisos = Record<string, number>;

const NOMBRES: Record<string, string> = { claude: 'Claude', gemini: 'Gemini' };

const masUsado = <T extends { usado: number }>(lista: T[]): T | null =>
  lista.reduce<T | null>((m, l) => (!m || l.usado > m.usado ? l : m), null);

const redondea2 = (n: number) => Math.round(n * 100) / 100;

/** De la respuesta de /cuotas saca una lista plana de límites con «% usado». */
export function limitesDeCuotas(d: RespuestaCuotas | null | undefined): LimiteAviso[] {
  const salida: LimiteAviso[] = [];

  const c = d?.claude;
  if (c?.ok && Array.isArray(c.limites)) {
    const ses = c.limites.find((l) => l.nombre === SESION_CLAUDE);
    const sem = masUsado(c.limites.filter((l) => String(l.nombre).startsWith(SEMANA_CLAUDE_PREFIJO)));
    if (ses) salida.push({ ia: 'claude', tipo: 'sesion', usado: ses.usado, reinicia: ses.reinicia ?? null });
    if (sem) salida.push({ ia: 'claude', tipo: 'semana', usado: sem.usado, reinicia: sem.reinicia ?? null });
  }

  const g = d?.gemini;
  if (g?.ok && Array.isArray(g.grupos)) {
    const todos = g.grupos.flatMap((x) =>
      x.limites.map((l) => ({ ...l, grupo: x.grupo, usado: redondea2(100 - l.restante) })),
    );
    const de = (nombre: string) => {
      const l = todos.filter((x) => x.nombre === nombre);
      const propios = l.filter((x) => /gemini/i.test(x.grupo)); // si hay grupo de Gemini, manda ese
      return masUsado(propios.length ? propios : l);
    };
    const ses = de(SESION_AGY);
    const sem = de(SEMANA_AGY);
    if (ses) salida.push({ ia: 'gemini', tipo: 'sesion', usado: ses.usado, reinicia: ses.reinicia ?? null });
    if (sem) salida.push({ ia: 'gemini', tipo: 'semana', usado: sem.usado, reinicia: sem.reinicia ?? null });
  }

  if (d) {
    for (const [iaId, datos] of Object.entries(d)) {
      if (iaId === 'claude' || iaId === 'gemini' || !datos?.ok || !Array.isArray(datos.limites)) continue;
      const ses = datos.limites.find((l) => l.nombre === SESION_CLAUDE);
      const sem = masUsado(datos.limites.filter((l) => String(l.nombre).startsWith(SEMANA_CLAUDE_PREFIJO)));
      if (ses) salida.push({ ia: iaId, tipo: 'sesion', usado: ses.usado, reinicia: ses.reinicia ?? null });
      if (sem) salida.push({ ia: iaId, tipo: 'semana', usado: sem.usado, reinicia: sem.reinicia ?? null });
    }
  }

  return salida;
}

/** Decide qué avisos tocan. `vistos` guarda, por límite, la ventana en la que ya se avisó. */
export function decidirAvisos(
  limites: LimiteAviso[],
  vistos: VistosAvisos | null | undefined,
): { avisos: AvisoUso[]; vistos: VistosAvisos } {
  const nuevos: VistosAvisos = { ...(vistos ?? {}) };
  const avisos: AvisoUso[] = [];
  for (const l of limites) {
    const umbral = l.tipo === 'sesion' ? UMBRAL_SESION : UMBRAL_SEMANA;
    if (!(l.usado >= umbral)) continue;
    const clave = `${l.ia}:${l.tipo}`;
    // El servidor da X:59:59 o X:00:00: se redondea a la hora para no avisar dos veces por lo mismo.
    const ventana = l.reinicia ? Math.round(l.reinicia / 3600) : 0;
    if (nuevos[clave] === ventana) continue;
    nuevos[clave] = ventana;
    avisos.push({ ...l, clave });
  }
  return { avisos, vistos: nuevos };
}

/** Tiempo hasta un instante Unix (en segundos), en formato corto: «5 min», «2 h 10 min», «3 d». */
export function hasta(ts: number, ahora: number = Date.now()): string {
  const m = Math.max(0, Math.round((ts * 1000 - ahora) / 60000));
  if (m >= 1440) return Math.round(m / 1440) + ' d';
  if (m >= 60) return Math.floor(m / 60) + ' h ' + (m % 60) + ' min';
  return m + ' min';
}

export interface TextosAvisos {
  sesion: string;
  semana: string;
  reinicia: string;
}

/** Texto del aviso. Las plantillas vienen de i18n (TEXTOS_ES.avisos). */
export function textoAviso(
  a: LimiteAviso,
  textos: TextosAvisos,
  ahora: number = Date.now(),
  nombres?: Record<string, string>,
): string {
  const vars = {
    ia: nombres?.[a.ia] ?? NOMBRES[a.ia] ?? a.ia,
    pct: String(Math.round(a.usado)),
    cuando: a.reinicia ? hasta(a.reinicia, ahora) : '',
  };
  const base = plantilla(a.tipo === 'sesion' ? textos.sesion : textos.semana, vars);
  return a.reinicia ? base + ' ' + plantilla(textos.reinicia, vars) : base;
}

export function plantilla(texto: string, vars: Record<string, string>): string {
  return texto.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? vars[k] : m));
}
