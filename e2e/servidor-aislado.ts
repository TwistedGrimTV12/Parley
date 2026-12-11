import { test as base, expect } from '@playwright/test';
import { ChildProcess, spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';

export interface MensajeSeed {
  autor: string;
  texto: string;
  imagenes?: string[];
  archivos?: string[];
  chips?: unknown[];
}

export interface ConversacionSeed {
  id: string;
  titulo: string;
  proyecto?: string;
  actualizada: number;
  creada?: number;
  mensajes: MensajeSeed[];
}

export interface ServidorAislado {
  url: string;
  puerto: number;
  /** Cookie que el servidor da a quien llega con el enlace del lanzador (el arnés la pone ya en el navegador). */
  cookie: { name: string; value: string };
  carpetaTrabajo: string;
  carpetaConversaciones: string;
}

const RAIZ_REPO = path.resolve(__dirname, '..');

export const CONVERSACIONES_BASE: ConversacionSeed[] = [
  {
    id: '1700000000003',
    titulo: 'Plan de migración',
    proyecto: 'Parley',
    actualizada: Math.floor(Date.now() / 1000) - 120,
    mensajes: [
      { autor: 'Tú', texto: 'Plan de migración' },
      { autor: 'Claude', texto: 'Empezamos por la barra lateral de conversaciones.' },
    ],
  },
  {
    id: '1700000000002',
    titulo: '<img src=x onerror=alert(1)>',
    proyecto: 'Trabajo',
    actualizada: Math.floor(Date.now() / 1000) - 3600,
    mensajes: [
      { autor: 'Tú', texto: 'Prueba de XSS en título' },
      { autor: 'Gemini', texto: 'El título debe pintarse como texto literal.' },
    ],
  },
  {
    id: '1700000000001',
    titulo: 'Notas sueltas (alpha.*)',
    proyecto: '',
    actualizada: Math.floor(Date.now() / 1000) - 86400,
    mensajes: [
      { autor: 'Tú', texto: 'Apuntes varios del día' },
      { autor: 'Claude', texto: 'Guardados sin proyecto asignado.' },
    ],
  },
];

function puertoLibre(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      const port = typeof addr === 'object' && addr ? addr.port : 0;
      srv.close((err) => (err ? reject(err) : resolve(port)));
    });
  });
}

function esperarServidor(url: string, proc: ChildProcess, salida: () => string): Promise<void> {
  const inicio = Date.now();
  return new Promise((resolve, reject) => {
    const intentar = () => {
      if (proc.exitCode !== null) {
        reject(new Error(`servidor.py terminó antes de arrancar (${proc.exitCode}):\n${salida()}`));
        return;
      }
      const req = http.get(url, (res) => {
        res.resume();
        if (res.statusCode === 200) {
          resolve();
        } else if (Date.now() - inicio > 10_000) {
          reject(new Error(`Respuesta inesperada ${res.statusCode} desde ${url}`));
        } else {
          setTimeout(intentar, 50);
        }
      });
      req.on('error', () => {
        if (Date.now() - inicio > 10_000) {
          reject(new Error(`Timeout esperando a ${url}:\n${salida()}`));
        } else {
          setTimeout(intentar, 50);
        }
      });
    };
    intentar();
  });
}

async function detenerProceso(proc: ChildProcess): Promise<void> {
  if (proc.exitCode !== null) return;
  proc.kill('SIGTERM');
  await new Promise<void>((resolve) => {
    const timer = setTimeout(() => {
      if (proc.exitCode === null) proc.kill('SIGKILL');
      resolve();
    }, 3_000);
    proc.once('exit', () => {
      clearTimeout(timer);
      resolve();
    });
  });
}

export const test = base.extend<{
  semilla: ConversacionSeed[];
  permitirErroresConsola: boolean;
  recursos: string | null;
  servidor: ServidorAislado;
}>({
  semilla: [CONVERSACIONES_BASE, { option: true }],
  permitirErroresConsola: [false, { option: true }],
  // Perfil de recursos del servidor. null = el de por defecto, que con «normal» depende de los núcleos del equipo
  // (en un runner de 4 núcleos solo corre 1 IA a la vez). Los tests que necesitan IAs simultáneas piden 'sin_limites'.
  recursos: [null, { option: true }],

  servidor: async ({ semilla, recursos }, use) => {
    const baseTmp = fs.mkdtempSync(path.join(os.tmpdir(), 'parley-e2e-'));
    const carpetaTrabajo = path.join(baseTmp, 'trabajo');
    const carpetaConversaciones = path.join(baseTmp, 'conversaciones');
    fs.mkdirSync(carpetaTrabajo, { recursive: true });
    fs.mkdirSync(carpetaConversaciones, { recursive: true });

    for (const c of semilla) {
      const datos = {
        id: c.id,
        titulo: c.titulo,
        titulo_fijo: c.titulo,
        creada: c.creada ?? c.actualizada - 60,
        actualizada: c.actualizada,
        proyecto: c.proyecto ?? '',
        mensajes: c.mensajes.map((m) => ({
          autor: m.autor,
          texto: m.texto,
          imagenes: m.imagenes ?? [],
          archivos: m.archivos ?? [],
          chips: m.chips ?? [],
        })),
      };
      fs.writeFileSync(
        path.join(carpetaConversaciones, `${c.id}.json`),
        JSON.stringify(datos),
        'utf-8',
      );
    }

    const carpetaBin = path.join(baseTmp, 'bin');
    fs.mkdirSync(carpetaBin, { recursive: true });
    for (const nombre of ['claude', 'agy', 'codex']) {
      fs.writeFileSync(path.join(carpetaBin, nombre), '#!/bin/sh\nexit 0\n', { mode: 0o755 });
    }

    // HOME propio con skills de prueba: así los tests no dependen de las skills reales del equipo
    // (en CI no hay ninguna) ni leen credenciales del usuario.
    const carpetaHome = path.join(baseTmp, 'home');
    for (const [nombre, descripcion] of [
      ['prueba-e2e', 'Skill de prueba para los tests e2e.'],
      ['revisar-e2e', 'Otra skill de prueba para los tests e2e.'],
    ]) {
      const dir = path.join(carpetaHome, '.claude', 'skills', nombre);
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(path.join(dir, 'SKILL.md'), `---\nname: ${nombre}\ndescription: ${descripcion}\n---\n\n# ${nombre}\n`);
    }

    const puerto = await puertoLibre();
    const url = `http://127.0.0.1:${puerto}`;
    const logs: string[] = [];
    const secreto = crypto.randomBytes(24).toString('base64url');
    // El servidor lee el secreto de <estado>/acceso.key (ya no del entorno).
    const carpetaEstado = path.join(baseTmp, 'estado');
    fs.mkdirSync(carpetaEstado, { recursive: true, mode: 0o700 });
    fs.writeFileSync(path.join(carpetaEstado, 'acceso.key'), `${secreto}\n`, { mode: 0o600 });
    const cookie = {
      name: `parley_${puerto}`,
      value: crypto.createHash('sha256').update(`parley-sesion:${secreto}`).digest('hex'),
    };
    // El servidor guarda config.json y uso.json junto a servidor.py.
    const programa = path.join(baseTmp, 'programa');
    fs.mkdirSync(programa);
    for (const archivo of fs.readdirSync(RAIZ_REPO)) {
      if (/\.(py|js|css|html|webmanifest)$/.test(archivo) || archivo === 'VERSION') {
        fs.copyFileSync(path.join(RAIZ_REPO, archivo), path.join(programa, archivo));
      }
    }
    fs.cpSync(path.join(RAIZ_REPO, 'iconos'), path.join(programa, 'iconos'), { recursive: true });
    fs.cpSync(path.join(RAIZ_REPO, 'web/dist'), path.join(programa, 'web/dist'), { recursive: true });
    if (recursos) fs.writeFileSync(path.join(programa, 'config.json'), JSON.stringify({ recursos }), 'utf-8');
    const proc = spawn('python3', [path.join(programa, 'servidor.py')], {
      cwd: programa,
      env: {
        ...process.env,
        PATH: `${carpetaBin}${path.delimiter}${process.env.PATH ?? ''}`,
        HOME: carpetaHome,
        USERPROFILE: carpetaHome,
        PYTHONUNBUFFERED: '1',
        CHAT_IAS_PUERTO: String(puerto),
        CHAT_IAS_ESTADO: carpetaEstado,
        CHAT_IAS_SIN_AISLAMIENTO: "1",   // las IAs falsas viven en /tmp, que bwrap oculta
        CHAT_IAS_TRABAJO: carpetaTrabajo,
        CHAT_IAS_CONVERSACIONES: carpetaConversaciones,
        CHAT_IAS_ESPACIOS: path.join(baseTmp, 'espacios'),   // worktrees de Espacios Git, nunca en el XDG real
      },
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    proc.stdout?.on('data', (chunk) => logs.push(chunk.toString()));
    proc.stderr?.on('data', (chunk) => logs.push(chunk.toString()));

    try {
      await esperarServidor(`${url}/salud`, proc, () => logs.join(''));
      await use({ url, puerto, cookie, carpetaTrabajo, carpetaConversaciones });
    } finally {
      await detenerProceso(proc);
      fs.rmSync(baseTmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });   // una CLI falsa puede seguir escribiendo un instante
    }
  },

  page: async ({ page, servidor, permitirErroresConsola }, use) => {
    // Como si el lanzador ya hubiera abierto el enlace secreto: sin esta cookie el servidor no sirve nada.
    await page.context().addCookies([{ ...servidor.cookie, url: servidor.url, httpOnly: true, sameSite: 'Strict' }]);
    const erroresPagina: string[] = [];
    const erroresConsola: string[] = [];
    const dialogos: string[] = [];

    page.on('pageerror', (err) => erroresPagina.push(err.message));
    page.on('dialog', async (dialog) => {
      dialogos.push(`${dialog.type()}: ${dialog.message()}`);
      await dialog.dismiss();
    });
    page.on('console', (msg) => {
      if (msg.type() === 'error') {
        erroresConsola.push(msg.text());
      }
    });

    await use(page);

    expect(dialogos, 'No debe usarse prompt/confirm/alert ni dispararse XSS').toEqual([]);
    expect(erroresPagina, 'Errores JS no capturados').toEqual([]);
    const violacionesCsp = erroresConsola.filter((t) => /Content Security Policy|Refused to/i.test(t));
    expect(violacionesCsp, 'Violaciones de CSP').toEqual([]);
    if (!permitirErroresConsola) {
      expect(erroresConsola, 'Errores en consola del navegador').toEqual([]);
    }
  },
});

export { expect };
