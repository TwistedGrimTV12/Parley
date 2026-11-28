"""Regresiones de permisos y del cierre; nunca envían señales reales."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_servidor import Base, servidor


class CierreSeguro(unittest.TestCase):
    def test_ambas_rutas_rechazan_pid_peligroso(self):
        for pid in (mock.MagicMock(), None, True, 0, 1, -1, os.getpgrp(), os.getpid()):
            for cierre in ('individual', 'todos'):
                with self.subTest(pid=repr(pid), cierre=cierre):
                    proc = mock.Mock(pid=pid)
                    proc.poll.return_value = None
                    with mock.patch.object(servidor.os, 'killpg') as killpg, \
                         mock.patch.object(servidor.threading, 'Timer'), \
                         mock.patch.object(servidor, 'en_marcha', {'x': {'proc': proc}}):
                        if cierre == 'individual':
                            servidor.matar(proc)
                        else:
                            servidor.parar_todas_las_ias()
                        killpg.assert_not_called()

    def test_pid_valido_conserva_parada_y_escalado(self):
        proc = mock.Mock(pid=max(os.getpid(), os.getpgrp()) + 10000)
        proc.poll.return_value = None
        with mock.patch.object(servidor.os, 'killpg') as killpg, \
             mock.patch.object(servidor.threading, 'Timer') as timer:
            servidor.matar(proc)
            killpg.assert_called_once_with(proc.pid, servidor.signal.SIGTERM)
            timer.call_args.args[1]()
            self.assertEqual(killpg.call_args.args, (proc.pid, servidor.signal.SIGKILL))


class PermisosEnMemoria(Base):
    def test_gemini_arranca_en_plan(self):
        config = servidor.leer_config()
        self.assertFalse(config['gemini_puede_editar'])
        with mock.patch.object(servidor, 'correr', return_value=None) as correr:
            servidor.responder_gemini(config, lambda _: None, [])
        args = correr.call_args.args[0]
        self.assertEqual(args[args.index('--mode') + 1], 'plan')

    def test_archivo_no_eleva_permisos_ni_reactiva_un_permiso_revocado(self):
        permisos = {k: False for k in ('sin_permisos', 'acceso_pc',
                    'gemini_puede_editar', 'claude_puede_editar', 'codex_puede_editar')}
        servidor.guardar_config(permisos)
        servidor.ARCHIVO_CONFIG.write_text(json.dumps({k: True for k in permisos}))
        config = servidor.leer_config()
        self.assertEqual({k: config[k] for k in permisos}, permisos)

    def test_config_api_actualiza_sesion_sin_persistir_permisos(self):
        status, cuerpo, _ = self.pedir('POST', '/config',
                                      {'gemini_puede_editar': True, 'gemini_modelo': 'modelo'}, self.propias())
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(cuerpo)['gemini_puede_editar'])
        self.assertTrue(servidor.leer_config()['gemini_puede_editar'])
        disco = json.loads(servidor.ARCHIVO_CONFIG.read_text())
        self.assertNotIn('gemini_puede_editar', disco)
        self.assertEqual(disco['gemini_modelo'], 'modelo')

    def test_json_no_objeto_no_tumba_estado(self):
        for contenido in ('null', '[]', '42', '"texto"'):
            with self.subTest(contenido=contenido):
                servidor.ARCHIVO_CONFIG.write_text(contenido)
                self.assertFalse(servidor.leer_config()['sin_permisos'])

    def test_config_antigua_no_activa_permisos_amplios_al_arrancar(self):
        servidor.ARCHIVO_CONFIG.write_text(json.dumps({
            'gemini_puede_editar': True, 'sin_permisos': True, 'acceso_pc': True}))
        config = servidor.leer_config()
        for clave in ('gemini_puede_editar', 'sin_permisos', 'acceso_pc'):
            self.assertFalse(config[clave])

    def test_fallo_de_escritura_no_concede_permiso(self):
        with mock.patch.object(Path, 'replace', side_effect=OSError('fallo simulado')):
            with self.assertRaises(OSError):
                servidor.guardar_config({'sin_permisos': True})
        self.assertFalse(servidor.leer_config()['sin_permisos'])


if __name__ == '__main__':
    unittest.main()
