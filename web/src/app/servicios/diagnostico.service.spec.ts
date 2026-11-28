import { TestBed } from '@angular/core/testing';
import { ApiService } from './api.service';
import { DiagnosticoService } from './diagnostico.service';

describe('DiagnosticoService', () => {
  let get: ReturnType<typeof vi.fn>;
  let servicio: DiagnosticoService;

  beforeEach(() => {
    get = vi.fn().mockResolvedValue({ comprobaciones: [] });
    TestBed.configureTestingModule({
      providers: [{ provide: ApiService, useValue: { get } }],
    });
    servicio = TestBed.inject(DiagnosticoService);
  });

  it('obtener() pide /diagnostico', async () => {
    await servicio.obtener();
    expect(get).toHaveBeenCalledWith('/diagnostico');
  });

  it('obtener(true) pide /diagnostico?refrescar=1', async () => {
    await servicio.obtener(true);
    expect(get).toHaveBeenCalledWith('/diagnostico?refrescar=1');
  });
});
