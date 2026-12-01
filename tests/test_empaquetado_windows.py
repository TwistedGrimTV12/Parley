"""Pruebas del empaquetado de Windows (manifiesto, Inno Setup, script y CI).

Estas pruebas corren en Linux y Windows sin descargar nada de red. Garantizan que
si alguien añade un módulo Python o un script/CSS en index.html, no se olvide
de incluirlo en el instalador de Windows.
"""

from __future__ import annotations

import ast
import json
import re
import struct
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DIR_EMP = RAIZ / "empaquetado" / "windows"
MANIFIESTO = DIR_EMP / "manifiesto.json"
CONSTRUIR_PS1 = DIR_EMP / "construir.ps1"
PARLEY_ISS = DIR_EMP / "parley.iss"
WORKFLOW_WIN = RAIZ / ".github" / "workflows" / "windows.yml"


def _leer_manifiesto() -> dict:
    return json.loads(MANIFIESTO.read_text(encoding="utf-8"))


class TestEmpaquetadoWindows(unittest.TestCase):
    def test_manifiesto_tiene_python_embeddable_con_sha256_valido(self) -> None:
        datos = _leer_manifiesto()
        py = datos["python_embeddable"]
        self.assertRegex(py["version"], r"^3\.\d+\.\d+$")
        self.assertTrue(py["url"].startswith("https://www.python.org/ftp/python/"))
        self.assertIn(py["version"], py["url"])
        self.assertTrue(py["url"].endswith("-embed-amd64.zip"))
        self.assertRegex(py["sha256"], r"^[0-9a-f]{64}$")

    def test_todos_los_archivos_y_carpetas_del_manifiesto_existen(self) -> None:
        datos = _leer_manifiesto()
        archivos = datos["archivos"]
        carpetas = datos["carpetas"]
        self.assertEqual(len(archivos), len(set(archivos)), "Hay archivos duplicados en manifiesto.json")
        self.assertEqual(len(carpetas), len(set(carpetas)), "Hay carpetas duplicadas en manifiesto.json")

        for rel in archivos:
            ruta = RAIZ / rel
            self.assertTrue(ruta.is_file(), f"Falta archivo listado en manifiesto.json: {rel}")

        for rel in carpetas:
            ruta = RAIZ / rel
            self.assertTrue(ruta.is_dir(), f"Falta carpeta listada en manifiesto.json: {rel}")

        self.assertTrue((RAIZ / "web" / "dist" / "index.html").is_file())
        self.assertTrue((RAIZ / "web" / "dist" / "favicon.ico").is_file())

    def test_manifiesto_excluye_datos_privados_y_desarrollo(self) -> None:
        datos = _leer_manifiesto()
        entradas = list(datos["archivos"]) + list(datos["carpetas"])
        prohibidos = (
            "config.json",
            "uso.json",
            "conversaciones",
            "adjuntos",
            "tests",
            "e2e",
            "web/node_modules",
            ".git",
            ".github",
        )
        for entrada in entradas:
            normalizada = entrada.replace("\\", "/").strip("/")
            for prohibido in prohibidos:
                self.assertNotEqual(normalizada, prohibido, f"Entrada prohibida en el instalador: {entrada}")
                self.assertFalse(
                    normalizada.startswith(f"{prohibido}/"),
                    f"Entrada prohibida bajo {prohibido}/: {entrada}",
                )

    def test_manifiesto_cubre_todos_los_modulos_locales_importados_en_runtime(self) -> None:
        datos = _leer_manifiesto()
        incluidos = set(datos["archivos"])
        mods_raiz = {p.stem for p in RAIZ.glob("*.py")}

        pendientes = ["servidor.py", "parley.py", "instalador_ias.py", "licencia.py"]
        visitados: set[str] = set()
        while pendientes:
            actual = pendientes.pop()
            if actual in visitados:
                continue
            visitados.add(actual)
            self.assertIn(actual, incluidos, f"{actual} debe estar en empaquetado/windows/manifiesto.json")

            arbol = ast.parse((RAIZ / actual).read_text(encoding="utf-8"))
            for nodo in ast.walk(arbol):
                nombres: list[str] = []
                if isinstance(nodo, ast.Import):
                    nombres = [a.name.split(".")[0] for a in nodo.names]
                elif isinstance(nodo, ast.ImportFrom) and nodo.module:
                    nombres = [nodo.module.split(".")[0]]
                for mod in nombres:
                    if mod in mods_raiz:
                        pendientes.append(f"{mod}.py")

    def test_manifiesto_cubre_todos_los_js_y_css_referenciados_en_index_html(self) -> None:
        datos = _leer_manifiesto()
        incluidos = set(datos["archivos"])
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        refs = re.findall(r'(?:src|href)="/([^"]+\.(?:js|css))"', html)
        self.assertTrue(refs, "No se encontraron scripts/CSS en index.html")
        for ref in refs:
            self.assertIn(
                ref,
                incluidos,
                f"index.html enlaza /{ref}, pero falta en empaquetado/windows/manifiesto.json",
            )

    def test_parley_iss_cumple_requisitos_de_instalacion_por_usuario(self) -> None:
        iss = PARLEY_ISS.read_text(encoding="utf-8")
        self.assertIn("PrivilegesRequired=lowest", iss)
        self.assertIn(r"DefaultDirName={localappdata}\Programs\Parley", iss)
        self.assertIn("ArchitecturesAllowed=x64compatible", iss)
        self.assertIn(r"{app}\python\pythonw.exe", iss)
        self.assertIn(r'"{app}\parley.py"" iniciar', iss)
        self.assertIn(r'"{app}\parley.py"" detener', iss)
        self.assertIn("[UninstallRun]", iss)
        self.assertIn(r"SetupIconFile={#StagingDir}\web\dist\favicon.ico", iss)
        # No debe pedir privilegios de admin ni escribir en HKLM
        self.assertNotIn("PrivilegesRequired=admin", iss)
        self.assertNotIn("HKEY_LOCAL_MACHINE", iss)
        self.assertNotIn("HKLM", iss)

    def test_construir_ps1_verifica_sha256_pth_y_prueba_de_humo(self) -> None:
        ps1 = CONSTRUIR_PS1.read_text(encoding="utf-8")
        self.assertIn("Assert-Sha256", ps1)
        self.assertIn("Get-FileHash", ps1)
        self.assertIn("python*._pth", ps1)
        self.assertIn("parley.cmd", ps1)
        self.assertIn("diagnostico", ps1)
        self.assertIn("ISCC.exe", ps1)
        self.assertIn(".sha256", ps1)

    def test_workflow_windows_ejecuta_pruebas_y_verifica_instalacion_silenciosa(self) -> None:
        yml = WORKFLOW_WIN.read_text(encoding="utf-8")
        self.assertIn("runs-on: windows-latest", yml)
        self.assertIn("python -m unittest discover -s tests -v", yml)
        self.assertIn("empaquetado/windows/construir.ps1 -CompilarInstalador", yml)
        self.assertIn("/VERYSILENT", yml)
        self.assertIn("unins000.exe", yml)
        self.assertIn("Parley-Setup-*.exe", yml)

    def test_favicon_ico_hibrido_valido_y_sincronizado(self) -> None:
        pub = (RAIZ / "web" / "public" / "favicon.ico").read_bytes()
        dist = (RAIZ / "web" / "dist" / "favicon.ico").read_bytes()
        self.assertEqual(pub, dist)
        self.assertLess(len(dist), 65536)
        r, tipo, cantidad = struct.unpack_from("<HHH", dist, 0)
        self.assertEqual((r, tipo), (0, 1))
        self.assertGreaterEqual(cantidad, 5)
        tamanos = set()
        for i in range(cantidad):
            w, h, _cc, _res, _pl, _bpp, sz, off = struct.unpack_from("<BBBBHHII", dist, 6 + i * 16)
            tam = w or 256
            self.assertEqual(tam, h or 256)
            self.assertLessEqual(off + sz, len(dist))
            tamanos.add(tam)
        self.assertIn(16, tamanos)
        self.assertIn(256, tamanos)


if __name__ == "__main__":
    unittest.main()
