"""La cola de turnos vive en el servidor: /ronda arranca, /ronda/eventos se puede cortar y reenganchar."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import servidor  # noqa: E402
from test_servidor import Base, TMP, programa_falso  # noqa: E402


class Rondas(Base):
    def eventos(self, h, conv, desde=0):
        estado, cuerpo, _ = self.pedir("GET", f"/ronda/eventos?conv={conv}&desde={desde}", None, h)
        self.assertEqual(estado, 200, cuerpo)
        return [json.loads(l) for l in cuerpo.decode().splitlines() if l.strip()]

    def test_sin_clave_no_hay_ronda(self):
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"]})[0], 403)
        self.assertEqual(self.pedir("GET", "/ronda/eventos?conv=x")[0], 403)

    def test_ias_no_validas(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        for ias in ([], "claude", ["pepe"], ["claude"] * 7):
            self.assertEqual(self.pedir("POST", "/ronda", {"ias": ias, "conv": conv}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"]}, h)[0], 400)

    def test_ronda_completa_en_orden_y_guarda_todo(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)[0], 200)
        ev = self.eventos(h, conv)
        self.assertEqual([e["ia"] for e in ev if e["t"] == "turno"], ["claude", "gemini"])
        self.assertEqual(ev[-1], {"t": "ronda_fin", "motivo": "fin"})
        self.assertEqual([a for a, _ in self.mensajes(conv)], ["Tú", "Claude", "Gemini"])

    def test_se_puede_reenganchar_desde_un_indice(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude"], "conv": conv}, h)
        todo = self.eventos(h, conv)
        resto = self.eventos(h, conv, desde=2)
        self.assertEqual(resto, todo[2:])

    def test_una_pregunta_detiene_la_ronda(self):
        servidor.CLAUDE = programa_falso(
            "claude-pregunta", "cat > /dev/null\n" + "echo '{\"type\":\"result\",\"result\":\"❓ ¿Cuál?\"}'\n")
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)
        ev = self.eventos(h, conv)
        self.assertEqual(ev[-1]["motivo"], "pregunta")
        self.assertEqual([e["ia"] for e in ev if e["t"] == "turno"], ["claude"])
        self.assertEqual([a for a, _ in self.mensajes(conv)], ["Tú", "Claude"])

    def test_no_se_lanzan_dos_rondas_a_la_vez(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["gemini"], "conv": conv}, h)   # agy falso tarda 1,5 s
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"], "conv": conv}, h)[0], 409)
        self.eventos(h, conv)

    def test_parar_corta_el_turno_y_cancela_los_siguientes(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["gemini", "claude"], "conv": conv}, h)
        time.sleep(0.4)
        self.assertTrue(json.loads(self.pedir("POST", "/parar", {"conv": conv}, h)[1])["parado"])
        ev = self.eventos(h, conv)
        self.assertEqual(ev[-1]["motivo"], "parada")
        self.assertEqual([e["ia"] for e in ev if e["t"] == "turno"], ["gemini"])
        self.assertIn("Detenido", self.mensajes(conv)[-1][1])

    def test_reanudar_informa_de_la_ronda(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["gemini"], "conv": conv}, h)
        time.sleep(0.4)
        r = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])["ronda"]
        self.assertTrue(r["activa"])
        self.eventos(h, conv)
        r = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])["ronda"]
        self.assertFalse(r["activa"])
        self.assertEqual(r["motivo"], "fin")

    def test_ronda_inexistente_da_json_404_no_corta_el_socket(self):
        h = self.propias()
        estado, cuerpo, _ = self.pedir("GET", "/ronda/eventos?conv=nada", None, h)
        self.assertEqual(estado, 404)
        self.assertIn("error", json.loads(cuerpo))
        self.assertEqual(self.pedir("GET", "/ronda/eventos?conv=x&desde=abc", None, h)[0], 400)

    def test_tiempo_por_ia_en_fin_y_en_reanudar(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)
        fines = [e for e in self.eventos(h, conv) if e["t"] == "fin"]
        self.assertTrue(all(e["segundos"] >= 0 for e in fines))
        self.assertEqual(set(fines[-1]["tiempos"]), {"Claude", "Gemini"})
        r = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])
        self.assertEqual(r["tiempos"], fines[-1]["tiempos"])
        self.assertGreaterEqual(r["tiempos"]["Gemini"], 1.0)   # el agy falso tarda 1,5 s

    def test_reanudar_tras_guardar_no_repite_el_turno(self):
        """Con el mensaje ya en el historial, `desde` tiene que apuntar después de él (sin duplicar burbuja)."""
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)
        self.eventos(h, conv)
        r = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])
        ev = self.eventos(h, conv)
        self.assertEqual(ev[r["ronda"]["desde"]:][-1]["t"], "ronda_fin")
        self.assertNotIn("texto", [e["t"] for e in ev[r["ronda"]["desde"]:]])


if __name__ == "__main__":
    unittest.main()
