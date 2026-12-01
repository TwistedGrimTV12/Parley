import { TestBed } from '@angular/core/testing';
import { ApiService } from './api.service';
import {
  Conversacion,
  ConversacionesService,
  SIN_PROYECTO,
} from './conversaciones.service';
import { NAVEGADOR } from './navegador';

function conv(id: string, titulo: string, proyecto = ''): Conversacion {
  return { id, titulo, actualizada: 1000, mensajes: 2, respondiendo: false, proyecto };
}

describe('ConversacionesService', () => {
  let get: ReturnType<typeof vi.fn>;
  let post: ReturnType<typeof vi.fn>;
  let ir: ReturnType<typeof vi.fn>;
  let descargar: ReturnType<typeof vi.fn>;

  function crear(): ConversacionesService {
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: { get, post } },
        { provide: NAVEGADOR, useValue: { ir, descargar } },
      ],
    });
    return TestBed.inject(ConversacionesService);
  }

  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
    get = vi.fn();
    post = vi.fn();
    ir = vi.fn();
    descargar = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    sessionStorage.clear();
    localStorage.clear();
  });

  describe('cargar', () => {
    it('pide GET /conversaciones, llena la lista y pasa por cargando', async () => {
      get.mockResolvedValue({ conversaciones: [conv('a', 'Uno'), conv('b', 'Dos')] });
      const s = crear();
      expect(s.cargando()).toBe(false);

      const promesa = s.cargar();
      expect(s.cargando()).toBe(true);
      await promesa;

      expect(get).toHaveBeenCalledWith('/conversaciones');
      expect(s.lista().map((c) => c.id)).toEqual(['a', 'b']);
      expect(s.cargando()).toBe(false);
      expect(s.error()).toBeNull();
    });

    it('si falla pone el error y deja la lista como estaba', async () => {
      const s = crear();
      get.mockResolvedValueOnce({ conversaciones: [conv('a', 'Uno')] });
      await s.cargar();

      get.mockRejectedValueOnce(new Error('Falta la clave de esta sesión.'));
      await expect(s.cargar()).resolves.toBeUndefined();

      expect(s.error()).toBe('Falta la clave de esta sesión.');
      expect(s.lista().map((c) => c.id)).toEqual(['a']);
      expect(s.cargando()).toBe(false);
    });

    it('una respuesta sin campo conversaciones da lista vacía', async () => {
      get.mockResolvedValue({});
      const s = crear();
      await s.cargar();
      expect(s.lista()).toEqual([]);
      expect(s.error()).toBeNull();
    });
  });

  describe('visibles', () => {
    async function conLista(): Promise<ConversacionesService> {
      get.mockResolvedValue({
        conversaciones: [
          conv('a', 'Receta de Pan', 'Cocina'),
          conv('b', 'Función f(x) = (a+b)', 'Mates'),
          conv('c', 'Notas .* varias'),
          conv('d', 'Pan con tomate', 'Cocina'),
        ],
      });
      const s = crear();
      await s.cargar();
      return s;
    }

    it('filtra por título sin distinguir mayúsculas', async () => {
      const s = await conLista();
      s.busqueda.set('pAN');
      expect(s.visibles().map((c) => c.id)).toEqual(['a', 'd']);
    });

    it('trata «(» y «.*» como texto literal, sin lanzar', async () => {
      const s = await conLista();
      s.busqueda.set('(');
      expect(s.visibles().map((c) => c.id)).toEqual(['b']);
      s.busqueda.set('.*');
      expect(s.visibles().map((c) => c.id)).toEqual(['c']);
    });

    it('filtra por proyecto, «Sin proyecto» y todos', async () => {
      const s = await conLista();
      s.proyectoFiltro.set('Cocina');
      expect(s.visibles().map((c) => c.id)).toEqual(['a', 'd']);
      s.proyectoFiltro.set(SIN_PROYECTO);
      expect(s.visibles().map((c) => c.id)).toEqual(['c']);
      s.proyectoFiltro.set('');
      expect(s.visibles().length).toBe(4);
    });

    it('proyectos son únicos y ordenados en español', async () => {
      get.mockResolvedValue({
        conversaciones: [
          conv('a', 'x', 'Zeta'),
          conv('b', 'x', 'Árbol'),
          conv('c', 'x', 'Zeta'),
          conv('d', 'x', 'Beta'),
          conv('e', 'x', ''),
        ],
      });
      const s = crear();
      await s.cargar();
      expect(s.proyectos()).toEqual(['Árbol', 'Beta', 'Zeta']);
    });
  });

  describe('filtro compartido en sessionStorage', () => {
    it('lee sessionStorage["proyecto"] al crearse', () => {
      sessionStorage.setItem('proyecto', 'Cocina');
      const s = crear();
      expect(s.proyectoFiltro()).toBe('Cocina');
    });

    it('tras cargar, un filtro que ya no existe vuelve a «todos»', async () => {
      sessionStorage.setItem('proyecto', 'Fantasma');
      get.mockResolvedValue({ conversaciones: [conv('a', 'Uno', 'Cocina')] });
      const s = crear();
      await s.cargar();
      expect(s.proyectoFiltro()).toBe('');
    });

    it('tras cargar, conserva el centinela «Sin proyecto» si hay sueltas y un proyecto existente', async () => {
      get.mockResolvedValue({ conversaciones: [conv('a', 'Uno', 'Cocina'), conv('b', 'Dos')] });
      sessionStorage.setItem('proyecto', SIN_PROYECTO);
      const s = crear();
      await s.cargar();
      expect(s.proyectoFiltro()).toBe(SIN_PROYECTO);
      s.proyectoFiltro.set('Cocina');
      await s.cargar();
      expect(s.proyectoFiltro()).toBe('Cocina');
    });

    it('tras cargar, «Sin proyecto» sin conversaciones sueltas vuelve a «todos»', async () => {
      get.mockResolvedValue({ conversaciones: [conv('a', 'Uno', 'Cocina')] });
      sessionStorage.setItem('proyecto', SIN_PROYECTO);
      const s = crear();
      await s.cargar();
      expect(s.proyectoFiltro()).toBe('');
    });

    it('elegirFiltro fija el filtro y lo escribe en sessionStorage', () => {
      const s = crear();
      s.elegirFiltro('X');
      expect(s.proyectoFiltro()).toBe('X');
      expect(sessionStorage.getItem('proyecto')).toBe('X');
    });

    it('si sessionStorage lanza, crear, cargar y elegirFiltro no lanzan', async () => {
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
        throw new Error('bloqueado');
      });
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
        throw new Error('bloqueado');
      });
      get.mockResolvedValue({ conversaciones: [conv('a', 'Uno')] });
      const s = crear();
      await expect(s.cargar()).resolves.toBeUndefined();
      expect(() => s.elegirFiltro('X')).not.toThrow();
      expect(s.proyectoFiltro()).toBe('X');
      expect(() => s.abrir('a')).not.toThrow();
    });
  });

  describe('acciones', () => {
    async function conUna(): Promise<ConversacionesService> {
      get.mockResolvedValue({ conversaciones: [conv('a', 'Viejo', 'P0'), conv('b', 'Otra')] });
      const s = crear();
      await s.cargar();
      return s;
    }

    it('renombrar hace POST y usa el título que devuelve el servidor', async () => {
      const s = await conUna();
      post.mockResolvedValue({ titulo: 'Nuevo (recortado)' });
      await s.renombrar('a', 'Nuevo');
      expect(post).toHaveBeenCalledWith('/renombrar-conversacion', { id: 'a', titulo: 'Nuevo' });
      expect(s.lista().find((c) => c.id === 'a')?.titulo).toBe('Nuevo (recortado)');
    });

    it('mover hace POST y usa el proyecto que devuelve el servidor', async () => {
      const s = await conUna();
      post.mockResolvedValue({ proyecto: 'P'.repeat(80) });
      await s.mover('a', 'P'.repeat(120));
      expect(post).toHaveBeenCalledWith('/mover-conversacion', {
        id: 'a',
        proyecto: 'P'.repeat(120),
      });
      expect(s.lista().find((c) => c.id === 'a')?.proyecto).toBe('P'.repeat(80));
    });

    it('borrar hace POST y quita la fila', async () => {
      const s = await conUna();
      post.mockResolvedValue({ ok: true });
      await s.borrar('a');
      expect(post).toHaveBeenCalledWith('/borrar-conversacion', { id: 'a' });
      expect(s.lista().map((c) => c.id)).toEqual(['b']);
    });

    it('si el POST rechaza (409), la lista no cambia y el error se propaga', async () => {
      const s = await conUna();
      post.mockRejectedValue(new Error('Hay una IA respondiendo…'));
      await expect(s.borrar('a')).rejects.toThrow('Hay una IA respondiendo…');
      await expect(s.renombrar('a', 'X')).rejects.toThrow('Hay una IA respondiendo…');
      await expect(s.mover('a', 'X')).rejects.toThrow('Hay una IA respondiendo…');
      await expect(s.exportar('a', 'md')).rejects.toThrow('Hay una IA respondiendo…');
      expect(s.lista().map((c) => [c.id, c.titulo, c.proyecto])).toEqual([
        ['a', 'Viejo', 'P0'],
        ['b', 'Otra', ''],
      ]);
    });

    it('exportar md hace POST y descarga como text/markdown', async () => {
      const s = await conUna();
      post.mockResolvedValue({ nombre: 'viejo.md', contenido: '# Viejo' });
      await s.exportar('a', 'md');
      expect(post).toHaveBeenCalledWith('/exportar-conversacion', { id: 'a', formato: 'md' });
      expect(descargar).toHaveBeenCalledWith('viejo.md', '# Viejo', 'text/markdown');
    });

    it('exportar json descarga como application/json', async () => {
      const s = await conUna();
      post.mockResolvedValue({ nombre: 'viejo.json', contenido: '{}' });
      await s.exportar('a', 'json');
      expect(descargar).toHaveBeenCalledWith('viejo.json', '{}', 'application/json');
    });

    it('abrir guarda sessionStorage["conv"] y navega a «/?chat=1» (sin ?chat=1 el chat viejo puede mandar al instalador)', async () => {
      const s = await conUna();
      s.abrir('a');
      expect(sessionStorage.getItem('conv')).toBe('a');
      expect(ir).toHaveBeenCalledWith('/?chat=1');
    });
  });

  describe('filtro que se queda sin opción tras una acción', () => {
    async function conProyectos(): Promise<ConversacionesService> {
      get.mockResolvedValue({
        conversaciones: [
          conv('a', 'Uno', 'Cocina'),
          conv('b', 'Dos', 'Mates'),
          conv('c', 'Tres'),
        ],
      });
      const s = crear();
      await s.cargar();
      return s;
    }

    it('mover la última conversación del proyecto filtrado vuelve a «Todos» y lo persiste', async () => {
      const s = await conProyectos();
      s.elegirFiltro('Cocina');
      post.mockResolvedValue({ proyecto: 'Mates' });
      await s.mover('a', 'Mates');
      expect(s.proyectoFiltro()).toBe('');
      expect(sessionStorage.getItem('proyecto')).toBe('');
      expect(s.visibles().length).toBe(3);
    });

    it('borrar la última conversación del proyecto filtrado vuelve a «Todos»', async () => {
      const s = await conProyectos();
      s.elegirFiltro('Cocina');
      post.mockResolvedValue({});
      await s.borrar('a');
      expect(s.proyectoFiltro()).toBe('');
      expect(sessionStorage.getItem('proyecto')).toBe('');
    });

    it('mover o borrar con más conversaciones en el proyecto conserva el filtro', async () => {
      get.mockResolvedValue({
        conversaciones: [conv('a', 'Uno', 'Cocina'), conv('b', 'Dos', 'Cocina')],
      });
      const s = crear();
      await s.cargar();
      s.elegirFiltro('Cocina');
      post.mockResolvedValue({});
      await s.borrar('a');
      expect(s.proyectoFiltro()).toBe('Cocina');
    });

    it('mover la última conversación suelta con el filtro «Sin proyecto» vuelve a «Todos»', async () => {
      const s = await conProyectos();
      s.elegirFiltro(SIN_PROYECTO);
      post.mockResolvedValue({ proyecto: 'Mates' });
      await s.mover('c', 'Mates');
      expect(s.proyectoFiltro()).toBe('');
      expect(sessionStorage.getItem('proyecto')).toBe('');
    });

    it('borrar la última conversación suelta con el filtro «Sin proyecto» vuelve a «Todos»', async () => {
      const s = await conProyectos();
      s.elegirFiltro(SIN_PROYECTO);
      post.mockResolvedValue({});
      await s.borrar('c');
      expect(s.proyectoFiltro()).toBe('');
    });

    it('renombrar nunca toca el filtro', async () => {
      const s = await conProyectos();
      s.elegirFiltro('Cocina');
      post.mockResolvedValue({ titulo: 'Nuevo' });
      await s.renombrar('a', 'Nuevo');
      expect(s.proyectoFiltro()).toBe('Cocina');
    });
  });
  describe('aviso para lectores de pantalla', () => {
    async function cargada(): Promise<ConversacionesService> {
      get.mockResolvedValue({
        conversaciones: [conv('a', 'Plan de viaje'), conv('b', 'Receta', 'Cocina')],
      });
      const s = crear();
      await s.cargar();
      return s;
    }

    it('empieza vacío', async () => {
      expect((await cargada()).aviso()).toBe('');
    });

    it('renombrar anuncia el nuevo título', async () => {
      const s = await cargada();
      post.mockResolvedValue({ titulo: 'Viaje a Lima' });
      await s.renombrar('a', 'Viaje a Lima');
      expect(s.aviso()).toBe('Conversación renombrada a «Viaje a Lima».');
    });

    it('mover anuncia el proyecto de destino', async () => {
      const s = await cargada();
      post.mockResolvedValue({ proyecto: 'Cocina' });
      await s.mover('a', 'Cocina');
      expect(s.aviso()).toBe('«Plan de viaje» movida a «Cocina».');
    });

    it('mover a «Sin proyecto» lo dice con ese nombre', async () => {
      const s = await cargada();
      post.mockResolvedValue({ proyecto: '' });
      await s.mover('b', '');
      expect(s.aviso()).toBe('«Receta» movida a «Sin proyecto».');
    });

    it('exportar anuncia el nombre del archivo descargado', async () => {
      const s = await cargada();
      post.mockResolvedValue({ nombre: 'plan.md', contenido: '# x' });
      await s.exportar('a', 'md');
      expect(s.aviso()).toBe('Exportada como «plan.md».');
    });

    it('borrar anuncia el título aunque la fila ya no esté', async () => {
      const s = await cargada();
      post.mockResolvedValue({});
      await s.borrar('a');
      expect(s.aviso()).toBe('«Plan de viaje» borrada.');
    });

    it('una acción fallida no anuncia nada', async () => {
      const s = await cargada();
      post.mockRejectedValue(new Error('Hay una IA respondiendo…'));
      await expect(s.borrar('a')).rejects.toThrow();
      expect(s.aviso()).toBe('');
    });
  });

  describe('nueva conversación y proyectos fijados', () => {
    it('nueva() limpia sessionStorage["conv"] y navega a /?chat=1', () => {
      sessionStorage.setItem('conv', 'vieja');
      const s = crear();
      s.nueva();
      expect(sessionStorage.getItem('conv')).toBeNull();
      expect(ir).toHaveBeenCalledWith('/?chat=1');
    });

    it('sin preferencia guardada fija automáticamente hasta los 5 primeros proyectos', async () => {
      get.mockResolvedValue({
        conversaciones: [
          conv('1', 'a', 'P1'),
          conv('2', 'b', 'P2'),
          conv('3', 'c', 'P3'),
          conv('4', 'd', 'P4'),
          conv('5', 'e', 'P5'),
          conv('6', 'f', 'P6'),
        ],
      });
      const s = crear();
      await s.cargar();
      expect(s.proyectosFijados()).toEqual(['P1', 'P2', 'P3', 'P4', 'P5']);
    });

    it('alternarFijado desfija, vuelve a fijar, persiste en localStorage y anuncia', async () => {
      get.mockResolvedValue({
        conversaciones: [conv('1', 'a', 'Alfa'), conv('2', 'b', 'Beta')],
      });
      const s = crear();
      await s.cargar();

      s.alternarFijado('Alfa');
      expect(s.proyectosFijados()).toEqual(['Beta']);
      expect(JSON.parse(localStorage.getItem('parley.proyectos_fijados')!)).toEqual(['Beta']);
      expect(s.aviso()).toBe('Proyecto «Alfa» quitado de fijados.');

      s.alternarFijado('Alfa');
      expect(s.proyectosFijados()).toEqual(['Beta', 'Alfa']);
      expect(s.aviso()).toBe('Proyecto «Alfa» fijado.');
    });

    it('filtra fijados guardados que ya no existen en la lista', async () => {
      localStorage.setItem('parley.proyectos_fijados', JSON.stringify(['Fantasma', 'Beta']));
      get.mockResolvedValue({
        conversaciones: [conv('1', 'a', 'Alfa'), conv('2', 'b', 'Beta')],
      });
      const s = crear();
      await s.cargar();
      expect(s.proyectosFijados()).toEqual(['Beta']);
      expect(s.proyectosResumen().map((p) => [p.nombre, p.fijado, p.conversaciones.length])).toEqual([
        ['Alfa', false, 1],
        ['Beta', true, 1],
      ]);
    });
  });
});
