import unittest
import json
from unittest import mock
from test_servidor import Base, servidor
import actualizador as a


class ActualizacionHTTP(Base):
    def test_rechazo_no_reinicia(self):
        with mock.patch.object(a, 'actualizar', side_effect=a.ErrorActualizacion('Firma inválida')), mock.patch.object(servidor, 'reiniciar_servidor') as reiniciar:
            estado, cuerpo, _ = self.pedir('POST', '/actualizar', {}, self.propias())
            self.assertEqual(estado, 502, cuerpo)
            reiniciar.assert_not_called()

    def test_actualizacion_concurrente_devuelve_409(self):
        import threading
        en_curso = threading.Event()
        soltar = threading.Event()
        llamadas = []

        def actualizar_lento():
            llamadas.append(1)
            en_curso.set()
            soltar.wait(timeout=5)
            raise a.ErrorActualizacion('Abortada')

        resultado_1 = []
        with mock.patch.object(a, 'actualizar', side_effect=actualizar_lento), \
             mock.patch.object(servidor, 'reiniciar_servidor') as reiniciar:
            hilo = threading.Thread(target=lambda: resultado_1.append(self.pedir('POST', '/actualizar', {}, self.propias())))
            hilo.start()
            self.assertTrue(en_curso.wait(timeout=5))
            estado_2, cuerpo_2, _ = self.pedir('POST', '/actualizar', {}, self.propias())
            soltar.set()
            hilo.join(timeout=5)
            self.assertEqual(estado_2, 409, cuerpo_2)
            self.assertEqual(resultado_1[0][0], 502)
            self.assertEqual(len(llamadas), 1)
            reiniciar.assert_not_called()
            # Tras fallar, el candado queda libre para un reintento.
            self.assertFalse(servidor._candado_actualizar.locked())

    def test_error_version_no_repite_lectura(self):
        with mock.patch.object(a, 'version_actual', side_effect=a.ErrorActualizacion('VERSION ilegible')) as leer:
            estado, cuerpo, _ = self.pedir('GET', '/actualizacion', cabeceras=self.propias())
            self.assertEqual(estado, 200)
            self.assertEqual(json.loads(cuerpo)['actual'], 'desconocida')
            self.assertEqual(leer.call_count, 1)

    def test_error_red_conserva_version(self):
        with mock.patch.object(a, 'version_actual', return_value='1.2.3') as leer, mock.patch.object(a, 'ultimo_release', side_effect=a.ErrorActualizacion('Sin red')):
            estado, cuerpo, _ = self.pedir('GET', '/actualizacion', cabeceras=self.propias())
            self.assertEqual(estado, 200)
            self.assertEqual(json.loads(cuerpo)['actual'], '1.2.3')
            self.assertEqual(leer.call_count, 1)


class ReinicioServidor(unittest.TestCase):
    def test_windows_relanza_hijo_y_sale_sin_execv(self):
        import tempfile, pathlib
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        estado_tmp = pathlib.Path(tmp.name) / 'estado'
        with mock.patch.object(servidor, 'ESTADO', estado_tmp), \
             mock.patch.object(servidor, 'parar_todas_las_ias'), \
             mock.patch.object(servidor.procesos, 'es_windows', return_value=True), \
             mock.patch.object(servidor.os, 'execv') as execv, \
             mock.patch.object(servidor.os, '_exit') as salir, \
             mock.patch.object(servidor.subprocess, 'Popen') as popen:
            servidor.reiniciar_servidor()
        execv.assert_not_called()
        popen.assert_called_once()
        self.assertEqual(popen.call_args.kwargs['env']['PARLEY_REINICIO'], '1')
        self.assertEqual(popen.call_args.kwargs['stderr'], servidor.subprocess.STDOUT)
        self.assertNotEqual(popen.call_args.kwargs['stdout'], servidor.subprocess.DEVNULL)
        self.assertTrue((estado_tmp / 'servidor.log').exists())
        salir.assert_called_once_with(0)

    def test_posix_usa_execv(self):
        with mock.patch.object(servidor, 'parar_todas_las_ias'), \
             mock.patch.object(servidor.procesos, 'es_windows', return_value=False), \
             mock.patch.object(servidor.os, 'execv') as execv, \
             mock.patch.object(servidor.subprocess, 'Popen') as popen:
            servidor.reiniciar_servidor()
        execv.assert_called_once()
        popen.assert_not_called()

    def test_abrir_reintenta_hasta_liberar_el_puerto(self):
        intentos = [OSError('ocupado'), OSError('ocupado'), 'ok']
        with mock.patch.object(servidor, 'ThreadingHTTPServer', side_effect=intentos), \
             mock.patch.object(servidor.time, 'sleep'):
            self.assertEqual(servidor.abrir_servidor_http(5.0), 'ok')

    def test_abrir_sin_reintentos_falla_al_instante(self):
        with mock.patch.object(servidor, 'ThreadingHTTPServer', side_effect=OSError('ocupado')):
            with self.assertRaises(OSError):
                servidor.abrir_servidor_http(0.0)

    def test_windows_sin_log_cae_a_devnull(self):
        import tempfile, pathlib
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(servidor, 'ESTADO', pathlib.Path(tmp.name) / 'estado'), \
             mock.patch.object(servidor, 'parar_todas_las_ias'), \
             mock.patch.object(servidor.procesos, 'es_windows', return_value=True), \
             mock.patch('builtins.open', side_effect=OSError('sin permiso')), \
             mock.patch.object(servidor.os, '_exit'), \
             mock.patch.object(servidor.subprocess, 'Popen') as popen:
            servidor.reiniciar_servidor()
        self.assertEqual(popen.call_args.kwargs['stdout'], servidor.subprocess.DEVNULL)
        self.assertEqual(popen.call_args.kwargs['stderr'], servidor.subprocess.DEVNULL)
