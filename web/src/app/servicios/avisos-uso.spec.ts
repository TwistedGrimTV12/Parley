import { decidirAvisos, hasta, limitesDeCuotas, LimiteAviso, textoAviso } from './avisos-uso';

const TEXTOS = {
  sesion: '{ia}: llevas el {pct} % de la sesión de 5 h.',
  semana: '{ia}: ya usaste el {pct} % del límite semanal.',
  reinicia: 'Se restablece en {cuando}.',
};

describe('limitesDeCuotas', () => {
  it('saca sesión y la semana más gastada de Claude', () => {
    const lista = limitesDeCuotas({
      claude: {
        ok: true,
        limites: [
          { nombre: 'Sesión actual (5 h)', usado: 40, reinicia: 1000 },
          { nombre: 'Semanal (todos)', usado: 30, reinicia: 2000 },
          { nombre: 'Semanal (Opus)', usado: 60, reinicia: 3000 },
        ],
      },
    });
    expect(lista).toEqual([
      { ia: 'claude', tipo: 'sesion', usado: 40, reinicia: 1000 },
      { ia: 'claude', tipo: 'semana', usado: 60, reinicia: 3000 },
    ]);
  });

  it('invierte el «restante» de Gemini y prefiere el grupo de Gemini', () => {
    const lista = limitesDeCuotas({
      gemini: {
        ok: true,
        grupos: [
          { grupo: 'Otros', limites: [{ nombre: 'Five Hour Limit Remaining', restante: 5, reinicia: 500 }] },
          { grupo: 'Gemini Pro', limites: [{ nombre: 'Five Hour Limit Remaining', restante: 20, reinicia: 600 }] },
        ],
      },
    });
    expect(lista).toEqual([{ ia: 'gemini', tipo: 'sesion', usado: 80, reinicia: 600 }]);
  });

  it('no devuelve nada si la respuesta no trae datos válidos', () => {
    expect(limitesDeCuotas(null)).toEqual([]);
    expect(limitesDeCuotas({ claude: { ok: false, limites: [] } })).toEqual([]);
  });

  it('extrae cuotas de IAs adicionales con formato estándar de límites', () => {
    const lista = limitesDeCuotas({
      codex: {
        ok: true,
        limites: [{ nombre: 'Sesión actual (5 h)', usado: 92, reinicia: 4000 }],
      },
    });
    expect(lista).toEqual([{ ia: 'codex', tipo: 'sesion', usado: 92, reinicia: 4000 }]);
  });
});

describe('decidirAvisos', () => {
  const sesion = (usado: number, reinicia = 7200): LimiteAviso => ({ ia: 'claude', tipo: 'sesion', usado, reinicia });

  it('avisa de la sesión solo a partir del 90 %', () => {
    expect(decidirAvisos([sesion(89.9)], {}).avisos).toEqual([]);
    expect(decidirAvisos([sesion(90)], {}).avisos).toHaveLength(1);
  });

  it('avisa de la semana a partir del 50 %', () => {
    const semana: LimiteAviso = { ia: 'gemini', tipo: 'semana', usado: 50, reinicia: 7200 };
    expect(decidirAvisos([semana], {}).avisos).toHaveLength(1);
  });

  it('no repite el aviso dentro de la misma ventana y sí en una ventana nueva', () => {
    const primera = decidirAvisos([sesion(95)], {});
    const repetida = decidirAvisos([sesion(96)], primera.vistos);
    expect(repetida.avisos).toEqual([]);

    const nueva = decidirAvisos([sesion(92, 7200 + 5 * 3600)], repetida.vistos);
    expect(nueva.avisos).toHaveLength(1);
  });

  it('trata como la misma ventana los reinicios que difieren menos de media hora', () => {
    const primera = decidirAvisos([sesion(95, 7199)], {});
    const otra = decidirAvisos([sesion(95, 7230)], primera.vistos);
    expect(otra.avisos).toEqual([]);
  });
});

describe('hasta', () => {
  const ahora = 0;
  it('formatea minutos, horas y días', () => {
    expect(hasta(90 * 60, ahora)).toBe('1 h 30 min');
    expect(hasta(45 * 60, ahora)).toBe('45 min');
    expect(hasta(2 * 1440 * 60, ahora)).toBe('2 d');
  });

  it('no devuelve tiempos negativos', () => {
    expect(hasta(-600, ahora)).toBe('0 min');
  });
});

describe('textoAviso', () => {
  it('pone el nombre de la IA, el porcentaje y el reinicio', () => {
    const texto = textoAviso(
      { ia: 'gemini', tipo: 'semana', usado: 51.4, reinicia: 90 * 60 + Math.floor(Date.now() / 1000) },
      TEXTOS,
      Date.now(),
    );
    expect(texto).toBe('Gemini: ya usaste el 51 % del límite semanal. Se restablece en 1 h 30 min.');
  });

  it('omite la frase de reinicio cuando no hay hora', () => {
    const texto = textoAviso({ ia: 'claude', tipo: 'sesion', usado: 91, reinicia: null }, TEXTOS);
    expect(texto).toBe('Claude: llevas el 91 % de la sesión de 5 h.');
  });

  it('usa el mapa de nombres dinámicos para IAs personalizadas', () => {
    const texto = textoAviso(
      { ia: 'p-ollama', tipo: 'sesion', usado: 93, reinicia: null },
      TEXTOS,
      Date.now(),
      { 'p-ollama': 'Ollama local' },
    );
    expect(texto).toBe('Ollama local: llevas el 93 % de la sesión de 5 h.');
  });
});
