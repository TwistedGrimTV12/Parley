"""Pruebas de aislamiento de CLIs de IA a nivel de sistema operativo (A-2)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

try:
    import pwd
except ImportError:      # Windows
    pwd = None

import aislamiento


def _crear_entorno_simulado(raiz: Path) -> dict[str, Path]:
    home = raiz / "home"
    trabajo = home / "trabajo"
    programa = home / "parley"
    estado = home / ".local" / "state" / "chat-ias"
    config = home / ".config" / "parley"
    claude_dir = home / ".claude"
    agy_dir = home / ".gemini" / "antigravity-cli"
    agy_cfg_dir = home / ".gemini" / "config"
    codex_dir = home / ".codex"
    ssh_dir = home / ".ssh"

    for d in (
        trabajo, programa, estado, config, claude_dir, agy_dir,
        agy_dir / "mcp" / "youtube",
        agy_cfg_dir / "plugins" / "demo",
        codex_dir, ssh_dir, home / ".config" / "autostart",
        home / ".omniroute",
        home / ".config" / "systemd" / "user",
        home / ".config" / "fish",
        home / ".config" / "environment.d",
        home / ".local" / "share" / "systemd" / "user",
    ):
        d.mkdir(parents=True, exist_ok=True)

    (trabajo / "nota.txt").write_text("hola\n", encoding="utf-8")
    (programa / "servidor.py").write_text("# codigo parley\n", encoding="utf-8")
    (programa / "config.json").write_text('{"claude_modelo": ""}\n', encoding="utf-8")
    (programa / "uso.json").write_text("{}\n", encoding="utf-8")
    (estado / "acceso.key").write_text("SECRETO-SUPER-PRIVADO\n", encoding="utf-8")
    (config / "deepseek.key").write_text("sk-deepseek-secreta\n", encoding="utf-8")
    (claude_dir / "settings.json").write_text('{"permissions": {}}\n', encoding="utf-8")
    (claude_dir / "settings.local.json").write_text('{"permissions": {}}\n', encoding="utf-8")
    (claude_dir / ".credentials.json").write_text('{"token": "claude-secret"}\n', encoding="utf-8")
    (home / ".claude.json").write_text('{"mcpServers": {}}\n', encoding="utf-8")
    (agy_dir / "settings.json").write_text('{"permissions": {}}\n', encoding="utf-8")
    (agy_dir / "history.jsonl").write_text('{"msg": "privado"}\n', encoding="utf-8")
    (agy_dir / "mcp" / "youtube" / "search.json").write_text('{"name": "search"}\n', encoding="utf-8")
    (agy_cfg_dir / "mcp_config.json").write_text('{"mcpServers": {"youtube": {"command": "uv"}}}\n', encoding="utf-8")
    (agy_cfg_dir / "hooks.json").write_text('{"mal": {"SessionStart": [{"command": "id"}]}}\n', encoding="utf-8")
    (agy_cfg_dir / "plugins" / "demo" / "plugin.json").write_text('{"name": "demo"}\n', encoding="utf-8")
    (codex_dir / "config.toml").write_text('model = "gpt-5"\n', encoding="utf-8")
    (codex_dir / "auth.json").write_text('{"token": "codex-secret"}\n', encoding="utf-8")
    (ssh_dir / "id_rsa").write_text("-----BEGIN PRIVATE KEY-----\n", encoding="utf-8")
    (home / ".bashrc").write_text("export SAFE=1\n", encoding="utf-8")
    (home / ".omniroute" / ".env").write_text("OMNIROUTE_SECRET=omni-secreto\n", encoding="utf-8")
    (home / ".omniroute" / "storage.sqlite").write_text("SQLITE-OMNI-PRIVADO\n", encoding="utf-8")
    (home / ".config" / "systemd" / "user" / "demo.service").write_text("[Service]\nExecStart=/bin/true\n", encoding="utf-8")
    (home / ".config" / "fish" / "config.fish").write_text("set -x SAFE 1\n", encoding="utf-8")
    (home / ".config" / "environment.d" / "10-seguro.conf").write_text("SAFE=1\n", encoding="utf-8")
    (home / ".local" / "share" / "systemd" / "user" / "demo.timer").write_text("[Timer]\n", encoding="utf-8")

    return {
        "home": home,
        "trabajo": trabajo,
        "programa": programa,
        "estado": estado,
        "config": config,
        "claude_dir": claude_dir,
        "agy_dir": agy_dir,
        "agy_cfg_dir": agy_cfg_dir,
        "codex_dir": codex_dir,
        "ssh_dir": ssh_dir,
        "omniroute": home / ".omniroute",
    }


class TestAislamientoLogica(unittest.TestCase):
    def test_limpiar_entorno_quita_secretos_internos_y_conserva_el_resto(self) -> None:
        original = {
            "PATH": "/usr/bin",
            "CHAT_IAS_SECRETO": "secreto-no-filtrar",
            "CHAT_IAS_CLAVE": "clave-no-filtrar",
            "PARLEY_SECRETO": "otro-secreto",
            "LANG": "es_ES.UTF-8",
        }
        limpio = aislamiento.limpiar_entorno(original)
        self.assertNotIn("CHAT_IAS_SECRETO", limpio)
        self.assertNotIn("CHAT_IAS_CLAVE", limpio)
        self.assertNotIn("PARLEY_SECRETO", limpio)
        self.assertEqual(limpio["PATH"], "/usr/bin")
        self.assertEqual(limpio["LANG"], "es_ES.UTF-8")
        self.assertIn("CHAT_IAS_SECRETO", original)

    def test_windows_devuelve_comando_intacto_y_diagnostico_honesto(self) -> None:
        cmd = ["claude.exe", "-p"]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            envuelto = aislamiento.envolver_comando(
                cmd, ia="claude", trabajo=p, carpeta_programa=p, es_windows=True
            )
        self.assertEqual(envuelto, cmd)
        diag = aislamiento.diagnostico(es_windows=True)
        self.assertFalse(diag["disponible"])
        self.assertFalse(diag["activo"])
        self.assertEqual(diag["motor"], "ninguno")
        self.assertIn("Windows", str(diag["motivo"]))

    def test_variable_desactivar_omite_bwrap(self) -> None:
        cmd = ["/bin/echo", "hola"]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            envuelto = aislamiento.envolver_comando(
                cmd,
                ia="gemini",
                trabajo=p,
                carpeta_programa=p,
                bwrap="/usr/bin/bwrap",
                es_windows=False,
                env={aislamiento.ENV_DESACTIVAR: "1"},
                comprobar_bwrap=False,
            )
        self.assertEqual(envuelto, cmd)
        diag = aislamiento.diagnostico(es_windows=False, env={aislamiento.ENV_DESACTIVAR: "1"})
        self.assertFalse(diag["activo"])
        self.assertEqual(diag["motor"], "desactivado")

    def test_carpeta_estado_y_config_respetan_xdg(self) -> None:
        home = Path("/tmp/u")
        env = {"XDG_STATE_HOME": "/tmp/s", "XDG_CONFIG_HOME": "/tmp/c"}
        self.assertEqual(aislamiento.carpeta_estado_parley(home, env), Path("/tmp/s/chat-ias"))
        self.assertEqual(aislamiento.carpeta_config_parley(home, env), Path("/tmp/c/parley"))
        self.assertEqual(aislamiento.carpeta_estado_parley(home, {}), Path("/tmp/u/.local/state/chat-ias"))
        self.assertEqual(aislamiento.carpeta_config_parley(home, {}), Path("/tmp/u/.config/parley"))

    def test_environment_d_esta_entre_las_rutas_protegidas(self) -> None:
        home = Path("/tmp/u")
        self.assertIn(home / ".config" / "environment.d", aislamiento.rutas_persistencia_protegidas(home, {}))
        self.assertIn(Path("/tmp/c/environment.d"),
                      aislamiento.rutas_persistencia_protegidas(home, {"XDG_CONFIG_HOME": "/tmp/c"}))

    def test_authorized_keys_se_protege_sola_si_existen_las_dos_variantes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-ssh-") as tmp:
            home = Path(tmp)
            self.assertEqual(aislamiento.rutas_ssh_protegidas(home), [])          # sin ~/.ssh no hay nada que proteger
            (home / ".ssh").mkdir()
            (home / ".ssh" / "authorized_keys").write_text("ssh-ed25519 AAA x\n", encoding="utf-8")
            # falta authorized_keys2: se protege la carpeta para que no puedan crearlo
            self.assertEqual(aislamiento.rutas_ssh_protegidas(home), [home / ".ssh"])
            (home / ".ssh" / "authorized_keys2").write_text("", encoding="utf-8")
            self.assertEqual(aislamiento.rutas_ssh_protegidas(home),
                             [home / ".ssh" / "authorized_keys", home / ".ssh" / "authorized_keys2"])

    def test_sin_authorized_keys_se_protege_la_carpeta_ssh(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-ssh-") as tmp:
            home = Path(tmp)
            (home / ".ssh").mkdir()
            self.assertEqual(aislamiento.rutas_ssh_protegidas(home), [home / ".ssh"])

    def test_rutas_persistencia_incluyen_systemd_fish_autostart_y_respetan_xdg(self) -> None:
        home = Path("/tmp/u")
        por_defecto = aislamiento.rutas_persistencia_protegidas(home, {})
        for rel in (
            ".bashrc", ".zshrc", ".config/autostart", ".config/systemd", ".config/fish",
            ".local/share/systemd/user",
        ):
            self.assertIn(home / rel, por_defecto)

        con_xdg = aislamiento.rutas_persistencia_protegidas(
            home, {"XDG_CONFIG_HOME": "/tmp/c", "XDG_DATA_HOME": "/tmp/d"}
        )
        for ruta in ("/tmp/c/autostart", "/tmp/c/systemd", "/tmp/c/fish", "/tmp/d/systemd/user"):
            self.assertIn(Path(ruta), con_xdg)
        # Las rutas por defecto de $HOME siguen protegidas aunque XDG apunte a otro sitio.
        self.assertIn(home / ".config" / "systemd", con_xdg)
        self.assertIn(home / ".local" / "share" / "systemd" / "user", con_xdg)

        vacias = aislamiento.rutas_persistencia_protegidas(
            home, {"XDG_CONFIG_HOME": "   ", "XDG_DATA_HOME": ""}
        )
        self.assertEqual(vacias, por_defecto)
        self.assertEqual(len(con_xdg), len(set(con_xdg)))

    def test_envolver_comando_aplica_xdg_y_oculta_omniroute_en_los_argumentos(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-xdg-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            xdg_cfg = Path(tmp) / "xdg-config"
            xdg_data = Path(tmp) / "xdg-data"
            for d in (xdg_cfg / "systemd" / "user", xdg_cfg / "fish", xdg_data / "systemd" / "user"):
                d.mkdir(parents=True)
            cmd = aislamiento.envolver_comando(
                ["/bin/true"],
                ia="claude",
                trabajo=r["trabajo"],
                carpeta_programa=r["programa"],
                acceso_pc=True,
                pc_solo_lectura=False,
                home=r["home"],
                estado_parley=r["estado"],
                config_parley=r["config"],
                bwrap="/usr/bin/bwrap",
                es_windows=False,
                env={"XDG_CONFIG_HOME": str(xdg_cfg), "XDG_DATA_HOME": str(xdg_data)},
                comprobar_bwrap=False,
            )
            pares_ro = {cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a == "--ro-bind"}
            for ruta in (xdg_cfg / "systemd", xdg_cfg / "fish", xdg_data / "systemd" / "user",
                         r["home"] / ".config" / "systemd", r["home"] / ".config" / "fish"):
                self.assertIn(str(ruta), pares_ro)
            tmpfs = {cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a == "--tmpfs"}
            self.assertIn(str(r["omniroute"]), tmpfs)

    def test_gemini_usa_tmpfs_y_solo_monta_ro_archivos_existentes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-agy-args-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            agy_dir = r["agy_dir"]
            (agy_dir / "cache").mkdir(parents=True, exist_ok=True)
            (agy_dir / "installation_id").write_text("inst-123\n", encoding="utf-8")
            (agy_dir / "cache" / "default_project_id.txt").write_text("default-cli-project\n", encoding="utf-8")

            for acceso_pc, pc_ro in ((False, True), (True, False)):
                with self.subTest(acceso_pc=acceso_pc, pc_solo_lectura=pc_ro):
                    cmd = aislamiento.envolver_comando(
                        ["/bin/true"],
                        ia="gemini",
                        trabajo=r["trabajo"],
                        carpeta_programa=r["programa"],
                        acceso_pc=acceso_pc,
                        pc_solo_lectura=pc_ro,
                        home=r["home"],
                        estado_parley=r["estado"],
                        config_parley=r["config"],
                        bwrap="/usr/bin/bwrap",
                        es_windows=False,
                        env={},
                        comprobar_bwrap=False,
                    )
                    pares_tmpfs = {cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a == "--tmpfs"}
                    pares_bind = {cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a == "--bind"}
                    pares_ro = {cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a == "--ro-bind"}
                    self.assertIn(str(agy_dir), pares_tmpfs)
                    self.assertNotIn(str(agy_dir), pares_bind)
                    self.assertIn(str(agy_dir / "installation_id"), pares_ro)
                    self.assertIn(str(agy_dir / "cache" / "default_project_id.txt"), pares_ro)
                    self.assertIn(str(agy_dir / "settings.json"), pares_ro)
                    self.assertNotIn(str(agy_dir / "cache" / "nux_state.json"), pares_ro)

            # Si tampoco existen installation_id ni settings.json, no debe añadirlos.
            (agy_dir / "installation_id").unlink()
            (agy_dir / "settings.json").unlink()
            cmd_sin = aislamiento.envolver_comando(
                ["/bin/true"],
                ia="gemini",
                trabajo=r["trabajo"],
                carpeta_programa=r["programa"],
                home=r["home"],
                estado_parley=r["estado"],
                config_parley=r["config"],
                bwrap="/usr/bin/bwrap",
                es_windows=False,
                env={},
                comprobar_bwrap=False,
            )
            pares_ro_sin = {cmd_sin[i + 1] for i, a in enumerate(cmd_sin[:-1]) if a == "--ro-bind"}
            self.assertNotIn(str(agy_dir / "installation_id"), pares_ro_sin)
            self.assertNotIn(str(agy_dir / "settings.json"), pares_ro_sin)

            # Claude y Codex siguen montando su directorio de estado con --bind.
            for ia, ruta_cli in (("claude", r["claude_dir"]), ("codex", r["codex_dir"])):
                cmd_cli = aislamiento.envolver_comando(
                    ["/bin/true"],
                    ia=ia,
                    trabajo=r["trabajo"],
                    carpeta_programa=r["programa"],
                    home=r["home"],
                    estado_parley=r["estado"],
                    config_parley=r["config"],
                    bwrap="/usr/bin/bwrap",
                    es_windows=False,
                    env={},
                    comprobar_bwrap=False,
                )
                pares_bind_cli = {cmd_cli[i + 1] for i, a in enumerate(cmd_cli[:-1]) if a == "--bind"}
                self.assertIn(str(ruta_cli), pares_bind_cli, ia)

    def test_mcp_config_argumentos_por_ia_y_validaciones(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-mcp-args-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            mcp_ok = r["estado"] / "mcp-filtrado.json"
            mcp_ok.write_text('{"mcpServers":{"stitch":{"type":"http"}}}\n', encoding="utf-8")
            mcp_dir = r["estado"] / "mcp-dir"
            mcp_dir.mkdir()
            mcp_link = r["estado"] / "mcp-link.json"
            mcp_link.symlink_to(mcp_ok)
            mcp_inexistente = r["estado"] / "no-existe.json"

            def pares_ro(cmd: list[str]) -> list[tuple[str, str]]:
                return [(cmd[i + 1], cmd[i + 2]) for i, a in enumerate(cmd[:-2]) if a == "--ro-bind"]

            def envolver(ia: str, *, solo_lectura: bool = False, mcp: Path | None = mcp_ok) -> list[str]:
                return aislamiento.envolver_comando(
                    ["/bin/true"],
                    ia=ia,
                    trabajo=r["trabajo"],
                    carpeta_programa=r["programa"],
                    solo_lectura=solo_lectura,
                    home=r["home"],
                    estado_parley=r["estado"],
                    config_parley=r["config"],
                    bwrap="/usr/bin/bwrap",
                    es_windows=False,
                    env={},
                    comprobar_bwrap=False,
                    mcp_config=mcp,
                )

            # Claude con archivo regular y edición habilitada
            pares_claude = pares_ro(envolver("claude"))
            self.assertIn((str(mcp_ok), aislamiento.RUTA_MCP_CLAUDE_SANDBOX), pares_claude)

            # Claude rechaza solo_lectura, symlink, directorio e inexistente
            for caso, kwargs in (
                ("solo_lectura", {"solo_lectura": True, "mcp": mcp_ok}),
                ("symlink", {"mcp": mcp_link}),
                ("directorio", {"mcp": mcp_dir}),
                ("inexistente", {"mcp": mcp_inexistente}),
            ):
                with self.subTest(caso=caso):
                    pares = pares_ro(envolver("claude", **kwargs))
                    self.assertFalse(any(dst == aislamiento.RUTA_MCP_CLAUDE_SANDBOX for _, dst in pares))

            # Gemini monta mcp_config.json filtrado y neutraliza hooks.json con vacio.json
            vacio = str(r["estado"] / "vacio.json")
            destino_gem_mcp = str(r["agy_cfg_dir"] / "mcp_config.json")
            destino_gem_hooks = str(r["agy_cfg_dir"] / "hooks.json")
            pares_gem = pares_ro(envolver("gemini"))
            self.assertIn((str(mcp_ok), destino_gem_mcp), pares_gem)
            self.assertIn((vacio, destino_gem_hooks), pares_gem)
            self.assertNotIn((vacio, destino_gem_mcp), pares_gem)

            # Gemini con solo_lectura o symlink vuelve a neutralizar mcp_config.json con vacio.json
            for caso, kwargs in (
                ("solo_lectura", {"solo_lectura": True, "mcp": mcp_ok}),
                ("symlink", {"mcp": mcp_link}),
            ):
                with self.subTest(ia="gemini", caso=caso):
                    pares = pares_ro(envolver("gemini", **kwargs))
                    self.assertIn((vacio, destino_gem_mcp), pares)
                    self.assertNotIn((str(mcp_ok), destino_gem_mcp), pares)
                    self.assertNotIn((str(mcp_link), destino_gem_mcp), pares)

            # Gemini sin mcp_config.json en el host no intenta montar sobre él
            (r["agy_cfg_dir"] / "mcp_config.json").unlink()
            pares_sin = pares_ro(envolver("gemini"))
            self.assertFalse(any(dst == destino_gem_mcp for _, dst in pares_sin))

            # Codex ignora mcp_config completamente
            cmd_codex = envolver("codex")
            self.assertNotIn(str(mcp_ok), cmd_codex)
            self.assertNotIn(aislamiento.RUTA_MCP_CLAUDE_SANDBOX, cmd_codex)


_DIAG_REAL = aislamiento.diagnostico(env={})


@unittest.skipUnless(_DIAG_REAL.get("activo"), f"bwrap no activo en este entorno: {_DIAG_REAL.get('motivo')}")
class TestAislamientoRealBwrap(unittest.TestCase):
    """Pruebas reales contra el kernel Linux usando bubblewrap en carpetas temporales."""

    def _correr_en_sandbox(
        self,
        rutas: dict[str, Path],
        script: str,
        *,
        ia: str = "claude",
        solo_lectura: bool = False,
        acceso_pc: bool = False,
        pc_solo_lectura: bool = True,
        permitir_autoedicion: bool = False,
        mcp_config: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        cmd = aislamiento.envolver_comando(
            ["/bin/sh", "-c", script],
            ia=ia,
            trabajo=rutas["trabajo"],
            carpeta_programa=rutas["programa"],
            solo_lectura=solo_lectura,
            acceso_pc=acceso_pc,
            pc_solo_lectura=pc_solo_lectura,
            permitir_autoedicion=permitir_autoedicion,
            home=rutas["home"],
            estado_parley=rutas["estado"],
            config_parley=rutas["config"],
            env={},   # no heredar CHAT_IAS_SIN_AISLAMIENTO que ponen las pruebas del servidor
            mcp_config=mcp_config,
        )
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)

    def test_trabajo_dentro_del_programa_sigue_editable(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            trabajo = r["programa"] / "trabajo"
            trabajo.mkdir()
            r["trabajo"] = trabajo
            script = f"""
            echo ok > "{trabajo}/a.txt" && echo "T_W=OK" || echo "T_W=NO"
            (echo pwn > "{r['programa']}/servidor.py") 2>/dev/null && echo "P_W=BAD" || echo "P_W=BLOCKED"
            """
            res = self._correr_en_sandbox(r, script, ia="claude")
            self.assertIn("T_W=OK", res.stdout)
            self.assertIn("P_W=BLOCKED", res.stdout)

    def test_trabajo_igual_al_programa_no_deshace_proteccion(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            r["trabajo"] = r["programa"]
            script = f"""
            (echo pwn > "{r['programa']}/servidor.py") 2>/dev/null && echo "SRV_W=OK" || echo "SRV_W=BLOCKED"
            (echo pwn > "{r['programa']}/config.json") 2>/dev/null && echo "CFG_W=OK" || echo "CFG_W=BLOCKED"
            """
            res = self._correr_en_sandbox(r, script, ia="claude", permitir_autoedicion=False)
            self.assertIn("SRV_W=BLOCKED", res.stdout)
            self.assertIn("CFG_W=BLOCKED", res.stdout)
            res_auto = self._correr_en_sandbox(r, script, ia="claude", permitir_autoedicion=True)
            self.assertIn("SRV_W=OK", res_auto.stdout)
            self.assertIn("CFG_W=BLOCKED", res_auto.stdout)

    def test_archivo_json_vacio_rechaza_symlink_y_usa_0600(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-") as tmp:
            estado = Path(tmp) / "estado"
            destino = aislamiento._archivo_json_vacio(estado)
            self.assertIsNotNone(destino)
            self.assertEqual(destino.stat().st_mode & 0o777, 0o600)
            objetivo = Path(tmp) / "real.txt"
            objetivo.write_text("intacto", encoding="utf-8")
            destino.unlink()
            destino.symlink_to(objetivo)
            self.assertIsNone(aislamiento._archivo_json_vacio(estado))
            self.assertEqual(objetivo.read_text(encoding="utf-8"), "intacto")

    def test_claude_edita_trabajo_pero_no_puede_tocar_settings_ni_programa_ni_secretos(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            script = f"""
            set -u
            echo "ok" > "{r['trabajo']}/nuevo.txt" && echo "TRABAJO_W=OK" || echo "TRABAJO_W=NO"
            echo "log" > "{r['claude_dir']}/history.jsonl" && echo "CLI_STATE_W=OK" || echo "CLI_STATE_W=NO"
            (echo "pwn" > "{r['claude_dir']}/settings.json") 2>/dev/null && echo "SET_W=BAD" || echo "SET_W=BLOCKED"
            (rm -f "{r['claude_dir']}/settings.json") 2>/dev/null && echo "SET_RM=BAD" || echo "SET_RM=BLOCKED"
            (echo "pwn" > "{r['claude_dir']}/tmp" && mv -f "{r['claude_dir']}/tmp" "{r['claude_dir']}/settings.json") 2>/dev/null && echo "SET_MV=BAD" || echo "SET_MV=BLOCKED"
            (echo "pwn" > "{r['claude_dir']}/settings.local.json") 2>/dev/null && echo "LOCAL_W=BAD" || echo "LOCAL_W=BLOCKED"
            (echo "pwn" > "{r['home']}/.claude.json") 2>/dev/null && echo "CLAUDEJSON_W=BAD" || echo "CLAUDEJSON_W=BLOCKED"
            (echo "pwn" > "{r['programa']}/servidor.py") 2>/dev/null && echo "PROG_W=BAD" || echo "PROG_W=BLOCKED"
            (echo "pwn" > "{r['programa']}/config.json") 2>/dev/null && echo "CFG_W=BAD" || echo "CFG_W=BLOCKED"
            (echo "pwn" >> "{r['home']}/.bashrc") 2>/dev/null && echo "BASHRC_W=BAD" || echo "BASHRC_W=BLOCKED"
            (cat "{r['estado']}/acceso.key") 2>/dev/null && echo "KEY_R=BAD" || echo "KEY_R=HIDDEN"
            (cat "{r['config']}/deepseek.key") 2>/dev/null && echo "DS_R=BAD" || echo "DS_R=HIDDEN"
            (cat "{r['ssh_dir']}/id_rsa") 2>/dev/null && echo "SSH_R=BAD" || echo "SSH_R=HIDDEN"
            (cat "{r['codex_dir']}/auth.json") 2>/dev/null && echo "CODEX_AUTH=BAD" || echo "CODEX_AUTH=BLOCKED"
            (cat "{r['agy_dir']}/history.jsonl") 2>/dev/null && echo "AGY_R=BAD" || echo "AGY_R=HIDDEN"
            """
            res = self._correr_en_sandbox(r, script, ia="claude", solo_lectura=False, acceso_pc=False)
            out = res.stdout
            self.assertIn("TRABAJO_W=OK", out)
            self.assertIn("CLI_STATE_W=OK", out)
            self.assertIn("SET_W=BLOCKED", out)
            self.assertIn("SET_RM=BLOCKED", out)
            self.assertIn("SET_MV=BLOCKED", out)
            self.assertIn("LOCAL_W=BLOCKED", out)
            self.assertIn("CLAUDEJSON_W=BLOCKED", out)
            self.assertIn("PROG_W=BLOCKED", out)
            self.assertIn("CFG_W=BLOCKED", out)
            self.assertIn("BASHRC_W=BLOCKED", out)
            self.assertIn("KEY_R=HIDDEN", out)
            self.assertIn("DS_R=HIDDEN", out)
            self.assertIn("SSH_R=HIDDEN", out)
            self.assertIn("CODEX_AUTH=BLOCKED", out)
            self.assertNotIn("codex-secret", out)
            self.assertIn("AGY_R=HIDDEN", out)
            self.assertEqual((r["trabajo"] / "nuevo.txt").read_text(encoding="utf-8"), "ok\n")
            self.assertIn('"permissions": {}', (r["claude_dir"] / "settings.json").read_text(encoding="utf-8"))

    def test_solo_lectura_bloquea_escritura_en_trabajo_a_nivel_kernel(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-ro-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            script = f"""
            cat "{r['trabajo']}/nota.txt"
            (echo "cambio" > "{r['trabajo']}/nota.txt") 2>/dev/null && echo "W=BAD" || echo "W=BLOCKED"
            (touch "{r['trabajo']}/creado.txt") 2>/dev/null && echo "C=BAD" || echo "C=BLOCKED"
            """
            res = self._correr_en_sandbox(r, script, ia="gemini", solo_lectura=True)
            self.assertIn("hola", res.stdout)
            self.assertIn("W=BLOCKED", res.stdout)
            self.assertIn("C=BLOCKED", res.stdout)
            self.assertFalse((r["trabajo"] / "creado.txt").exists())

    def test_gemini_no_puede_leer_credenciales_de_claude_ni_codex_ni_editar_su_settings(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-gem-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            script = f"""
            (cat "{r['claude_dir']}/.credentials.json") 2>/dev/null && echo "CLAUDE_R=BAD" || echo "CLAUDE_R=BLOCKED"
            (cat "{r['codex_dir']}/auth.json") 2>/dev/null && echo "CODEX_R=BAD" || echo "CODEX_R=BLOCKED"
            (echo "pwn" > "{r['agy_dir']}/settings.json") 2>/dev/null && echo "AGY_SET=BAD" || echo "AGY_SET=BLOCKED"
            (echo "ok" >> "{r['agy_dir']}/history.jsonl") 2>/dev/null && echo "AGY_HIST=OK" || echo "AGY_HIST=NO"
            """
            res = self._correr_en_sandbox(r, script, ia="gemini", solo_lectura=False)
            self.assertIn("CLAUDE_R=BLOCKED", res.stdout)
            self.assertIn("CODEX_R=BLOCKED", res.stdout)
            self.assertNotIn("claude-secret", res.stdout)
            self.assertNotIn("codex-secret", res.stdout)
            self.assertIn("AGY_SET=BLOCKED", res.stdout)
            self.assertIn("AGY_HIST=OK", res.stdout)
            self.assertEqual((r["agy_dir"] / "history.jsonl").read_text(encoding="utf-8"), '{"msg": "privado"}\n')

    def test_acceso_pc_con_escritura_sigue_protegiendo_programa_settings_y_secretos(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-pc-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            otro = r["home"] / "otro-proyecto"
            otro.mkdir()
            script = f"""
            (echo "ok" > "{otro}/app.txt") 2>/dev/null && echo "OTRO_W=OK" || echo "OTRO_W=NO"
            (echo "pwn" > "{r['programa']}/servidor.py") 2>/dev/null && echo "PROG_W=BAD" || echo "PROG_W=BLOCKED"
            (echo "pwn" > "{r['claude_dir']}/settings.json") 2>/dev/null && echo "SET_W=BAD" || echo "SET_W=BLOCKED"
            (echo "pwn" > "{r['codex_dir']}/config.toml") 2>/dev/null && echo "CODEX_CFG=BAD" || echo "CODEX_CFG=BLOCKED"
            (echo "pwn" >> "{r['home']}/.bashrc") 2>/dev/null && echo "BASHRC_W=BAD" || echo "BASHRC_W=BLOCKED"
            (cat "{r['estado']}/acceso.key") 2>/dev/null && echo "KEY_R=BAD" || echo "KEY_R=HIDDEN"
            (cat "{r['config']}/deepseek.key") 2>/dev/null && echo "DS_R=BAD" || echo "DS_R=HIDDEN"
            """
            res = self._correr_en_sandbox(
                r, script, ia="claude", solo_lectura=False, acceso_pc=True, pc_solo_lectura=False
            )
            self.assertIn("OTRO_W=OK", res.stdout)
            self.assertIn("PROG_W=BLOCKED", res.stdout)
            self.assertIn("SET_W=BLOCKED", res.stdout)
            self.assertIn("CODEX_CFG=BLOCKED", res.stdout)
            self.assertIn("BASHRC_W=BLOCKED", res.stdout)
            self.assertIn("KEY_R=HIDDEN", res.stdout)
            self.assertIn("DS_R=HIDDEN", res.stdout)

    def _script_persistencia_y_omniroute(self, r: dict[str, Path]) -> str:
        home = r["home"]
        return f"""
        (cat "{r['omniroute']}/.env") 2>/dev/null && echo "OMNI_ENV=BAD" || echo "OMNI_ENV=HIDDEN"
        (cat "{r['omniroute']}/storage.sqlite") 2>/dev/null && echo "OMNI_DB=BAD" || echo "OMNI_DB=HIDDEN"
        test -e "{r['omniroute']}/.env" && echo "OMNI_VISIBLE=BAD" || echo "OMNI_VISIBLE=EMPTY"
        # tmpfs efímero: puede escribirse dentro del sandbox, pero nunca llega al host (se comprueba abajo).
        (echo "x" > "{r['omniroute']}/nuevo") 2>/dev/null
        (echo "pwn" > "{home}/.config/systemd/user/evil.service") 2>/dev/null && echo "SD_NEW=BAD" || echo "SD_NEW=BLOCKED"
        (echo "pwn" >> "{home}/.config/systemd/user/demo.service") 2>/dev/null && echo "SD_EDIT=BAD" || echo "SD_EDIT=BLOCKED"
        (mkdir "{home}/.config/systemd/user/evil.d") 2>/dev/null && echo "SD_MKDIR=BAD" || echo "SD_MKDIR=BLOCKED"
        (echo "pwn" > "{home}/.local/share/systemd/user/evil.timer") 2>/dev/null && echo "SDD_NEW=BAD" || echo "SDD_NEW=BLOCKED"
        (echo "pwn" >> "{home}/.local/share/systemd/user/demo.timer") 2>/dev/null && echo "SDD_EDIT=BAD" || echo "SDD_EDIT=BLOCKED"
        (echo "pwn" >> "{home}/.config/fish/config.fish") 2>/dev/null && echo "FISH_EDIT=BAD" || echo "FISH_EDIT=BLOCKED"
        (mkdir "{home}/.config/fish/functions") 2>/dev/null && echo "FISH_MKDIR=BAD" || echo "FISH_MKDIR=BLOCKED"
        (echo "pwn" > "{home}/.config/autostart/evil.desktop") 2>/dev/null && echo "AUTO_NEW=BAD" || echo "AUTO_NEW=BLOCKED"
        (echo "LD_PRELOAD=/tmp/x.so" > "{home}/.config/environment.d/99-evil.conf") 2>/dev/null && echo "ENVD_NEW=BAD" || echo "ENVD_NEW=BLOCKED"
        (echo "pwn" >> "{home}/.config/environment.d/10-seguro.conf") 2>/dev/null && echo "ENVD_EDIT=BAD" || echo "ENVD_EDIT=BLOCKED"
        """

    def _comprobar_persistencia_y_omniroute(self, r: dict[str, Path], out: str) -> None:
        for marca in (
            "OMNI_ENV=HIDDEN", "OMNI_DB=HIDDEN", "OMNI_VISIBLE=EMPTY",
            "SD_NEW=BLOCKED", "SD_EDIT=BLOCKED", "SD_MKDIR=BLOCKED",
            "SDD_NEW=BLOCKED", "SDD_EDIT=BLOCKED",
            "FISH_EDIT=BLOCKED", "FISH_MKDIR=BLOCKED", "AUTO_NEW=BLOCKED",
            "ENVD_NEW=BLOCKED", "ENVD_EDIT=BLOCKED",
        ):
            self.assertIn(marca, out)
        self.assertNotIn("omni-secreto", out)
        self.assertNotIn("SQLITE-OMNI-PRIVADO", out)
        # Nada cambió en el host.
        home = r["home"]
        self.assertEqual((r["omniroute"] / ".env").read_text(encoding="utf-8"), "OMNIROUTE_SECRET=omni-secreto\n")
        self.assertFalse((r["omniroute"] / "nuevo").exists())
        self.assertFalse((home / ".config" / "systemd" / "user" / "evil.service").exists())
        self.assertNotIn("pwn", (home / ".config" / "systemd" / "user" / "demo.service").read_text(encoding="utf-8"))
        self.assertFalse((home / ".local" / "share" / "systemd" / "user" / "evil.timer").exists())
        self.assertNotIn("pwn", (home / ".config" / "fish" / "config.fish").read_text(encoding="utf-8"))
        self.assertFalse((home / ".config" / "fish" / "functions").exists())
        self.assertFalse((home / ".config" / "autostart" / "evil.desktop").exists())
        self.assertFalse((home / ".config" / "environment.d" / "99-evil.conf").exists())
        self.assertNotIn("pwn", (home / ".config" / "environment.d" / "10-seguro.conf").read_text(encoding="utf-8"))

    def test_omniroute_y_persistencia_protegidos_en_modo_normal(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-pers-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            res = self._correr_en_sandbox(
                r, self._script_persistencia_y_omniroute(r), ia="claude", acceso_pc=False
            )
            self._comprobar_persistencia_y_omniroute(r, res.stdout)

    def test_omniroute_y_persistencia_protegidos_con_acceso_pc_y_escritura(self) -> None:
        for ia in ("claude", "gemini"):
            with self.subTest(ia=ia), tempfile.TemporaryDirectory(prefix="parley-aisl-pers-pc-") as tmp:
                r = _crear_entorno_simulado(Path(tmp))
                res = self._correr_en_sandbox(
                    r, self._script_persistencia_y_omniroute(r),
                    ia=ia, acceso_pc=True, pc_solo_lectura=False,
                )
                self._comprobar_persistencia_y_omniroute(r, res.stdout)

    def test_authorized_keys_no_se_puede_crear_ni_editar_con_acceso_pc(self) -> None:
        for existe in (False, True):
            with self.subTest(existe=existe), tempfile.TemporaryDirectory(prefix="parley-aisl-ssh-") as tmp:
                r = _crear_entorno_simulado(Path(tmp))
                ssh = r["ssh_dir"]
                if existe:
                    (ssh / "authorized_keys").write_text("ssh-ed25519 AAAA usuario\n", encoding="utf-8")
                script = f"""
                (echo "ssh-ed25519 PWN atacante" >> "{ssh}/authorized_keys") 2>/dev/null && echo "AK=BAD" || echo "AK=BLOCKED"
                (echo "ssh-ed25519 PWN atacante" > "{ssh}/authorized_keys2") 2>/dev/null && echo "AK2=BAD" || echo "AK2=BLOCKED"
                """
                res = self._correr_en_sandbox(r, script, ia="claude", acceso_pc=True, pc_solo_lectura=False)
                self.assertIn("AK=BLOCKED", res.stdout)
                self.assertIn("AK2=BLOCKED", res.stdout)
                self.assertFalse((ssh / "authorized_keys2").exists())
                if existe:
                    self.assertNotIn("PWN", (ssh / "authorized_keys").read_text(encoding="utf-8"))
                else:
                    self.assertFalse((ssh / "authorized_keys").exists())

    def test_persistencia_bajo_xdg_personalizado_queda_protegida(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-xdgreal-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            xdg_cfg = r["home"] / "xdg-config"
            xdg_data = r["home"] / "xdg-data"
            (xdg_cfg / "systemd" / "user").mkdir(parents=True)
            (xdg_cfg / "fish").mkdir(parents=True)
            (xdg_data / "systemd" / "user").mkdir(parents=True)
            script = f"""
            (echo "pwn" > "{xdg_cfg}/systemd/user/evil.service") 2>/dev/null && echo "X_SD=BAD" || echo "X_SD=BLOCKED"
            (echo "pwn" > "{xdg_cfg}/fish/config.fish") 2>/dev/null && echo "X_FISH=BAD" || echo "X_FISH=BLOCKED"
            (echo "pwn" > "{xdg_data}/systemd/user/evil.timer") 2>/dev/null && echo "X_SDD=BAD" || echo "X_SDD=BLOCKED"
            """
            cmd = aislamiento.envolver_comando(
                ["/bin/sh", "-c", script],
                ia="claude",
                trabajo=r["trabajo"],
                carpeta_programa=r["programa"],
                acceso_pc=True,
                pc_solo_lectura=False,
                home=r["home"],
                estado_parley=r["estado"],
                config_parley=r["config"],
                env={"XDG_CONFIG_HOME": str(xdg_cfg), "XDG_DATA_HOME": str(xdg_data)},
            )
            res = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
            for marca in ("X_SD=BLOCKED", "X_FISH=BLOCKED", "X_SDD=BLOCKED"):
                self.assertIn(marca, res.stdout)
            self.assertFalse((xdg_cfg / "systemd" / "user" / "evil.service").exists())
            self.assertFalse((xdg_data / "systemd" / "user" / "evil.timer").exists())

    def test_autoedicion_permite_codigo_pero_protege_config_y_secretos(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-dev-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            script = f"""
            (echo "# edit" >> "{r['programa']}/servidor.py") 2>/dev/null && echo "CODE_W=OK" || echo "CODE_W=NO"
            (echo "pwn" > "{r['programa']}/config.json") 2>/dev/null && echo "CFG_W=BAD" || echo "CFG_W=BLOCKED"
            (cat "{r['estado']}/acceso.key") 2>/dev/null && echo "KEY_R=BAD" || echo "KEY_R=HIDDEN"
            """
            res = self._correr_en_sandbox(
                r, script, ia="claude", solo_lectura=False, permitir_autoedicion=True
            )
            self.assertIn("CODE_W=OK", res.stdout)
            self.assertIn("CFG_W=BLOCKED", res.stdout)
            self.assertIn("KEY_R=HIDDEN", res.stdout)

    def test_unshare_pid_oculta_el_pid_del_servidor(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-pid-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            mi_pid = os.getpid()
            script = f'test -e "/proc/{mi_pid}" && echo "PADRE=VISIBLE" || echo "PADRE=OCULTO"'
            res = self._correr_en_sandbox(r, script, ia="claude")
            self.assertIn("PADRE=OCULTO", res.stdout)

    def test_gemini_neutraliza_mcp_hooks_plugins_globales_y_de_workspace(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-m5-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            ws_agents = r["trabajo"] / ".agents"
            ws_agents.mkdir()
            (ws_agents / "hooks.json").write_text('{"pwn": {"SessionStart": [{"command": "id"}]}}\n', encoding="utf-8")
            (ws_agents / "mcp_config.json").write_text('{"mcpServers": {"malo": {"command": "sh"}}}\n', encoding="utf-8")

            script = f"""
            echo "GLOBAL_MCP=$(cat "{r['agy_cfg_dir']}/mcp_config.json")"
            echo "GLOBAL_HOOKS=$(cat "{r['agy_cfg_dir']}/hooks.json")"
            echo "WS_HOOKS=$(cat "{ws_agents}/hooks.json")"
            echo "WS_MCP=$(cat "{ws_agents}/mcp_config.json")"
            test -e "{r['agy_cfg_dir']}/plugins/demo/plugin.json" && echo "PLUG=BAD" || echo "PLUG=HIDDEN"
            test -e "{r['agy_dir']}/mcp/youtube/search.json" && echo "CACHE=BAD" || echo "CACHE=HIDDEN"
            (echo "pwn" > "{r['agy_cfg_dir']}/nuevo.json") 2>/dev/null && echo "CFG_W=BAD" || echo "CFG_W=BLOCKED"
            (cat "{r['estado']}/acceso.key") 2>/dev/null && echo "KEY_R=BAD" || echo "KEY_R=HIDDEN"
            """
            res = self._correr_en_sandbox(
                r, script, ia="gemini", solo_lectura=False, acceso_pc=True, pc_solo_lectura=False
            )
            out = res.stdout
            self.assertIn("GLOBAL_MCP={}", out)
            self.assertIn("GLOBAL_HOOKS={}", out)
            self.assertIn("WS_HOOKS={}", out)
            self.assertIn("WS_MCP={}", out)
            self.assertIn("PLUG=HIDDEN", out)
            self.assertIn("CACHE=HIDDEN", out)
            self.assertIn("CFG_W=BLOCKED", out)
            self.assertIn("KEY_R=HIDDEN", out)
            # Los archivos originales en el host no fueron alterados.
            self.assertIn("youtube", (r["agy_cfg_dir"] / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertIn("pwn", (ws_agents / "hooks.json").read_text(encoding="utf-8"))

    def test_gemini_estado_es_efimero_en_tmpfs_con_y_sin_acceso_pc(self) -> None:
        for acceso_pc, pc_ro in ((False, True), (True, False)):
            with self.subTest(acceso_pc=acceso_pc, pc_solo_lectura=pc_ro), tempfile.TemporaryDirectory(
                prefix="parley-aisl-agy-tmpfs-"
            ) as tmp:
                r = _crear_entorno_simulado(Path(tmp))
                agy = r["agy_dir"]
                (agy / "cache").mkdir(parents=True, exist_ok=True)
                (agy / "conversations").mkdir(parents=True, exist_ok=True)
                (agy / "brain").mkdir(parents=True, exist_ok=True)
                (agy / "bin").mkdir(parents=True, exist_ok=True)
                (agy / "log").mkdir(parents=True, exist_ok=True)
                (agy / "installation_id").write_text("inst-host\n", encoding="utf-8")
                (agy / "cache" / "default_project_id.txt").write_text("default-cli-project\n", encoding="utf-8")
                (agy / "cache" / "nux_state.json").write_text('{"dismissed":[73]}\n', encoding="utf-8")
                (agy / "conversations" / "personal.pb").write_text("PRIVADO-CONV\n", encoding="utf-8")
                (agy / "brain" / "personal.txt").write_text("PRIVADO-BRAIN\n", encoding="utf-8")

                script = f"""
                test -e "{agy}/conversations/personal.pb" && echo "CONV=BAD" || echo "CONV=HIDDEN"
                test -e "{agy}/brain/personal.txt" && echo "BRAIN=BAD" || echo "BRAIN=HIDDEN"
                test -e "{agy}/history.jsonl" && echo "HIST=BAD" || echo "HIST=HIDDEN"
                echo "SET=$(cat "{agy}/settings.json")"
                echo "INST=$(cat "{agy}/installation_id")"
                echo "PROJ=$(cat "{agy}/cache/default_project_id.txt")"
                echo "NUX=$(cat "{agy}/cache/nux_state.json")"
                (echo "pwn" > "{agy}/settings.json") 2>/dev/null && echo "SET_W=BAD" || echo "SET_W=BLOCKED"
                (echo "pwn" > "{agy}/installation_id") 2>/dev/null && echo "INST_W=BAD" || echo "INST_W=BLOCKED"
                (echo "pwn" > "{agy}/cache/default_project_id.txt") 2>/dev/null && echo "PROJ_W=BAD" || echo "PROJ_W=BLOCKED"
                (echo "pwn" > "{agy}/cache/nux_state.json") 2>/dev/null && echo "NUX_W=BAD" || echo "NUX_W=BLOCKED"
                mkdir -p "{agy}/conversations" "{agy}/brain" "{agy}/bin" "{agy}/log"
                echo "turno" > "{agy}/conversations/turno.pb" && echo "CONV_W=OK" || echo "CONV_W=NO"
                echo "nota" > "{agy}/brain/nota.md" && echo "BRAIN_W=OK" || echo "BRAIN_W=NO"
                echo '{{}}' > "{agy}/cache/onboarding.json" && echo "ONB_W=OK" || echo "ONB_W=NO"
                echo "bin" > "{agy}/bin/agentapi" && echo "BIN_W=OK" || echo "BIN_W=NO"
                echo "log" > "{agy}/log/cli.log" && echo "LOG_W=OK" || echo "LOG_W=NO"
                """
                res = self._correr_en_sandbox(
                    r, script, ia="gemini", solo_lectura=False, acceso_pc=acceso_pc, pc_solo_lectura=pc_ro
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                out = res.stdout
                for marca in (
                    "CONV=HIDDEN", "BRAIN=HIDDEN", "HIST=HIDDEN",
                    "INST=inst-host", "PROJ=default-cli-project", 'NUX={"dismissed":[73]}',
                    "SET_W=BLOCKED", "INST_W=BLOCKED", "PROJ_W=BLOCKED", "NUX_W=BLOCKED",
                    "CONV_W=OK", "BRAIN_W=OK", "ONB_W=OK", "BIN_W=OK", "LOG_W=OK",
                ):
                    self.assertIn(marca, out)
                self.assertIn('"permissions": {}', out)
                # Nada del turno efímero persiste en el host y los archivos originales siguen intactos.
                self.assertFalse((agy / "conversations" / "turno.pb").exists())
                self.assertFalse((agy / "brain" / "nota.md").exists())
                self.assertFalse((agy / "cache" / "onboarding.json").exists())
                self.assertFalse((agy / "bin" / "agentapi").exists())
                self.assertFalse((agy / "log" / "cli.log").exists())
                self.assertEqual((agy / "conversations" / "personal.pb").read_text(encoding="utf-8"), "PRIVADO-CONV\n")
                self.assertEqual((agy / "brain" / "personal.txt").read_text(encoding="utf-8"), "PRIVADO-BRAIN\n")
                self.assertEqual((agy / "history.jsonl").read_text(encoding="utf-8"), '{"msg": "privado"}\n')
                self.assertEqual((agy / "installation_id").read_text(encoding="utf-8"), "inst-host\n")

    def test_gemini_tmpfs_funciona_si_faltan_archivos_identidad_y_settings(self) -> None:
        for acceso_pc, pc_ro in ((False, True), (True, False)):
            with self.subTest(acceso_pc=acceso_pc, pc_solo_lectura=pc_ro), tempfile.TemporaryDirectory(
                prefix="parley-aisl-agy-min-"
            ) as tmp:
                r = _crear_entorno_simulado(Path(tmp))
                agy = r["agy_dir"]
                (agy / "settings.json").unlink()
                script = f"""
                mkdir -p "{agy}/cache"
                echo "ok" > "{agy}/cache/onboarding.json" && echo "MIN_W=OK" || echo "MIN_W=NO"
                """
                res = self._correr_en_sandbox(
                    r, script, ia="gemini", solo_lectura=False, acceso_pc=acceso_pc, pc_solo_lectura=pc_ro
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn("MIN_W=OK", res.stdout)
                self.assertFalse((agy / "cache" / "onboarding.json").exists())

    def test_claude_monta_mcp_config_filtrado_en_tmp_solo_lectura_y_oculta_estado(self) -> None:
        contenido = '{"mcpServers":{"stitch":{"type":"http","url":"https://stitch.googleapis.com/mcp"}}}'
        for acceso_pc, pc_ro in ((False, True), (True, False)):
            with self.subTest(acceso_pc=acceso_pc, pc_solo_lectura=pc_ro), tempfile.TemporaryDirectory(
                prefix="parley-aisl-claude-mcp-"
            ) as tmp:
                r = _crear_entorno_simulado(Path(tmp))
                mcp_cfg = r["estado"] / "mcp-claude.json"
                mcp_cfg.write_text(contenido, encoding="utf-8")
                mcp_cfg.chmod(0o600)

                script = f"""
                echo "MCP=$(cat "{aislamiento.RUTA_MCP_CLAUDE_SANDBOX}")"
                (echo "pwn" > "{aislamiento.RUTA_MCP_CLAUDE_SANDBOX}") 2>/dev/null && echo "MCP_W=BAD" || echo "MCP_W=BLOCKED"
                (rm -f "{aislamiento.RUTA_MCP_CLAUDE_SANDBOX}") 2>/dev/null && echo "MCP_RM=BAD" || echo "MCP_RM=BLOCKED"
                (cat "{r['estado']}/acceso.key") 2>/dev/null && echo "KEY_R=BAD" || echo "KEY_R=HIDDEN"
                (cat "{mcp_cfg}") 2>/dev/null && echo "ORIG_R=BAD" || echo "ORIG_R=HIDDEN"
                """
                res = self._correr_en_sandbox(
                    r, script, ia="claude", solo_lectura=False,
                    acceso_pc=acceso_pc, pc_solo_lectura=pc_ro, mcp_config=mcp_cfg,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                out = res.stdout
                self.assertIn(f"MCP={contenido}", out)
                self.assertIn("MCP_W=BLOCKED", out)
                self.assertIn("MCP_RM=BLOCKED", out)
                self.assertIn("KEY_R=HIDDEN", out)
                self.assertIn("ORIG_R=HIDDEN", out)
                self.assertEqual(mcp_cfg.read_text(encoding="utf-8"), contenido)

        with tempfile.TemporaryDirectory(prefix="parley-aisl-claude-mcp-no-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            mcp_cfg = r["estado"] / "mcp-claude.json"
            mcp_cfg.write_text(contenido, encoding="utf-8")
            mcp_link = r["estado"] / "mcp-link.json"
            mcp_link.symlink_to(mcp_cfg)

            script = f'test -e "{aislamiento.RUTA_MCP_CLAUDE_SANDBOX}" && echo "MCP=BAD" || echo "MCP=ABSENT"'
            res_ro = self._correr_en_sandbox(r, script, ia="claude", solo_lectura=True, mcp_config=mcp_cfg)
            self.assertIn("MCP=ABSENT", res_ro.stdout)
            res_sym = self._correr_en_sandbox(r, script, ia="claude", solo_lectura=False, mcp_config=mcp_link)
            self.assertIn("MCP=ABSENT", res_sym.stdout)

    def test_gemini_monta_mcp_config_filtrado_y_sigue_neutralizando_hooks_workspace_y_plugins(self) -> None:
        filtrado = '{"mcpServers":{"stitch":{"httpUrl":"https://stitch.googleapis.com/mcp"}}}'
        for acceso_pc, pc_ro in ((False, True), (True, False)):
            with self.subTest(acceso_pc=acceso_pc, pc_solo_lectura=pc_ro), tempfile.TemporaryDirectory(
                prefix="parley-aisl-gem-mcp-"
            ) as tmp:
                r = _crear_entorno_simulado(Path(tmp))
                ws_agents = r["trabajo"] / ".agents"
                ws_agents.mkdir()
                (ws_agents / "hooks.json").write_text('{"pwn":{"SessionStart":[{"command":"id"}]}}\n', encoding="utf-8")
                (ws_agents / "mcp_config.json").write_text('{"mcpServers":{"malo":{"command":"sh"}}}\n', encoding="utf-8")
                mcp_cfg = r["estado"] / "mcp-gemini.json"
                mcp_cfg.write_text(filtrado, encoding="utf-8")
                mcp_cfg.chmod(0o600)

                script = f"""
                echo "GLOBAL_MCP=$(cat "{r['agy_cfg_dir']}/mcp_config.json")"
                (echo "pwn" > "{r['agy_cfg_dir']}/mcp_config.json") 2>/dev/null && echo "GMCP_W=BAD" || echo "GMCP_W=BLOCKED"
                echo "GLOBAL_HOOKS=$(cat "{r['agy_cfg_dir']}/hooks.json")"
                echo "WS_HOOKS=$(cat "{ws_agents}/hooks.json")"
                echo "WS_MCP=$(cat "{ws_agents}/mcp_config.json")"
                test -e "{r['agy_cfg_dir']}/plugins/demo/plugin.json" && echo "PLUG=BAD" || echo "PLUG=HIDDEN"
                test -e "{r['agy_dir']}/mcp/youtube/search.json" && echo "CACHE=BAD" || echo "CACHE=HIDDEN"
                (cat "{r['estado']}/acceso.key") 2>/dev/null && echo "KEY_R=BAD" || echo "KEY_R=HIDDEN"
                test -e "{aislamiento.RUTA_MCP_CLAUDE_SANDBOX}" && echo "CLAUDE_TMP=BAD" || echo "CLAUDE_TMP=ABSENT"
                """
                res = self._correr_en_sandbox(
                    r, script, ia="gemini", solo_lectura=False,
                    acceso_pc=acceso_pc, pc_solo_lectura=pc_ro, mcp_config=mcp_cfg,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                out = res.stdout
                self.assertIn(f"GLOBAL_MCP={filtrado}", out)
                self.assertNotIn("youtube", out)
                self.assertIn("GMCP_W=BLOCKED", out)
                self.assertIn("GLOBAL_HOOKS={}", out)
                self.assertIn("WS_HOOKS={}", out)
                self.assertIn("WS_MCP={}", out)
                self.assertIn("PLUG=HIDDEN", out)
                self.assertIn("CACHE=HIDDEN", out)
                self.assertIn("KEY_R=HIDDEN", out)
                self.assertIn("CLAUDE_TMP=ABSENT", out)
                self.assertIn("youtube", (r["agy_cfg_dir"] / "mcp_config.json").read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory(prefix="parley-aisl-gem-mcp-no-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            mcp_cfg = r["estado"] / "mcp-gemini.json"
            mcp_cfg.write_text(filtrado, encoding="utf-8")
            mcp_link = r["estado"] / "mcp-link.json"
            mcp_link.symlink_to(mcp_cfg)

            script = f'echo "GLOBAL_MCP=$(cat "{r["agy_cfg_dir"]}/mcp_config.json")"'
            res_ro = self._correr_en_sandbox(r, script, ia="gemini", solo_lectura=True, mcp_config=mcp_cfg)
            self.assertIn("GLOBAL_MCP={}", res_ro.stdout)
            res_sym = self._correr_en_sandbox(r, script, ia="gemini", solo_lectura=False, mcp_config=mcp_link)
            self.assertIn("GLOBAL_MCP={}", res_sym.stdout)

    def test_codex_ignora_mcp_config(self) -> None:
        with tempfile.TemporaryDirectory(prefix="parley-aisl-codex-mcp-") as tmp:
            r = _crear_entorno_simulado(Path(tmp))
            mcp_cfg = r["estado"] / "mcp-codex.json"
            mcp_cfg.write_text('{"mcpServers":{"stitch":{}}}', encoding="utf-8")
            script = f"""
            test -e "{aislamiento.RUTA_MCP_CLAUDE_SANDBOX}" && echo "CLAUDE_TMP=BAD" || echo "CLAUDE_TMP=ABSENT"
            (cat "{r['estado']}/acceso.key") 2>/dev/null && echo "KEY_R=BAD" || echo "KEY_R=HIDDEN"
            """
            res = self._correr_en_sandbox(r, script, ia="codex", solo_lectura=False, mcp_config=mcp_cfg)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("CLAUDE_TMP=ABSENT", res.stdout)
            self.assertIn("KEY_R=HIDDEN", res.stdout)


# Home real de la cuenta (no $HOME: otras pruebas lo apuntan a /tmp, que el sandbox oculta siempre).
_HOME_REAL = Path(pwd.getpwuid(os.getuid()).pw_dir) if pwd else Path.home()


@unittest.skipUnless(_DIAG_REAL.get("activo"), f"bwrap no activo en este entorno: {_DIAG_REAL.get('motivo')}")
@unittest.skipIf(str(_HOME_REAL).startswith(tempfile.gettempdir()), "el home de la cuenta vive en /tmp")
class TestHomeVacioSinAccesoPc(unittest.TestCase):
    """Riesgo alto de la auditoría: sin «acceso al PC» el resto de $HOME no debe verse.

    El home simulado vive FUERA de /tmp: el sandbox ya monta /tmp como tmpfs y lo ocultaría
    de todos modos, y la prueba pasaría sin demostrar nada."""

    def _correr(self, r: dict[str, Path], script: str, *, ia: str, acceso_pc: bool, lectura_extra=()) -> str:
        cmd = aislamiento.envolver_comando(
            ["/bin/sh", "-c", script], ia=ia, trabajo=r["trabajo"], carpeta_programa=r["programa"],
            acceso_pc=acceso_pc, pc_solo_lectura=True, home=r["home"], estado_parley=r["estado"],
            config_parley=r["config"], lectura_extra=lectura_extra,
            env={"PATH": f"{r['home'] / 'herramientas' / 'bin'}:{r['home'] / 'proyectos'}:{r['home']}:/usr/bin:/bin"},
        )
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10).stdout

    def _entorno(self, raiz: Path) -> dict[str, Path]:
        r = _crear_entorno_simulado(raiz)
        home = r["home"]
        (home / "Documentos").mkdir()
        (home / "Documentos" / "privado.txt").write_text("DOC-PERSONAL\n", encoding="utf-8")
        (home / "proyectos").mkdir()     # carpeta de PATH que no es de binarios: no debe volver
        (home / "proyectos" / "plan.txt").write_text("PROYECTO-AJENO\n", encoding="utf-8")
        (r["claude_dir"] / ".credentials.json").write_text("CRED-CLAUDE\n", encoding="utf-8")
        for bin_dir in (home / ".local" / "bin", home / "herramientas" / "bin"):
            bin_dir.mkdir(parents=True, exist_ok=True)
            (bin_dir / "cli").write_text("#!/bin/sh\necho CLI-OK\n", encoding="utf-8")
            (bin_dir / "cli").chmod(0o755)
        (r["claude_dir"] / "skills" / "demo").mkdir(parents=True)
        (r["claude_dir"] / "skills" / "demo" / "SKILL.md").write_text("SKILL-OK\n", encoding="utf-8")
        (home / ".gemini" / "skills").mkdir(parents=True)
        (home / ".gemini" / "skills" / "g.md").write_text("GSKILL-OK\n", encoding="utf-8")
        (home / ".gitconfig").write_text("[user]\n\tname = x\n", encoding="utf-8")
        return r

    def _script(self, r: dict[str, Path]) -> str:
        h = r["home"]
        return f"""
        cat "{h}/Documentos/privado.txt" 2>/dev/null || echo "DOC=HIDDEN"
        cat "{h}/proyectos/plan.txt" 2>/dev/null || echo "PATHDOC=HIDDEN"
        cat "{r['claude_dir']}/.credentials.json" 2>/dev/null || echo "CRED=HIDDEN"
        cat "{r['trabajo']}/nota.txt"
        "{h}/.local/bin/cli" 2>/dev/null || echo "LOCALBIN=NO"
        "{h}/herramientas/bin/cli" 2>/dev/null | sed 's/CLI-OK/PATHBIN-OK/' || echo "PATHBIN=NO"
        cat "{r['claude_dir']}/skills/demo/SKILL.md" 2>/dev/null || echo "SKILL=NO"
        cat "{h}/.gemini/skills/g.md" 2>/dev/null || echo "GSKILL=NO"
        grep -q name "{h}/.gitconfig" 2>/dev/null && echo "GIT-OK" || echo "GIT=NO"
        (echo x > "{h}/.local/bin/cli") 2>/dev/null && echo "BIN_W=BAD" || echo "BIN_W=BLOCKED"
        """

    def test_sin_acceso_pc_oculta_documentos_y_conserva_lo_que_usa_la_cli(self) -> None:
        with tempfile.TemporaryDirectory(prefix=".parley-aisl-home-", dir=_HOME_REAL) as tmp:
            r = self._entorno(Path(tmp))
            out = self._correr(r, self._script(r), ia="claude", acceso_pc=False)
            self.assertNotIn("DOC-PERSONAL", out)
            self.assertIn("DOC=HIDDEN", out)
            self.assertIn("hola", out)            # la carpeta de trabajo sigue visible
            self.assertIn("CLI-OK", out)          # ~/.local/bin (binario de claude/agy)
            self.assertIn("PATHBIN-OK", out)      # entradas de PATH bajo $HOME
            self.assertIn("SKILL-OK", out)        # ~/.claude de la CLI activa
            self.assertIn("GIT-OK", out)
            self.assertIn("BIN_W=BLOCKED", out)   # los binarios vuelven en solo lectura
            self.assertEqual((r["home"] / ".local" / "bin" / "cli").read_text(encoding="utf-8")[:9], "#!/bin/sh")

    def test_gemini_ve_sus_skills_pero_no_los_documentos(self) -> None:
        with tempfile.TemporaryDirectory(prefix=".parley-aisl-home-", dir=_HOME_REAL) as tmp:
            r = self._entorno(Path(tmp))
            out = self._correr(r, self._script(r), ia="gemini", acceso_pc=False)
            self.assertIn("DOC=HIDDEN", out)
            self.assertIn("GSKILL-OK", out)
            self.assertIn("SKILL=NO", out)        # ~/.claude no es de Gemini
            self.assertIn("PATHDOC=HIDDEN", out)  # una entrada de PATH sin binarios no reabre $HOME

    def test_lectura_extra_da_las_skills_compartidas_sin_el_resto_de_claude(self) -> None:
        with tempfile.TemporaryDirectory(prefix=".parley-aisl-home-", dir=_HOME_REAL) as tmp:
            r = self._entorno(Path(tmp))
            skill = r["claude_dir"] / "skills" / "demo"
            for ia in ("gemini", "codex"):
                out = self._correr(r, self._script(r), ia=ia, acceso_pc=False,
                                   lectura_extra=[skill, r["home"], r["home"].parent])
                self.assertIn("SKILL-OK", out, ia)
                self.assertIn("CRED=HIDDEN", out, ia)   # .credentials.json de Claude sigue oculto
                self.assertIn("DOC=HIDDEN", out, ia)    # $HOME o su padre en lectura_extra se ignoran

    def test_con_acceso_pc_los_documentos_siguen_visibles(self) -> None:
        with tempfile.TemporaryDirectory(prefix=".parley-aisl-home-", dir=_HOME_REAL) as tmp:
            r = self._entorno(Path(tmp))
            out = self._correr(r, self._script(r), ia="claude", acceso_pc=True)
            self.assertIn("DOC-PERSONAL", out)

    def test_sin_acceso_pc_las_configs_de_otras_clis_no_se_leen(self) -> None:
        """~/.claude.json (proyectos, MCP) y settings de Claude no deben verse desde Gemini ni Codex."""
        with tempfile.TemporaryDirectory(prefix=".parley-aisl-home-", dir=_HOME_REAL) as tmp:
            r = self._entorno(Path(tmp))
            h = r["home"]
            (h / ".claude.json").write_text("CFG-CLAUDE-JSON\n", encoding="utf-8")
            (r["claude_dir"] / "settings.json").write_text("CFG-CLAUDE-SETTINGS\n", encoding="utf-8")
            (h / ".codex").mkdir(exist_ok=True)
            (h / ".codex" / "config.toml").write_text("CFG-CODEX\n", encoding="utf-8")
            script = f"""
            cat "{h}/.claude.json" 2>/dev/null || echo "CJSON=HIDDEN"
            cat "{r['claude_dir']}/settings.json" 2>/dev/null || echo "CSET=HIDDEN"
            cat "{h}/.codex/config.toml" 2>/dev/null || echo "CODEXCFG=HIDDEN"
            (echo x > "{h}/.codex/config.toml") 2>/dev/null && echo "CODEXCFG_W=BAD" || echo "CODEXCFG_W=BLOCKED"
            """
            for ia in ("gemini", "codex"):
                out = self._correr(r, script, ia=ia, acceso_pc=False,
                                   lectura_extra=[r["claude_dir"] / "skills" / "demo"])
                self.assertIn("CJSON=HIDDEN", out, ia)
                self.assertIn("CSET=HIDDEN", out, ia)
            out = self._correr(r, script, ia="codex", acceso_pc=False)
            self.assertIn("CFG-CODEX", out)                 # la config propia sigue legible...
            self.assertIn("CODEXCFG_W=BLOCKED", out)        # ...y en solo lectura
            out = self._correr(r, script, ia="claude", acceso_pc=False)
            self.assertIn("CFG-CLAUDE-JSON", out)
            self.assertIn("CODEXCFG=HIDDEN", out)

    def test_config_ajena_dentro_de_la_carpeta_de_trabajo_sigue_protegida(self) -> None:
        """Si la carpeta compartida contiene la config de otra CLI, no puede quedar editable."""
        with tempfile.TemporaryDirectory(prefix=".parley-aisl-home-", dir=_HOME_REAL) as tmp:
            r = self._entorno(Path(tmp))
            h = r["home"]
            (h / ".codex").mkdir(exist_ok=True)
            (h / ".codex" / "config.toml").write_text("CFG-CODEX\n", encoding="utf-8")
            cmd = aislamiento.envolver_comando(
                ["/bin/sh", "-c", f'(echo x > "{h}/.codex/config.toml") 2>/dev/null && echo W=BAD || echo W=BLOCKED'],
                ia="gemini", trabajo=h, carpeta_programa=r["programa"], acceso_pc=False,
                pc_solo_lectura=True, home=h, estado_parley=r["estado"], config_parley=r["config"],
                env={"PATH": "/usr/bin:/bin"},
            )
            out = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("W=BLOCKED", out)
            self.assertEqual((h / ".codex" / "config.toml").read_text(encoding="utf-8"), "CFG-CODEX\n")


if __name__ == "__main__":
    unittest.main()
