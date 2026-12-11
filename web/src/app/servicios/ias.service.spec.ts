import { TestBed } from '@angular/core/testing';
import { ApiService } from './api.service';
import { colorCssDeIa, IasService, inicialDeIa } from './ias.service';

describe('colorCssDeIa e inicialDeIa', () => {
  it('usa el token --ia-cN cuando el color es válido y rota por índice si falta', () => {
    expect(colorCssDeIa('c6')).toBe('var(--ia-c6)');
    expect(colorCssDeIa('c10')).toBe('var(--ia-c10)');
    expect(colorCssDeIa(null, 0)).toBe('var(--ia-c1)');
    expect(colorCssDeIa('invalido', 11)).toBe('var(--ia-c2)');
  });

  it('toma la inicial explícita o el primer carácter legible del nombre', () => {
    expect(inicialDeIa('Codex', 'X')).toBe('X');
    expect(inicialDeIa('Ollama local')).toBe('O');
    expect(inicialDeIa('  «mi-cli»')).toBe('M');
    expect(inicialDeIa('')).toBe('I');
  });
});

describe('IasService', () => {
  let api: { get: ReturnType<typeof vi.fn>; post: ReturnType<typeof vi.fn> };
  let servicio: IasService;

  beforeEach(() => {
    api = { get: vi.fn(), post: vi.fn() };
    TestBed.configureTestingModule({ providers: [{ provide: ApiService, useValue: api }] });
    servicio = TestBed.inject(IasService);
  });

  it('consulta y muta el registro de IAs mediante /ias/*', async () => {
    api.get.mockResolvedValue({ ias: [], max_personalizadas: 10, colores: ['c1'] });
    api.post.mockResolvedValue({ ok: true, ias: [] });

    await servicio.listar();
    expect(api.get).toHaveBeenCalledWith('/ias');

    await servicio.agregar({ nombre: 'Ollama', comando: 'ollama run qwen3', entrada: 'stdin', plan: 'gratuita' });
    expect(api.post).toHaveBeenCalledWith('/ias/agregar', {
      nombre: 'Ollama',
      comando: 'ollama run qwen3',
      entrada: 'stdin',
      plan: 'gratuita',
    });

    await servicio.editar({ id: 'p-ollama', nombre: 'Ollama 3' });
    expect(api.post).toHaveBeenCalledWith('/ias/editar', { id: 'p-ollama', nombre: 'Ollama 3' });

    await servicio.activar('p-ollama', false);
    expect(api.post).toHaveBeenCalledWith('/ias/activar', { id: 'p-ollama', activa: false });

    await servicio.quitar('p-ollama');
    expect(api.post).toHaveBeenCalledWith('/ias/quitar', { id: 'p-ollama' });

    await servicio.probar('mi-ia {prompt}', 'argumento');
    expect(api.post).toHaveBeenCalledWith('/ias/probar', { comando: 'mi-ia {prompt}', entrada: 'argumento' });
  });
});
