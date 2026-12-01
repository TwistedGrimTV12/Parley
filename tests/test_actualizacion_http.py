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
