"""Combinar conserva fuentes y adjuntos."""
import json
from unittest import mock
from test_servidor import Base, servidor

class Combinar(Base):
    def test_copia_independiente_en_orden(self):
        h = self.propias()
        a, b = self.nueva(h, "uno"), self.nueva(h, "dos")
        servidor.conversaciones[a]["mensajes"][0]["archivos"] = ["adjunto.txt"]
        estado, cuerpo, _ = self.pedir("POST", "/combinar-conversaciones", {"ids": [b, a]}, h)
        self.assertEqual(estado, 200)
        id_ = json.loads(cuerpo)["conv"]
        mensajes = servidor.leer_conversacion(id_)["mensajes"]
        self.assertEqual([m["texto"] for m in mensajes if m["autor"] == "Tú"], ["dos", "uno"])
        self.assertEqual(mensajes[-1]["archivos"], ["adjunto.txt"])
        servidor.conversaciones[id_]["mensajes"][-1]["archivos"].clear()
        self.assertEqual(servidor.conversaciones[a]["mensajes"][0]["archivos"], ["adjunto.txt"])
        self.assertEqual(self.mensajes(a), [("Tú", "uno")])

    def test_validacion(self):
        h = self.propias()
        a = self.nueva(h, "uno")
        for ids in (None, [], [a], [a, a], [a, {}], [a, "../foo"]):
            self.assertEqual(self.pedir("POST", "/combinar-conversaciones", {"ids": ids}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/combinar-conversaciones", {"ids": [a, "9999999999999"]}, h)[0], 404)

    def test_disco_lleno_sin_chat_fantasma(self):
        h = self.propias()
        ids = [self.nueva(h, "uno"), self.nueva(h, "dos")]
        antes = set(servidor.conversaciones)
        with mock.patch.object(servidor, "_escribir_privado_atomico", side_effect=OSError("lleno")):
            self.assertEqual(self.pedir("POST", "/combinar-conversaciones", {"ids": ids}, h)[0], 500)
        self.assertEqual(set(servidor.conversaciones), antes)

    def test_ronda_activa(self):
        h = self.propias()
        ids = [self.nueva(h, "uno"), self.nueva(h, "dos")]
        with mock.patch.object(servidor, "ronda_de", return_value=mock.Mock(terminada=False)):
            self.assertEqual(self.pedir("POST", "/combinar-conversaciones", {"ids": ids}, h)[0], 409)
