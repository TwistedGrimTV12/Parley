"""Regresiones de persistencia y adjuntos; HTTP local e IAs falsas."""
import json
from unittest import mock
from test_servidor import Base, servidor


class GuardadoYAdjuntos(Base):
    def test_error_de_disco_no_confirma_ni_duplica_mensaje(self):
        h = self.propias()
        id_ = self.nueva(h, "primero")
        with mock.patch.object(servidor, "_escribir_privado_atomico", side_effect=OSError("disco lleno")):
            estado, cuerpo, _ = self.pedir("POST", "/mensaje", {"conv": id_, "texto": "segundo"}, h)
        self.assertEqual(estado, 500)
        self.assertIn("guardar", cuerpo.decode())
        self.assertEqual(len(servidor.conversaciones[id_]["mensajes"]), 1)
        self.nueva(h, "segundo", id_)
        self.assertEqual(self.mensajes(id_), [("Tú", "primero"), ("Tú", "segundo")])

    def test_error_de_disco_no_cambia_nombre_ni_proyecto(self):
        h = self.propias()
        id_ = self.nueva(h, "primero")
        for ruta, campo, valor in [("/renombrar-conversacion", "titulo", "Otro"),
                                   ("/mover-conversacion", "proyecto", "Otro")]:
            antes = dict(servidor.conversaciones[id_])
            with mock.patch.object(servidor, "_escribir_privado_atomico", side_effect=OSError("disco lleno")):
                estado, _, _ = self.pedir("POST", ruta, {"id": id_, campo: valor}, h)
            self.assertEqual(estado, 500)
            self.assertEqual(servidor.conversaciones[id_], antes)

    def test_respuesta_ia_con_error_de_disco_avisa_y_conserva_texto_en_memoria(self):
        h = self.propias()
        id_ = self.nueva(h, "hola")
        with mock.patch.object(servidor, "_escribir_privado_atomico", side_effect=OSError("disco lleno")):
            estado, cuerpo, _ = self.responder(h, id_, "claude")
        self.assertEqual(estado, 200)
        eventos = [json.loads(linea) for linea in cuerpo.splitlines()]
        self.assertEqual(eventos[-1]["t"], "error")
        self.assertIn("guardar", eventos[-1]["v"])
        self.assertEqual(servidor.conversaciones[id_]["mensajes"][-1]["texto"], "hola")
        self.assertEqual(len(servidor.leer_conversacion(id_)["mensajes"]), 1)

    def test_subidas_con_mismo_nombre_y_milisegundo_conservan_ambos_archivos(self):
        h = self.propias(**{"Content-Type": "application/octet-stream"})
        nombres = []
        with mock.patch.object(servidor.time, "time", return_value=1234567890):
            for contenido in (b"primero", b"segundo"):
                estado, cuerpo, _ = self.pedir("POST", "/subir?nombre=datos.txt", crudo=contenido, cabeceras=h)
                self.assertEqual(estado, 200)
                nombres.append(json.loads(cuerpo)["nombre"])
        self.assertNotEqual(*nombres)
        self.assertTrue(all(n.split("_", 1)[0].isdigit() for n in nombres))
        self.assertEqual([(servidor.ADJUNTOS / n).read_bytes() for n in nombres], [b"primero", b"segundo"])

    def test_mensaje_no_acepta_adjuntos_enlazados_fuera(self):
        h = self.propias()
        servidor.ADJUNTOS.mkdir(parents=True, exist_ok=True)
        externo = servidor.TRABAJO / "externo.txt"
        externo.write_text("privado")
        enlace = servidor.ADJUNTOS / "enlace-externo.txt"
        enlace.symlink_to(externo)
        self.addCleanup(enlace.unlink)
        estado, cuerpo, _ = self.pedir("POST", "/mensaje", {"texto": "hola", "imagenes": [enlace.name],
                                                            "archivos": [enlace.name]}, h)
        self.assertEqual(estado, 200)
        m = servidor.conversaciones[json.loads(cuerpo)["conv"]]["mensajes"][0]
        self.assertEqual(m["imagenes"], [])
        self.assertEqual(m["archivos"], [])

    def test_reintento_fallido_conserva_error_y_no_deja_ronda_bloqueada(self):
        h = self.propias()
        id_ = self.nueva(h, "hola")
        conv = servidor.conversaciones[id_]
        fallo = {"autor": "Claude", "texto": "⚠️ Falló"}
        conv["mensajes"].append(fallo)
        servidor.guardar(conv)
        with mock.patch.object(servidor, "_escribir_privado_atomico", side_effect=OSError("disco lleno")):
            estado, _, _ = self.pedir("POST", "/ronda", {"conv": id_, "ias": ["claude"], "reintentar": True}, h)
        self.assertEqual(estado, 500)
        self.assertIs(conv["mensajes"][-1], fallo)
        self.assertTrue(servidor.ronda_de(id_).terminada)
        self.assertEqual(servidor.leer_conversacion(id_)["mensajes"][-1], fallo)

    def test_ronda_avisa_y_termina_si_no_puede_guardar_respuesta(self):
        h = self.propias()
        id_ = self.nueva(h, "hola")
        ronda = servidor.Ronda(id_, ["claude"])
        with mock.patch.object(servidor, "_escribir_privado_atomico", side_effect=OSError("disco lleno")):
            servidor.ejecutar_ronda(ronda, servidor.conversaciones[id_])
        self.assertTrue(ronda.terminada)
        self.assertEqual(ronda.motivo, "error")
        self.assertTrue(any(e["t"] == "error" and "guardar" in e["v"] for e in ronda.eventos))
