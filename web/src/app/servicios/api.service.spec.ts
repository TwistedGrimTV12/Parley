import { TestBed } from '@angular/core/testing';
import { ApiService } from './api.service';

function respuesta(status: number, cuerpo: unknown, jsonValido = true): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: jsonValido ? async () => cuerpo : async () => Promise.reject(new SyntaxError('no es JSON')),
  } as unknown as Response;
}

describe('ApiService', () => {
  let meta: HTMLMetaElement | null;
  let fetchFalso: ReturnType<typeof vi.fn>;
  let api: ApiService;

  beforeEach(() => {
    meta = document.createElement('meta');
    meta.name = 'chat-token';
    meta.content = 'tok';
    document.head.appendChild(meta);
    fetchFalso = vi.fn();
    vi.stubGlobal('fetch', fetchFalso);
    api = TestBed.inject(ApiService);
  });

  afterEach(() => {
    meta?.remove();
    meta = null;
    vi.unstubAllGlobals();
  });

  it('get llama fetch con el token y sin caché y devuelve el JSON', async () => {
    fetchFalso.mockResolvedValue(respuesta(200, { hola: 'mundo' }));

    const datos = await api.get<{ hola: string }>('/conversaciones');

    expect(fetchFalso).toHaveBeenCalledWith('/conversaciones', {
      headers: { 'X-Chat-Token': 'tok' },
      cache: 'no-store',
    });
    expect(datos).toEqual({ hola: 'mundo' });
  });

  it('post manda JSON con token, sin caché y el cuerpo serializado', async () => {
    fetchFalso.mockResolvedValue(respuesta(200, { ok: true }));
    const cuerpo = { id: 'a', titulo: 'Nuevo' };

    const datos = await api.post<{ ok: boolean }>('/renombrar-conversacion', cuerpo);

    expect(fetchFalso).toHaveBeenCalledWith('/renombrar-conversacion', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Chat-Token': 'tok' },
      cache: 'no-store',
      body: JSON.stringify(cuerpo),
    });
    expect(datos).toEqual({ ok: true });
  });

  it('un 409 rechaza con el mensaje que manda el servidor', async () => {
    fetchFalso.mockResolvedValue(respuesta(409, { error: 'Hay una IA respondiendo…' }));

    await expect(api.post('/borrar-conversacion', { id: 'a' })).rejects.toThrow(
      'Hay una IA respondiendo…',
    );
  });

  it('un 403 sugiere recargar la página aunque el servidor diga otra cosa', async () => {
    fetchFalso.mockResolvedValue(respuesta(403, { error: 'Solo desde la página del chat.' }));

    await expect(api.post('/borrar-conversacion', { id: 'a' })).rejects.toThrow(
      /Recarga la página/,
    );
  });

  it('un 403 sin cuerpo JSON también sugiere recargar', async () => {
    fetchFalso.mockResolvedValue(respuesta(403, null, false));

    await expect(api.get('/conversaciones')).rejects.toThrow(/Recarga la página/);
  });

  it('un 500 con cuerpo no JSON rechaza con «Error 500»', async () => {
    fetchFalso.mockResolvedValue(respuesta(500, null, false));

    await expect(api.get('/conversaciones')).rejects.toThrow('Error 500');
  });

  it('sin <meta> manda el token vacío y no revienta', async () => {
    meta?.remove();
    meta = null;
    fetchFalso.mockResolvedValue(respuesta(200, {}));

    await api.get('/conversaciones');

    expect(fetchFalso).toHaveBeenCalledWith('/conversaciones', {
      headers: { 'X-Chat-Token': '' },
      cache: 'no-store',
    });
  });
});
