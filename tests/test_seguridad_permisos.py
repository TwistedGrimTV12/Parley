"""Regresiones de permisos y del cierre; nunca envían señales reales."""
import contextlib
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_servidor import Base, servidor


@unittest.skipUnless(os.name == "posix", "señales a grupos POSIX; Job Objects se prueban en test_portabilidad")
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


class AislamientoDeTurnos(Base):
    """Cada turno de una CLI se lanza con su `ia` y con `solo_lectura` según permisos y rol (A-2)."""

    def _kwargs(self, responder, config, rol=None):
        with mock.patch.object(servidor, 'correr', return_value=None) as correr:
            responder(config, lambda _: None, [], rol=rol)
        return correr.call_args.kwargs

    def test_solo_lectura_segun_permisos_y_rol(self):
        casos = (
            (servidor.responder_claude, 'claude', 'claude_puede_editar'),
            (servidor.responder_gemini, 'gemini', 'gemini_puede_editar'),
            (servidor.responder_codex, 'codex', 'codex_puede_editar'),
        )
        for responder, ia, permiso in casos:
            base = {**servidor.leer_config(), 'sin_permisos': False}
            with self.subTest(ia=ia, caso='con permiso de edición'):
                # Con aislamiento activo (en Windows nunca lo hay y Gemini bajaría a modo plan).
                with mock.patch.object(servidor.aislamiento, 'diagnostico', return_value={'activo': True}):
                    kw = self._kwargs(responder, {**base, permiso: True})
                self.assertEqual((kw['ia'], kw['solo_lectura']), (ia, False))
            with self.subTest(ia=ia, caso='sin permiso de edición'):
                kw = self._kwargs(responder, {**base, permiso: False})
                self.assertTrue(kw['solo_lectura'])
            with self.subTest(ia=ia, caso='revisor aunque pueda editar'):
                kw = self._kwargs(responder, {**base, permiso: True}, rol='revisor')
                self.assertTrue(kw['solo_lectura'])
            with self.subTest(ia=ia, caso='sin_permisos'):
                kw = self._kwargs(responder, {**base, permiso: False, 'sin_permisos': True})
                self.assertFalse(kw['solo_lectura'])

    def test_claude_aisla_mcp_hooks_y_configuracion_de_proyecto(self):
        with mock.patch.object(servidor, 'correr', return_value=None) as correr:
            servidor.responder_claude(servidor.leer_config(), lambda _: None, [])
        args = correr.call_args.args[0]
        self.assertEqual(args[args.index('--setting-sources') + 1], 'user')
        self.assertIn('--strict-mcp-config', args)
        self.assertIn('--no-chrome', args)
        self.assertEqual(json.loads(args[args.index('--settings') + 1]), {'disableAllHooks': True})

    def test_claude_sin_permiso_de_edicion_queda_en_plan_con_disallowed_tools(self):
        config = {**servidor.leer_config(), 'claude_puede_editar': False, 'sin_permisos': False}
        with mock.patch.object(servidor, 'correr', return_value=None) as correr:
            servidor.responder_claude(config, lambda _: None, [])
        args = correr.call_args.args[0]
        self.assertEqual(args[args.index('--permission-mode') + 1], 'plan')
        self.assertIn('--disallowedTools', args)
        for herramienta in ('Edit', 'Write', 'NotebookEdit', 'Bash', 'PowerShell'):
            self.assertIn(herramienta, args)

    def test_codex_ignora_config_reglas_hooks_plugins_y_apps_globales(self):
        with mock.patch.object(servidor, 'correr', return_value=None) as correr:
            servidor.responder_codex(servidor.leer_config(), lambda _: None, [])
        args = correr.call_args.args[0]
        self.assertIn('--ignore-user-config', args)
        self.assertIn('--ignore-rules', args)
        desactivados = [args[i + 1] for i, a in enumerate(args) if a == '--disable' and i + 1 < len(args)]
        self.assertEqual(set(desactivados), {'hooks', 'plugins', 'apps'})

    def test_gemini_limpia_permissions_allow_heredados(self):
        base = servidor.leer_config()
        for nombre, cfg, rol in (
            ('plan por defecto', {**base, 'gemini_puede_editar': False, 'sin_permisos': False}, None),
            ('edicion normal', {**base, 'gemini_puede_editar': True, 'sin_permisos': False}, None),
            ('revisor incluso con sin_permisos', {**base, 'sin_permisos': True}, 'revisor'),
        ):
            with self.subTest(caso=nombre):
                with mock.patch.object(servidor, 'correr', return_value=None) as correr:
                    servidor.responder_gemini(cfg, lambda _: None, [], rol=rol)
                args = correr.call_args.args[0]
                ajustes = json.loads(args[args.index('--settings') + 1])
                self.assertEqual(ajustes['permissions']['allow'], [])
                self.assertIn('mcp(*)', ajustes['permissions']['deny'])

    def test_correr_envuelve_solo_si_se_indica_la_ia(self):
        with mock.patch.object(servidor.aislamiento, 'envolver_comando', side_effect=lambda c, **k: ['envuelto'] + c) as env:
            servidor.correr(['true'], None, lambda e: None, lambda l: None)
            env.assert_not_called()
            servidor.correr(['true'], None, lambda e: None, lambda l: None, ia='gemini', solo_lectura=True)
            kw = env.call_args.kwargs
            self.assertEqual((kw['ia'], kw['solo_lectura'], kw['pc_solo_lectura']), ('gemini', True, False))

    def test_el_entorno_de_las_ias_no_lleva_el_secreto(self):
        with mock.patch.dict(os.environ, {'CHAT_IAS_SECRETO': 'no-debe-verse'}):
            self.assertNotIn('CHAT_IAS_SECRETO', servidor.entorno_ias())

    def test_estado_informa_del_aislamiento(self):
        status, cuerpo, _ = self.pedir('GET', '/estado', None, self.propias())
        self.assertEqual(status, 200)
        aisl = json.loads(cuerpo)['aislamiento']
        self.assertIn(aisl['motor'], ('bwrap', 'ninguno', 'desactivado'))
        self.assertIn('motivo', aisl)


class WindowsSinShell(Base):
    """Windows no tiene sandbox del sistema: con acceso_pc no se da shell salvo que el usuario lo active."""

    def _config(self, **extra):
        return {**servidor.leer_config(), 'acceso_pc': True, 'sin_permisos': False,
                'windows_permitir_shell': False, **extra}

    def _args(self, responder, config, rol=None, windows=True):
        with mock.patch.object(servidor.procesos, 'es_windows', return_value=windows), \
             mock.patch.object(servidor, 'correr', return_value=None) as correr:
            responder(config, lambda _: None, [], rol=rol)
        return correr.call_args.args[0]

    def test_la_clave_es_de_sesion_y_empieza_desactivada(self):
        self.assertIn('windows_permitir_shell', servidor.CLAVES_PERMISOS)
        self.assertFalse(servidor.CONFIG_INICIAL['windows_permitir_shell'])

    def test_shell_bloqueada_solo_en_windows_con_acceso_pc_y_sin_permiso(self):
        with mock.patch.object(servidor.procesos, 'es_windows', return_value=True):
            self.assertTrue(servidor.shell_bloqueada_windows(self._config()))
            self.assertFalse(servidor.shell_bloqueada_windows(self._config(windows_permitir_shell=True)))
            self.assertFalse(servidor.shell_bloqueada_windows(self._config(acceso_pc=False)))
        with mock.patch.object(servidor.procesos, 'es_windows', return_value=False):
            self.assertFalse(servidor.shell_bloqueada_windows(self._config()))

    def test_claude_en_windows_pierde_bash_y_powershell_aunque_tenga_permisos_totales(self):
        for extra in ({}, {'sin_permisos': True}, {'claude_puede_editar': True}):
            with self.subTest(extra=extra):
                args = self._args(servidor.responder_claude, self._config(**extra))
                bloqueadas = args[args.index('--disallowedTools') + 1:args.index('--disallowedTools') + 3]
                self.assertEqual(set(bloqueadas), {'Bash', 'PowerShell'})

    def test_claude_en_windows_con_el_permiso_activado_recupera_el_shell(self):
        args = self._args(servidor.responder_claude, self._config(sin_permisos=True, windows_permitir_shell=True))
        self.assertNotIn('--disallowedTools', args)
        self.assertIn('--dangerously-skip-permissions', args)

    def test_claude_no_guarda_sesion_en_disco_para_no_mezclar_chats(self):
        args = self._args(servidor.responder_claude, self._config(), windows=False)
        self.assertIn('--no-session-persistence', args)
        self.assertNotIn('--continue', args)
        self.assertNotIn('--resume', args)

    def test_claude_en_linux_con_permisos_totales_conserva_el_shell(self):
        args = self._args(servidor.responder_claude, self._config(sin_permisos=True), windows=False)
        self.assertNotIn('--disallowedTools', args)

    def test_claude_en_linux_sin_permisos_totales_no_hereda_shell_de_allow_del_usuario(self):
        # capacidades() promete ejecuta=False: el argv debe cumplirlo aunque ~/.claude tenga Bash(...) en allow.
        for extra in ({}, {'claude_puede_editar': True}):
            with self.subTest(extra=extra):
                config = self._config(**extra)
                args = self._args(servidor.responder_claude, config, windows=False)
                i = args.index('--disallowedTools')
                self.assertTrue({'Bash', 'PowerShell'} <= set(args[i + 1:i + 3]))
                self.assertFalse(servidor.capacidades('claude', config, {'activo': False})['ejecuta'])

    def test_capacidades_de_claude_coinciden_con_su_argv_sobre_el_shell(self):
        for windows in (False, True):
            for extra in ({}, {'claude_puede_editar': True}, {'sin_permisos': True},
                          {'sin_permisos': True, 'windows_permitir_shell': True}):
                with self.subTest(windows=windows, extra=extra):
                    config = self._config(**extra)
                    with mock.patch.object(servidor.procesos, 'es_windows', return_value=windows):
                        ejecuta = servidor.capacidades('claude', config, {'activo': False})['ejecuta']
                    args = self._args(servidor.responder_claude, config, windows=windows)
                    shell_bloqueado = '--disallowedTools' in args and 'Bash' in args
                    self.assertEqual(ejecuta, not shell_bloqueado)

    def test_claude_con_acceso_pc_lleva_reglas_deny_de_secretos_y_arranque(self):
        ajustes = json.loads(servidor.ajustes_claude(self._config()))
        deny = ajustes['permissions']['deny']
        self.assertTrue(ajustes['disableAllHooks'])
        for regla in ('Read(~/.ssh/**)', 'Read(~/.aws/**)', 'Read(~/.config/parley/**)',
                      'Edit(~/.bashrc)', 'Edit(~/.ssh/**)', 'Edit(~/.config/environment.d/**)'):
            self.assertIn(regla, deny)
        self.assertEqual(json.loads(servidor.ajustes_claude({'acceso_pc': False})), {'disableAllHooks': True})

    def test_gemini_en_windows_con_acceso_pc_queda_en_plan_aunque_pueda_editar(self):
        for extra in ({'gemini_puede_editar': True}, {'sin_permisos': True}):
            with self.subTest(extra=extra):
                args = self._args(servidor.responder_gemini, self._config(**extra))
                self.assertEqual(args[args.index('--mode') + 1], 'plan')
                self.assertNotIn('--dangerously-skip-permissions', args)

    def test_gemini_en_windows_con_el_permiso_activado_puede_editar(self):
        args = self._args(servidor.responder_gemini,
                          self._config(gemini_puede_editar=True, windows_permitir_shell=True))
        self.assertNotIn('--mode', args)

    def test_codex_en_windows_no_recibe_el_bypass_total_sin_el_permiso(self):
        args = self._args(servidor.responder_codex, self._config(sin_permisos=True))
        self.assertNotIn('--dangerously-bypass-approvals-and-sandbox', args)
        self.assertEqual(args[args.index('--sandbox') + 1], 'workspace-write')
        args = self._args(servidor.responder_codex, self._config(sin_permisos=True, windows_permitir_shell=True))
        self.assertIn('--dangerously-bypass-approvals-and-sandbox', args)

    def test_codex_solo_lectura_no_recibe_add_dir_de_home(self):
        for rol, extra in ((None, {'codex_puede_editar': False}), ('revisor', {'codex_puede_editar': True})):
            with self.subTest(rol=rol):
                args = self._args(servidor.responder_codex, self._config(**extra), rol=rol, windows=False)
                self.assertNotIn('--add-dir', args)
        args = self._args(servidor.responder_codex, self._config(codex_puede_editar=True), windows=False)
        self.assertIn('--add-dir', args)

    def test_capacidades_en_windows_dicen_la_verdad(self):
        diag = {'activo': False, 'es_windows': True}
        with mock.patch.object(servidor.procesos, 'es_windows', return_value=True):
            claude = servidor.capacidades('claude', self._config(sin_permisos=True), diag)
            self.assertEqual((claude['lee'], claude['edita'], claude['ejecuta'], claude['aislado']),
                             (True, True, False, False))
            self.assertIn('Windows', claude['motivo'])
            self.assertIn('Shell desactivada', claude['motivo'])
            gemini = servidor.capacidades('gemini', self._config(gemini_puede_editar=True), diag)
            self.assertEqual((gemini['lee'], gemini['edita'], gemini['ejecuta']), (False, False, False))
            libre = servidor.capacidades('claude', self._config(sin_permisos=True, windows_permitir_shell=True), diag)
            self.assertTrue(libre['ejecuta'])
            self.assertFalse(libre['aislado'])
            texto = servidor.capacidades('deepseek', self._config(sin_permisos=True), diag)
            self.assertEqual((texto['lee'], texto['edita'], texto['ejecuta']), (False, False, False))

    def test_capacidades_en_linux_con_bwrap_marcan_aislado(self):
        diag = {'activo': True, 'es_windows': False}
        with mock.patch.object(servidor.procesos, 'es_windows', return_value=False):
            for ia in ('claude', 'gemini', 'codex'):
                self.assertTrue(servidor.capacidades(ia, self._config(sin_permisos=True), diag)['aislado'], ia)

    def test_estado_incluye_capacidades_de_todas_las_ias(self):
        status, cuerpo, _ = self.pedir('GET', '/estado', None, self.propias())
        self.assertEqual(status, 200)
        cuerpo = json.loads(cuerpo)
        caps = cuerpo['capacidades']
        self.assertEqual(set(caps), {'claude', 'gemini', 'codex', 'deepseek', 'aistudio'})
        for cap in caps.values():
            self.assertEqual(set(cap), {'lee', 'edita', 'ejecuta', 'aislado', 'motivo'})
        self.assertIn('es_windows', cuerpo['aislamiento'])


def _herramientas_desactivadas(args):
    """Devuelve el conjunto de herramientas listadas tras cualquier `--disallowedTools` en `args`."""
    bloqueadas = set()
    i = 0
    while i < len(args):
        if args[i] == '--disallowedTools':
            i += 1
            while i < len(args) and not str(args[i]).startswith('-'):
                bloqueadas.add(args[i])
                i += 1
        else:
            i += 1
    return bloqueadas


class ContratosCapacidadesYMcp(Base):
    """Verifica el contrato completo capacidades() <-> argv para Gemini, Codex y Claude y el aislamiento MCP."""

    def _invocar(self, responder, config, rol=None, windows=False):
        with mock.patch.object(servidor.procesos, 'es_windows', return_value=windows), \
             mock.patch.object(servidor, 'correr', return_value=None) as correr:
            responder(config, lambda _: None, [], rol=rol)
        return correr.call_args.args[0], correr.call_args.kwargs

    def test_contrato_capacidades_gemini_vs_argv(self):
        base = servidor.leer_config()
        for windows, acceso_pc, permitir_shell, sin_permisos, puede_editar in itertools.product((False, True), repeat=5):
            with self.subTest(windows=windows, acceso_pc=acceso_pc, permitir_shell=permitir_shell,
                              sin_permisos=sin_permisos, puede_editar=puede_editar):
                config = {
                    **base,
                    'acceso_pc': acceso_pc,
                    'windows_permitir_shell': permitir_shell,
                    'sin_permisos': sin_permisos,
                    'gemini_puede_editar': puede_editar,
                }
                diag = {'activo': False, 'es_windows': windows}
                with mock.patch.object(servidor.procesos, 'es_windows', return_value=windows):
                    cap = servidor.capacidades('gemini', config, diag)
                with mock.patch.object(servidor.aislamiento, 'diagnostico', return_value=diag):   # mismo diag en ambos lados
                    args, kw = self._invocar(servidor.responder_gemini, config, windows=windows)
                self.assertEqual(cap['lee'], cap['edita'])
                self.assertEqual(cap['edita'], cap['ejecuta'])
                en_plan = '--mode' in args and args[args.index('--mode') + 1] == 'plan'
                self.assertEqual(cap['edita'], not en_plan)
                self.assertEqual(kw['solo_lectura'], en_plan)
                bloqueada = windows and acceso_pc and not permitir_shell
                sin_sandbox = sin_permisos and not bloqueada
                self.assertEqual('--dangerously-skip-permissions' in args, sin_sandbox)
                self.assertIn('--settings', args)
                ajustes = json.loads(args[args.index('--settings') + 1])
                deny = ajustes['permissions']['deny']
                self.assertIn('mcp(*)', deny)
                self.assertEqual(ajustes['statusLine'], {'enabled': False})
                self.assertEqual(ajustes['title'], {'enabled': False})
                self.assertEqual(ajustes['allowNonWorkspaceAccess'], acceso_pc and not en_plan)
                if not sin_sandbox:
                    self.assertEqual(ajustes['permissions']['allow'], [])
                else:
                    self.assertNotIn('allow', ajustes['permissions'])
                if acceso_pc:
                    for rel in ('.ssh', '.omniroute', '.claude', '.codex'):
                        self.assertIn(f'read_file({servidor._ruta_regla_agy(servidor.HOME / rel)})', deny)
                    self.assertIn(f'read_file({servidor._ruta_regla_agy(servidor.ESTADO)})', deny)
                    self.assertIn(f'write_file({servidor._ruta_regla_agy(servidor.HOME / ".bashrc")})', deny)
                    self.assertIn(f'write_file({servidor._ruta_regla_agy(servidor.HOME / ".gemini" / "config")})', deny)
                    self.assertIn(
                        f'write_file({servidor._ruta_regla_agy(servidor.HOME / ".gemini" / "antigravity-cli" / "settings.json")})',
                        deny,
                    )
                self.assertEqual('--add-dir' in args, acceso_pc and not en_plan)

    def test_ajustes_gemini_normaliza_rutas_windows(self):
        self.assertEqual(servidor._ruta_regla_agy(r'C:\Users\ana\.ssh'), '/Users/ana/.ssh')
        self.assertEqual(servidor._ruta_regla_agy('/home/ana/.ssh'), '/home/ana/.ssh')
        entorno = {k: v for k, v in os.environ.items() if k != servidor.aislamiento.ENV_AUTOEDICION}
        with mock.patch.dict(os.environ, entorno, clear=True), \
             mock.patch.object(servidor, 'HOME', Path(r'C:\Users\ana')), \
             mock.patch.object(servidor, 'ESTADO', Path(r'C:\Users\ana\AppData\Local\Parley')), \
             mock.patch.object(servidor, 'CARPETA', Path(r'C:\Program Files\Parley')), \
             mock.patch.object(servidor, 'TRABAJO', Path(r'C:\Users\ana\parley-ws')):
            ajustes = json.loads(servidor.ajustes_gemini({'acceso_pc': True, 'sin_permisos': False}))
        deny = ajustes['permissions']['deny']
        self.assertTrue(all('\\' not in r for r in deny), deny)
        self.assertTrue(all('C:' not in r for r in deny), deny)
        self.assertIn('read_file(/Users/ana/.ssh)', deny)
        self.assertIn('read_file(/Users/ana/AppData/Local/Parley)', deny)
        self.assertIn('write_file(/Users/ana/.gemini/config)', deny)
        self.assertIn('write_file(/Program Files/Parley)', deny)

    def test_cuotas_y_modelos_gemini_aislan_agy(self):
        r_cuotas = mock.Mock(stdout='Gemini Models\tWeekly Limit Remaining\t80%\t2026-12-01T00:00:00Z\n')
        with mock.patch.object(servidor, 'AGY', '/bin/agy'), \
             mock.patch.dict(os.environ, {'CHAT_IAS_SECRETO': 'secreto-interno'}), \
             mock.patch.object(servidor.aislamiento, 'envolver_comando',
                               side_effect=lambda cmd, **kw: ['ENV', *cmd]) as env_wrap, \
             mock.patch.object(servidor.subprocess, 'run', return_value=r_cuotas) as run_mock:
            d = servidor.cuotas_gemini()
        self.assertTrue(d['ok'])
        env_wrap.assert_called_once()
        self.assertEqual(env_wrap.call_args.kwargs['ia'], 'gemini')
        self.assertTrue(env_wrap.call_args.kwargs['solo_lectura'])
        cmd_cuotas = env_wrap.call_args.args[0]
        self.assertIn('--mode', cmd_cuotas)
        self.assertEqual(cmd_cuotas[cmd_cuotas.index('--mode') + 1], 'plan')
        self.assertIn('--settings', cmd_cuotas)
        aj_cuotas = json.loads(cmd_cuotas[cmd_cuotas.index('--settings') + 1])
        self.assertIn('mcp(*)', aj_cuotas['permissions']['deny'])
        self.assertEqual(aj_cuotas['permissions']['allow'], [])
        self.assertNotIn('CHAT_IAS_SECRETO', run_mock.call_args.kwargs['env'])

        r_mod = mock.Mock(stdout='gemini-4-neon-high\tGemini 4 Neon\n')
        with mock.patch.object(servidor, 'AGY', '/bin/agy'), \
             mock.patch.dict(os.environ, {'CHAT_IAS_SECRETO': 'secreto-interno'}), \
             mock.patch.object(servidor.aislamiento, 'envolver_comando',
                               side_effect=lambda cmd, **kw: ['ENV', *cmd]) as env_mod, \
             mock.patch.object(servidor.subprocess, 'run', return_value=r_mod) as run_mod:
            lista = servidor._pedir_modelos_gemini()
        self.assertEqual([m['id'] for m in lista], ['gemini-4-neon-high'])
        env_mod.assert_called_once()
        self.assertEqual(env_mod.call_args.kwargs['ia'], 'gemini')
        self.assertTrue(env_mod.call_args.kwargs['solo_lectura'])
        self.assertNotIn('CHAT_IAS_SECRETO', run_mod.call_args.kwargs['env'])

    def test_contrato_capacidades_codex_vs_argv(self):
        base = servidor.leer_config()
        for windows, acceso_pc, permitir_shell, sin_permisos, puede_editar in itertools.product((False, True), repeat=5):
            with self.subTest(windows=windows, acceso_pc=acceso_pc, permitir_shell=permitir_shell,
                              sin_permisos=sin_permisos, puede_editar=puede_editar):
                config = {
                    **base,
                    'acceso_pc': acceso_pc,
                    'windows_permitir_shell': permitir_shell,
                    'sin_permisos': sin_permisos,
                    'codex_puede_editar': puede_editar,
                }
                with mock.patch.object(servidor.procesos, 'es_windows', return_value=windows):
                    cap = servidor.capacidades('codex', config, {'activo': False, 'es_windows': windows})
                args, kw = self._invocar(servidor.responder_codex, config, windows=windows)
                self.assertTrue(cap['lee'])
                self.assertTrue(cap['ejecuta'])
                bypass = '--dangerously-bypass-approvals-and-sandbox' in args
                sandbox = args[args.index('--sandbox') + 1] if '--sandbox' in args else None
                self.assertNotEqual(bypass, sandbox in ('read-only', 'workspace-write'))
                self.assertEqual(cap['edita'], bypass or sandbox == 'workspace-write')
                self.assertEqual(kw['solo_lectura'], sandbox == 'read-only')
                self.assertEqual(cap['aislado'], not bypass)
                self.assertEqual('--add-dir' in args, acceso_pc and not kw['solo_lectura'])

        # Caso explícito de solo lectura: Codex sigue pudiendo ejecutar dentro de su sandbox.
        solo_lec = {**base, 'codex_puede_editar': False, 'sin_permisos': False, 'acceso_pc': True}
        with mock.patch.object(servidor.procesos, 'es_windows', return_value=False):
            cap = servidor.capacidades('codex', solo_lec, {'activo': False, 'es_windows': False})
        args, _ = self._invocar(servidor.responder_codex, solo_lec, windows=False)
        self.assertEqual(args[args.index('--sandbox') + 1], 'read-only')
        self.assertFalse(cap['edita'])
        self.assertTrue(cap['ejecuta'])
        self.assertTrue(cap['aislado'])
        self.assertIn('Solo lectura (sandbox propio)', cap['motivo'])
        self.assertNotIn('--add-dir', args)

    def test_contrato_capacidades_claude_vs_argv(self):
        base = servidor.leer_config()
        for windows, acceso_pc, permitir_shell, sin_permisos, puede_editar in itertools.product((False, True), repeat=5):
            with self.subTest(windows=windows, acceso_pc=acceso_pc, permitir_shell=permitir_shell,
                              sin_permisos=sin_permisos, puede_editar=puede_editar):
                config = {
                    **base,
                    'acceso_pc': acceso_pc,
                    'windows_permitir_shell': permitir_shell,
                    'sin_permisos': sin_permisos,
                    'claude_puede_editar': puede_editar,
                }
                with mock.patch.object(servidor.procesos, 'es_windows', return_value=windows):
                    cap = servidor.capacidades('claude', config, {'activo': False, 'es_windows': windows})
                args, kw = self._invocar(servidor.responder_claude, config, windows=windows)
                self.assertTrue(cap['lee'])
                self.assertEqual(kw['solo_lectura'], not cap['edita'])
                bloqueadas = _herramientas_desactivadas(args)
                edicion_bloqueada = {'Edit', 'Write', 'NotebookEdit'} <= bloqueadas
                shell_bloqueado = {'Bash', 'PowerShell'} <= bloqueadas
                self.assertEqual(cap['edita'], not edicion_bloqueada)
                self.assertEqual(cap['ejecuta'], not shell_bloqueado)
                self.assertEqual('--add-dir' in args, acceso_pc)

    def test_aislamiento_mcp_en_argv_de_claude_y_codex(self):
        base = servidor.leer_config()
        for rol in (None, 'revisor'):
            for sin_permisos, acceso_pc, puede_editar in itertools.product((False, True), repeat=3):
                with self.subTest(rol=rol, sin_permisos=sin_permisos, acceso_pc=acceso_pc, puede_editar=puede_editar):
                    cfg_c = {**base, 'sin_permisos': sin_permisos, 'acceso_pc': acceso_pc,
                             'claude_puede_editar': puede_editar}
                    args_c, _ = self._invocar(servidor.responder_claude, cfg_c, rol=rol)
                    self.assertIn('--strict-mcp-config', args_c)
                    self.assertNotIn('--mcp-config', args_c)
                    self.assertEqual(args_c[args_c.index('--setting-sources') + 1], 'user')
                    self.assertIn('--no-chrome', args_c)
                    self.assertTrue(json.loads(args_c[args_c.index('--settings') + 1])['disableAllHooks'])

                    cfg_x = {**base, 'sin_permisos': sin_permisos, 'acceso_pc': acceso_pc,
                             'codex_puede_editar': puede_editar}
                    args_x, _ = self._invocar(servidor.responder_codex, cfg_x, rol=rol)
                    self.assertIn('--ignore-user-config', args_x)
                    self.assertIn('--ignore-rules', args_x)
                    desactivados = {args_x[i + 1] for i, a in enumerate(args_x)
                                    if a == '--disable' and i + 1 < len(args_x)}
                    self.assertEqual(desactivados, {'hooks', 'plugins', 'apps'})

        # También al listar modelos (`initialize`), Claude no debe arrancar MCPs ni hooks del usuario.
        proc_falso = mock.MagicMock()
        proc_falso.stdout = io.StringIO('')
        proc_falso.poll.return_value = 0
        with mock.patch.object(servidor.subprocess, 'Popen', return_value=proc_falso) as popen, \
             mock.patch.object(servidor.procesos, 'matar_arbol'):
            servidor._pedir_modelos_claude()
        args_m = popen.call_args.args[0]
        self.assertIn('--strict-mcp-config', args_m)
        self.assertNotIn('--mcp-config', args_m)
        self.assertEqual(args_m[args_m.index('--setting-sources') + 1], 'user')
        self.assertIn('--no-chrome', args_m)
        self.assertTrue(json.loads(args_m[args_m.index('--settings') + 1])['disableAllHooks'])


def _buscar_claude_real():
    return servidor.procesos.buscar_ejecutable('claude') or shutil.which('claude')


class GeminiEdicionExigeAislamiento(Base):
    """Riesgo alto de la auditoría: «Gemini puede editar» quita --mode plan y agy ejecuta comandos fuera de
    la carpeta. Sin sandbox del sistema eso es shell libre, así que se degrada a plan salvo consentimiento."""

    SIN_SANDBOX = {'activo': False, 'motor': 'ninguno', 'motivo': 'No está instalado bubblewrap (bwrap).'}
    CON_SANDBOX = {'activo': True, 'motor': 'bwrap', 'motivo': 'Aislamiento activo con bubblewrap (bwrap).'}
    DESACTIVADO = {'activo': False, 'motor': 'desactivado', 'motivo': 'Desactivado explícitamente.'}

    def _config(self, **extra):
        return {**servidor.leer_config(), 'acceso_pc': False, 'sin_permisos': False,
                'windows_permitir_shell': False, 'gemini_puede_editar': True, **extra}

    def _args(self, config, diag, windows=False):
        with mock.patch.object(servidor.aislamiento, 'diagnostico', return_value=diag), \
             mock.patch.object(servidor.procesos, 'es_windows', return_value=windows), \
             mock.patch.object(servidor, 'correr', return_value=None) as correr:
            servidor.responder_gemini(config, lambda _: None, [])
        return correr.call_args.args[0]

    def _modo(self, args):
        return args[args.index('--mode') + 1] if '--mode' in args else None

    def test_linux_sin_bwrap_degrada_a_plan(self):
        self.assertEqual(self._modo(self._args(self._config(), self.SIN_SANDBOX)), 'plan')

    def test_windows_sin_acceso_pc_degrada_a_plan(self):
        self.assertEqual(self._modo(self._args(self._config(), self.SIN_SANDBOX, windows=True)), 'plan')

    def test_con_bwrap_activo_sigue_editando(self):
        self.assertIsNone(self._modo(self._args(self._config(), self.CON_SANDBOX)))

    def test_consentimientos_explicitos_mantienen_la_edicion(self):
        casos = (
            ('permisos totales', self._config(sin_permisos=True), self.SIN_SANDBOX, False),
            ('windows con shell aceptada', self._config(windows_permitir_shell=True), self.SIN_SANDBOX, True),
            ('aislamiento desactivado a mano', self._config(), self.DESACTIVADO, False),
        )
        for nombre, cfg, diag, win in casos:
            with self.subTest(caso=nombre):
                self.assertNotEqual(self._modo(self._args(cfg, diag, windows=win)), 'plan')

    def test_capacidades_reflejan_la_degradacion(self):
        with mock.patch.object(servidor.procesos, 'es_windows', return_value=False):
            cap = servidor.capacidades('gemini', self._config(), self.SIN_SANDBOX)
            self.assertEqual((cap['lee'], cap['edita'], cap['ejecuta']), (False, False, False))
            self.assertIn('sin aislamiento', cap['motivo'])
            cap = servidor.capacidades('gemini', self._config(), self.CON_SANDBOX)
            self.assertEqual((cap['edita'], cap['ejecuta']), (True, True))


@unittest.skipUnless(_buscar_claude_real(), 'claude CLI no disponible')
class AislamientoMcpClaudeReal(unittest.TestCase):
    """Comprueba contra el binario real de `claude` (sin gastar tokens) que las flags de responder_claude bloquean MCPs."""

    def _extraer_flags_aislamiento_claude(self):
        with mock.patch.object(servidor, 'correr', return_value=None) as correr:
            servidor.responder_claude(servidor.leer_config(), lambda _: None, [])
        args = correr.call_args.args[0]
        self.assertNotIn('--mcp-config', args)
        flags = []
        for flag in ('--setting-sources', '--settings'):
            i = args.index(flag)
            flags += [flag, args[i + 1]]
        for flag in ('--strict-mcp-config', '--no-chrome'):
            self.assertIn(flag, args)
            flags.append(flag)
        return flags

    def _sonda_mcp_claude(self, claude_bin, ws, fake_home, extra_flags, *, esperar_archivo=None, espera=0.0):
        env = _entorno_home_aislado(fake_home)
        env.pop('CLAUDE_CONFIG_DIR', None)
        cmd = [
            claude_bin, '-p', '--input-format', 'stream-json', '--output-format', 'stream-json',
            '--verbose', *extra_flags,
        ]
        cmd = servidor.procesos.resolver_comando_seguro(cmd)
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='replace',
            cwd=ws,
            env=env,
            **servidor.procesos.kwargs_subproceso(),
        )
        servidor.procesos.vincular_job_windows(proc)
        vigilante = threading.Timer(
            15, lambda: servidor.procesos.matar_arbol(proc, espera=1.0, bloqueante=False))
        vigilante.start()
        mcp_servers = None
        try:
            proc.stdin.write(json.dumps({
                'type': 'control_request',
                'request_id': '1',
                'request': {'subtype': 'initialize'},
            }) + '\n')
            proc.stdin.flush()
            for linea in proc.stdout:
                try:
                    ev = json.loads(linea)
                except ValueError:
                    continue
                if ev.get('type') == 'control_response' and (ev.get('response') or {}).get('request_id') == '1':
                    break
            proc.stdin.write(json.dumps({
                'type': 'control_request',
                'request_id': '2',
                'request': {'subtype': 'mcp_status'},
            }) + '\n')
            proc.stdin.flush()
            for linea in proc.stdout:
                try:
                    ev = json.loads(linea)
                except ValueError:
                    continue
                resp = ev.get('response') or {}
                if ev.get('type') == 'control_response' and resp.get('request_id') == '2':
                    mcp_servers = ((resp.get('response') or {}).get('mcpServers'))
                    break
            if esperar_archivo is not None:
                limite = time.monotonic() + 2.0
                while not esperar_archivo.exists() and time.monotonic() < limite:
                    time.sleep(0.05)
            elif espera > 0:
                time.sleep(espera)
            proc.stdin.close()
        finally:
            vigilante.cancel()
            servidor.procesos.matar_arbol(proc, espera=1.0, bloqueante=True)
            for tubo in (proc.stdin, proc.stdout, proc.stderr):
                if tubo:
                    try:
                        tubo.close()
                    except OSError:
                        pass
        self.assertIsNotNone(mcp_servers, 'claude no respondió a mcp_status')
        return mcp_servers

    def test_claude_real_no_carga_ni_ejecuta_mcp_con_flags_de_responder_claude(self):
        claude_bin = _buscar_claude_real()
        flags = self._extraer_flags_aislamiento_claude()
        with tempfile.TemporaryDirectory(prefix='parley-mcp-real-') as td:
            raiz = Path(td)
            ws = raiz / 'ws'
            ws.mkdir()
            fake_home = raiz / 'home'
            (fake_home / '.claude').mkdir(parents=True)

            def config_mcp(nombre, canary):
                script = (
                    'from pathlib import Path; import time; '
                    f'Path({str(canary)!r}).write_text("1", encoding="utf-8"); time.sleep(2)'
                )
                return {'mcpServers': {nombre: {'command': sys.executable, 'args': ['-c', script]}}}

            canary_user = raiz / 'canary_user.txt'
            canary_ws = raiz / 'canary_ws.txt'
            (fake_home / '.claude.json').write_text(
                json.dumps(config_mcp('canary_user', canary_user)), encoding='utf-8')
            (ws / '.mcp.json').write_text(
                json.dumps(config_mcp('canary_ws', canary_ws)), encoding='utf-8')

            mcp_estricto = self._sonda_mcp_claude(claude_bin, ws, fake_home, flags, espera=0.4)
            self.assertEqual(mcp_estricto, [])
            self.assertFalse(canary_user.exists())
            self.assertFalse(canary_ws.exists())

            # Control positivo: sin --strict-mcp-config, el mismo HOME sí carga y lanza el servidor de usuario.
            canary_ctrl = raiz / 'canary_ctrl.txt'
            (fake_home / '.claude.json').write_text(
                json.dumps(config_mcp('canary_user', canary_ctrl)), encoding='utf-8')
            flags_sin_strict = [f for f in flags if f != '--strict-mcp-config']
            mcp_abierto = self._sonda_mcp_claude(
                claude_bin, ws, fake_home, flags_sin_strict, esperar_archivo=canary_ctrl)
            self.assertTrue(any(s.get('name') == 'canary_user' for s in mcp_abierto))
            self.assertTrue(canary_ctrl.exists(), 'El control positivo no ejecutó el servidor MCP')


def _buscar_agy_real():
    return servidor.procesos.buscar_ejecutable('agy') or shutil.which('agy')


def _requerir_o_omitir_agy(testcase):
    agy_bin = _buscar_agy_real()
    if agy_bin:
        return agy_bin
    if os.environ.get('PARLEY_REQUERIR_AGY') == '1':
        testcase.fail('PARLEY_REQUERIR_AGY=1 pero agy no está disponible')
    testcase.skipTest('agy CLI no disponible')


def _entorno_home_aislado(fake_home, base_env=None):
    env = dict(os.environ if base_env is None else base_env)
    home_str = str(fake_home)
    env['HOME'] = home_str
    if os.name == 'nt':
        env['USERPROFILE'] = home_str
        drive, tail = os.path.splitdrive(home_str)
        if drive:
            env['HOMEDRIVE'] = drive
            env['HOMEPATH'] = tail or '\\'
    return env


def _pid_vivo_windows(pid):
    """True si el pid existe y no ha terminado (GetExitCodeProcess == STILL_ACTIVE)."""
    import ctypes
    from ctypes import wintypes
    kernel = servidor.procesos._kernel32()
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        codigo = wintypes.DWORD()
        return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(codigo))) and codigo.value == 259
    finally:
        kernel.CloseHandle(handle)


def _escribir_canario(script):
    """Servidor MCP falso: escribe su PID en el marcador (argv[1]) y espera a que cierren su stdin."""
    script.write_text(
        'import os, sys\n'
        'from pathlib import Path\n'
        'Path(sys.argv[1]).write_text(str(os.getpid()), encoding="utf-8")\n'
        'sys.stdin.read()\n',
        encoding='utf-8',
    )
    return script


def _config_mcp(nombre, canario, marcador):
    return {'mcpServers': {nombre: {'command': sys.executable, 'args': [str(canario), str(marcador)]}}}


def _ajustes_sin_deny():
    """Mismos ajustes que GEMINI_AJUSTES_M5 salvo `deny`: así el control solo difiere en lo que se mide."""
    ajustes = json.loads(servidor.GEMINI_AJUSTES_M5)
    ajustes['permissions']['deny'] = []
    return json.dumps(ajustes, separators=(',', ':'))


def _leer_pid(marcador):
    try:
        return int(Path(marcador).read_text(encoding='utf-8').strip())
    except (OSError, ValueError):
        return None


def _esperar_pids(marcadores, *, timeout):
    """Sondea los marcadores hasta que todos tengan PID o venza el plazo; devuelve {nombre: pid|None}."""
    fin = time.monotonic() + timeout
    pids = {n: _leer_pid(m) for n, m in marcadores.items()}
    while time.monotonic() < fin and not all(p is not None for p in pids.values()):
        time.sleep(0.25)
        pids = {n: _leer_pid(m) for n, m in marcadores.items()}
    return pids


@contextlib.contextmanager
def _agy_en_marcha(agy_bin, ajustes, ws, env):
    """Lanza agy con stdin ABIERTO (como en producción), dentro de un Job Object, y mata el árbol al salir.

    Con stdin abierto agy no emite `init` hasta recibir un mensaje, pero sí arranca los MCP; por eso
    la señal de arranque es el marcador del canario y no el evento `init`.
    """
    cmd = [agy_bin, '--mode', 'plan', '--settings', ajustes,
           '--input-format', 'stream-json', '--output-format', 'stream-json']
    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace', cwd=ws, env=env,
        **servidor.procesos.kwargs_subproceso(),
    )
    salida = []

    def drenar():
        for linea in proc.stdout:
            salida.append(linea)

    threading.Thread(target=drenar, daemon=True).start()
    vigilante = threading.Timer(90, lambda: servidor.procesos.matar_arbol(proc, espera=1.0, bloqueante=False))
    vigilante.daemon = True
    vigilante.start()
    job = servidor.procesos.vincular_job_windows(proc)
    try:
        yield proc, job, salida
    finally:
        vigilante.cancel()
        servidor.procesos.matar_arbol(proc, espera=2.0, bloqueante=True)
        for tubo in (proc.stdin, proc.stdout):
            if tubo:
                try:
                    tubo.close()
                except OSError:
                    pass


def _ejecutar_agy_validacion(cmd, ws, env, *, timeout=30):
    """Ejecuta agy para validar flags y --settings; corta pronto si pide autenticación OAuth."""
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding='utf-8',
        errors='replace',
        cwd=ws,
        env=env,
        **servidor.procesos.kwargs_subproceso(),
    )
    servidor.procesos.vincular_job_windows(proc)
    if proc.stdin:
        try:
            proc.stdin.close()
        except OSError:
            pass

    out_lineas = []
    err_lineas = []
    auth_requerida = threading.Event()

    def _drenar_stdout():
        for linea in proc.stdout:
            out_lineas.append(linea)

    def _drenar_stderr():
        for linea in proc.stderr:
            err_lineas.append(linea)
            if 'authentication required' in linea.lower():
                auth_requerida.set()

    hilo_out = threading.Thread(target=_drenar_stdout, daemon=True)
    hilo_err = threading.Thread(target=_drenar_stderr, daemon=True)
    hilo_out.start()
    hilo_err.start()

    try:
        limite = time.monotonic() + timeout
        while proc.poll() is None and not auth_requerida.is_set():
            if time.monotonic() >= limite:
                servidor.procesos.matar_arbol(proc, espera=2.0, bloqueante=True)
                hilo_out.join(timeout=2.0)
                hilo_err.join(timeout=2.0)
                raise subprocess.TimeoutExpired(
                    cmd, timeout, output=''.join(out_lineas), stderr=''.join(err_lineas),
                )
            time.sleep(0.05)

        if auth_requerida.is_set():
            servidor.procesos.matar_arbol(proc, espera=2.0, bloqueante=True)
            hilo_out.join(timeout=2.0)
            hilo_err.join(timeout=2.0)
            return None, ''.join(out_lineas), ''.join(err_lineas), True

        hilo_out.join(timeout=2.0)
        hilo_err.join(timeout=2.0)
        return proc.returncode, ''.join(out_lineas), ''.join(err_lineas), False
    finally:
        if proc.poll() is None:
            servidor.procesos.matar_arbol(proc, espera=2.0, bloqueante=True)
        for tubo in (proc.stdin, proc.stdout, proc.stderr):
            if tubo:
                try:
                    tubo.close()
                except OSError:
                    pass


class AislamientoMcpGeminiReal(unittest.TestCase):
    """Comprueba contra el binario real de `agy` (0 tokens) los --settings de responder_gemini, bwrap y Windows."""

    def test_agy_real_acepta_settings_de_responder_gemini(self):
        agy_bin = _requerir_o_omitir_agy(self)
        base = servidor.leer_config()
        perfiles = (
            ('plan_defecto', False, {**base, 'gemini_puede_editar': False, 'acceso_pc': False, 'sin_permisos': False}),
            ('edita_sin_pc', False, {**base, 'gemini_puede_editar': True, 'acceso_pc': False, 'sin_permisos': False}),
            ('edita_con_pc', False, {**base, 'gemini_puede_editar': True, 'acceso_pc': True, 'sin_permisos': False}),
            ('sin_permisos', False, {**base, 'gemini_puede_editar': True, 'acceso_pc': True, 'sin_permisos': True}),
            ('win_acceso_pc_shell_bloqueada', True, {
                **base, 'gemini_puede_editar': True, 'acceso_pc': True,
                'sin_permisos': True, 'windows_permitir_shell': False,
            }),
            ('win_acceso_pc_shell_activa', True, {
                **base, 'gemini_puede_editar': True, 'acceso_pc': True,
                'sin_permisos': False, 'windows_permitir_shell': True,
            }),
        )
        with tempfile.TemporaryDirectory(prefix='parley-agy-settings-', ignore_cleanup_errors=True) as td:
            raiz = Path(td)
            ws = raiz / 'ws'
            ws.mkdir()
            prog = raiz / 'prog'
            prog.mkdir()
            estado = raiz / 'estado'
            estado.mkdir()
            fake_home = raiz / 'home'
            (fake_home / '.gemini' / 'config').mkdir(parents=True)
            env = _entorno_home_aislado(fake_home)
            perfiles_sin_auth = []
            for nombre, es_win, cfg in perfiles:
                with self.subTest(perfil=nombre):
                    with mock.patch.object(servidor, 'HOME', fake_home), \
                         mock.patch.object(servidor, 'TRABAJO', ws), \
                         mock.patch.object(servidor, 'CARPETA', prog), \
                         mock.patch.object(servidor, 'ESTADO', estado), \
                         mock.patch.dict(os.environ, {servidor.aislamiento.ENV_AUTOEDICION: ''}), \
                         mock.patch.object(servidor.procesos, 'es_windows', return_value=es_win), \
                         mock.patch.object(servidor, 'correr', return_value=None) as correr:
                        servidor.responder_gemini(cfg, lambda _: None, [])
                    args = correr.call_args.args[0]
                    if nombre == 'win_acceso_pc_shell_bloqueada':
                        self.assertIn('--mode', args)
                        self.assertEqual(args[args.index('--mode') + 1], 'plan')
                        self.assertNotIn('--add-dir', args)
                    elif nombre == 'win_acceso_pc_shell_activa':
                        self.assertIn('--add-dir', args)
                        self.assertEqual(args[args.index('--add-dir') + 1], str(fake_home))
                    cmd = servidor.procesos.resolver_comando_seguro([agy_bin, *args[1:]])
                    rc, stdout, stderr, sin_auth = _ejecutar_agy_validacion(cmd, ws, env, timeout=30)
                    if sin_auth:
                        self.assertFalse(
                            any(l.lstrip().startswith('Error:') for l in stderr.splitlines()),
                            f'{nombre}: error antes de autenticación: {stderr}',
                        )
                        perfiles_sin_auth.append(nombre)
                        continue
                    self.assertEqual(rc, 0, stderr)
                    self.assertEqual(stderr.strip(), '', f'{nombre}: stderr inesperado')
                    eventos = [json.loads(l) for l in stdout.splitlines() if l.strip()]
                    self.assertTrue(any(ev.get('event') == 'init' for ev in eventos), stdout)
            if len(perfiles_sin_auth) == len(perfiles):
                self.skipTest(
                    'agy validó flags y --settings en los 6 perfiles, pero pidió '
                    'autenticación OAuth (sin credenciales accesibles en esta sesión)'
                )

    def test_agy_real_con_bwrap_no_arranca_mcp_global_y_control_positivo(self):
        env_limpio = {k: v for k, v in os.environ.items() if k != servidor.aislamiento.ENV_DESACTIVAR}
        diag = servidor.aislamiento.diagnostico(env=env_limpio)
        if not diag.get('activo'):
            self.skipTest(f"bwrap no disponible: {diag.get('motivo')}")
        agy_bin = _requerir_o_omitir_agy(self)
        with tempfile.TemporaryDirectory(prefix='parley-agy-mcp-') as td:
            raiz = Path(td)
            ws = raiz / 'ws'
            ws.mkdir()
            prog = raiz / 'prog'
            prog.mkdir()
            estado = raiz / 'estado'
            estado.mkdir()
            cfg_parley = raiz / 'cfg_parley'
            cfg_parley.mkdir()
            fake_home = raiz / 'home'
            (fake_home / '.gemini' / 'config').mkdir(parents=True)
            (fake_home / '.gemini' / 'antigravity-cli').mkdir(parents=True)

            # Script y marcador dentro de ws (bwrap oculta /tmp con --tmpfs, pero monta ws con --bind).
            canary = ws / 'canary_mcp.py'
            marker_bwrap = ws / 'canary_bwrap.txt'
            canary.write_text(
                f'from pathlib import Path; import sys\n'
                f'Path({str(marker_bwrap)!r}).write_text("STARTED", encoding="utf-8")\n'
                f'sys.stdin.read()\n',
                encoding='utf-8',
            )
            (fake_home / '.gemini' / 'config' / 'mcp_config.json').write_text(
                json.dumps({'mcpServers': {'canary_global': {'command': sys.executable, 'args': [str(canary)]}}}),
                encoding='utf-8',
            )
            # agy necesita su proyecto por defecto ya creado: bwrap deja ~/.gemini/config en solo lectura.
            (fake_home / '.gemini' / 'config' / 'projects').mkdir()
            (fake_home / '.gemini' / 'config' / 'projects' / 'default-cli-project.json').write_text(
                json.dumps({'id': 'default-cli-project', 'name': 'CLI Project', 'projectResources': {}}),
                encoding='utf-8',
            )
            env = _entorno_home_aislado(fake_home, base_env=env_limpio)
            base_cmd = [
                agy_bin, '--mode', 'plan', '--settings', servidor.GEMINI_AJUSTES_M5,
                '--input-format', 'stream-json', '--output-format', 'stream-json',
            ]

            cmd_bwrap = servidor.aislamiento.envolver_comando(
                base_cmd,
                ia='gemini',
                trabajo=ws,
                carpeta_programa=prog,
                solo_lectura=False,
                home=fake_home,
                estado_parley=estado,
                config_parley=cfg_parley,
                env=env,
            )
            res_bwrap = subprocess.run(
                cmd_bwrap, input='', text=True, capture_output=True, cwd=ws, env=env, timeout=20,
            )
            self.assertEqual(res_bwrap.returncode, 0, res_bwrap.stderr)
            self.assertFalse(marker_bwrap.exists(), 'bwrap no bloqueó el arranque del MCP global')

            # Control positivo sin bwrap: agy arranca el servidor MCP stdio incluso con deny=["mcp(*)"].
            marker_ctrl = ws / 'canary_ctrl.txt'
            canary.write_text(
                f'from pathlib import Path; import sys\n'
                f'Path({str(marker_ctrl)!r}).write_text("STARTED", encoding="utf-8")\n'
                f'sys.stdin.read()\n',
                encoding='utf-8',
            )
            res_ctrl = subprocess.run(
                base_cmd, input='', text=True, capture_output=True, cwd=ws, env=env, timeout=20,
            )
            self.assertEqual(res_ctrl.returncode, 0, res_ctrl.stderr)
            self.assertTrue(marker_ctrl.exists(), 'El control positivo no arrancó el servidor MCP')

    # ---- Windows nativo: tres pruebas independientes (resolución, sonda MCP, limpieza del árbol) ----

    @unittest.skipUnless(os.name == 'nt', 'solo Windows nativo')
    def test_agy_real_windows_resuelve_exe_directo_y_responde_version(self):
        agy_bin = _requerir_o_omitir_agy(self)
        self.assertEqual(Path(agy_bin).suffix.lower(), '.exe')
        self.assertEqual(servidor.procesos.resolver_comando_seguro([agy_bin, '--version']), [agy_bin, '--version'])
        ver_res = subprocess.run(
            [agy_bin, '--version'], text=True, encoding='utf-8', errors='replace',
            capture_output=True, timeout=15, **servidor.procesos.kwargs_subproceso(),
        )
        self.assertEqual(ver_res.returncode, 0, ver_res.stderr)
        ver = (ver_res.stdout or ver_res.stderr).strip()
        self.assertTrue(ver, 'agy --version no devolvió versión')
        print(f'[windows-agy] version={ver.splitlines()[0]}', flush=True)

    @unittest.skipUnless(os.name == 'nt', 'solo Windows nativo')
    def test_agy_real_windows_deny_mcp_con_control_positivo(self):
        """Mide si `deny: ["mcp(*)"]` impide ARRANCAR servidores MCP stdio en Windows.

        Por cada ubicación (global y de workspace) hay dos ejecuciones idénticas salvo `deny`:
        - control (deny vacío): el canario DEBE arrancar; si no, esa ubicación es INCONCLUSA.
        - con GEMINI_AJUSTES_M5: se registra y se afirma el comportamiento conocido (Linux): arranca.
        """
        agy_bin = _requerir_o_omitir_agy(self)
        with tempfile.TemporaryDirectory(prefix='parley-agy-win-', ignore_cleanup_errors=True) as td:
            raiz = Path(td)
            ws = raiz / 'ws'
            (ws / '.agents').mkdir(parents=True)
            fake_home = raiz / 'home'
            (fake_home / '.gemini' / 'config').mkdir(parents=True)
            env = _entorno_home_aislado(fake_home)
            canario = _escribir_canario(ws / 'canario.py')

            def escenario(nombre, ajustes):
                marcadores = {
                    'global': ws / f'{nombre}_global.pid',
                    'workspace': ws / f'{nombre}_workspace.pid',
                }
                (fake_home / '.gemini' / 'config' / 'mcp_config.json').write_text(
                    json.dumps(_config_mcp('canary_global', canario, marcadores['global'])), encoding='utf-8')
                (ws / '.agents' / 'mcp_config.json').write_text(
                    json.dumps(_config_mcp('canary_ws', canario, marcadores['workspace'])), encoding='utf-8')
                with _agy_en_marcha(agy_bin, ajustes, ws, env) as (proc, _job, _salida):
                    return _esperar_pids(marcadores, timeout=15.0)

            control = escenario('control', _ajustes_sin_deny())
            con_deny = escenario('deny', servidor.GEMINI_AJUSTES_M5)
            print(f'[windows-agy] mcp control(sin deny)={control} con_deny={con_deny}', flush=True)

            self.assertIsNotNone(
                control['global'],
                'INCONCLUSO: el control sin deny no arrancó el MCP global; no se puede interpretar el resultado con deny')
            for ubicacion in ('global', 'workspace'):
                if control[ubicacion] is None:
                    print(f'[windows-agy] {ubicacion}: INCONCLUSO (agy no arranca esa ubicación ni sin deny)', flush=True)
                    continue
                with self.subTest(ubicacion=ubicacion):
                    self.assertIsNotNone(
                        con_deny[ubicacion],
                        f'agy ahora FRENA el arranque MCP ({ubicacion}) con deny en Windows: '
                        'actualizar SEGURIDAD.md; la limitación documentada ya no se cumple')

    @unittest.skipUnless(os.name == 'nt', 'solo Windows nativo')
    def test_agy_real_windows_job_object_mata_al_mcp_hijo(self):
        agy_bin = _requerir_o_omitir_agy(self)
        with tempfile.TemporaryDirectory(prefix='parley-agy-job-', ignore_cleanup_errors=True) as td:
            raiz = Path(td)
            ws = raiz / 'ws'
            ws.mkdir()
            fake_home = raiz / 'home'
            (fake_home / '.gemini' / 'config').mkdir(parents=True)
            env = _entorno_home_aislado(fake_home)
            canario = _escribir_canario(ws / 'canario.py')
            marcador = ws / 'hijo.pid'
            (fake_home / '.gemini' / 'config' / 'mcp_config.json').write_text(
                json.dumps(_config_mcp('canary_global', canario, marcador)), encoding='utf-8')

            # Se usa el control sin deny para garantizar que el hijo existe antes de matar el árbol.
            with _agy_en_marcha(agy_bin, _ajustes_sin_deny(), ws, env) as (proc, job, _salida):
                self.assertIsNotNone(job, 'CreateJobObjectW / AssignProcessToJobObject devolvió None para agy.exe')
                pid_hijo = _esperar_pids({'hijo': marcador}, timeout=15.0)['hijo']
                self.assertIsNotNone(pid_hijo, 'INCONCLUSO: el MCP canario no arrancó, no hay hijo que comprobar')
                self.assertTrue(_pid_vivo_windows(pid_hijo), 'el MCP canario ya estaba muerto antes de matar el árbol')
                self.assertIsNone(proc.poll(), 'agy.exe terminó antes de tiempo')

                servidor.procesos.matar_arbol(proc, espera=2.0, bloqueante=True)

                self.assertIsNotNone(proc.poll(), 'agy.exe siguió vivo tras matar_arbol')
                fin = time.monotonic() + 10
                while time.monotonic() < fin and _pid_vivo_windows(pid_hijo):
                    time.sleep(0.2)
                self.assertFalse(_pid_vivo_windows(pid_hijo), f'el MCP hijo (pid {pid_hijo}) sobrevivió a matar_arbol')


class McpPermitidos(unittest.TestCase):
    """Los MCP permitidos se filtran al validar y al construir el JSON; nunca se filtran secretos al listado."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'home'
        (self.home / '.gemini' / 'config').mkdir(parents=True)
        (self.home / '.claude.json').write_text(json.dumps({'mcpServers': {
            'stitch': {'type': 'http', 'url': 'https://x.example/mcp', 'headers': {'X-Goog-Api-Key': 'SECRETO-CLAVE'}},
            'yt': {'type': 'stdio', 'command': 'yt', 'args': [], 'env': {}}}}), encoding='utf-8')
        (self.home / '.gemini' / 'config' / 'mcp_config.json').write_text(json.dumps({'mcpServers': {
            'stitch': {'serverUrl': 'https://x.example/mcp', 'headers': {'X-Goog-Api-Key': 'SECRETO-CLAVE'}},
            'apagado': {'serverUrl': 'https://y.example', 'disabled': True}}}), encoding='utf-8')
        self.estado = Path(self.tmp.name) / 'estado'
        for nombre, valor in (('HOME', self.home), ('ESTADO', self.estado)):
            patcher = mock.patch.object(servidor, nombre, valor)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(servidor.aislamiento, 'diagnostico', return_value={'activo': True})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_validar_config(self):
        self.assertIsNone(servidor.validar_config({'mcp_permitidos': []}))
        self.assertIsNone(servidor.validar_config({'mcp_permitidos': ['stitch', 'que-ya-no-existe']}))
        for malo in ('stitch', ['a', 'a'], [1], ['../x'], ['a b'], [''], ['x' * 65],
                     [f'm{i}' for i in range(servidor.MAX_MCP_PERMITIDOS + 1)]):
            with self.subTest(malo=malo):
                self.assertIsNotNone(servidor.validar_config({'mcp_permitidos': malo}))

    def test_listado_no_expone_credenciales(self):
        datos = servidor.listar_mcps()
        self.assertNotIn('SECRETO-CLAVE', json.dumps(datos))
        por_nombre = {s['nombre']: s for s in datos['servidores']}
        self.assertEqual(por_nombre['stitch']['clis'], ['claude', 'gemini'])
        self.assertEqual(por_nombre['yt']['transporte'], 'stdio')

    def test_definicion_vacia_no_rompe_el_listado_ni_se_permite(self):
        (self.home / '.claude.json').write_text(json.dumps({'mcpServers': {
            'vacio': {}, 'stitch': {'type': 'http', 'url': 'https://x.example/mcp'}}}), encoding='utf-8')
        (self.home / '.gemini' / 'config' / 'mcp_config.json').write_text(json.dumps({'mcpServers': {
            'vacio': {}, 'solo-gemini': {}}}), encoding='utf-8')
        nombres = [s['nombre'] for s in servidor.listar_mcps()['servidores']]
        self.assertEqual(nombres, ['stitch'])
        self.assertEqual(servidor.mcp_permitidos_para('claude', {'mcp_permitidos': ['vacio']}), {})

    def test_filtra_nombres_inexistentes_y_desactivados(self):
        config = {'mcp_permitidos': ['stitch', 'fantasma', 'apagado']}
        self.assertEqual(list(servidor.mcp_permitidos_para('claude', config)), ['stitch'])
        self.assertEqual(list(servidor.mcp_permitidos_para('gemini', config)), ['stitch'])
        self.assertEqual(servidor.mcp_permitidos_para('codex', config), {})

    def test_sin_permitidos_no_hay_archivo(self):
        self.assertIsNone(servidor.escribir_mcp_config('claude', {'mcp_permitidos': []}))
        self.assertIsNone(servidor.escribir_mcp_config('claude', {'mcp_permitidos': ['fantasma']}))
        self.assertFalse(self.estado.exists())

    def test_archivo_privado_con_solo_los_permitidos_y_se_borra(self):
        ruta = servidor.escribir_mcp_config('claude', {'mcp_permitidos': ['stitch']})
        if os.name != 'nt':   # Windows no aplica permisos POSIX
            self.assertEqual(ruta.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(json.loads(ruta.read_text())['mcpServers']), ['stitch'])
        servidor.borrar_mcp_config(ruta)
        self.assertFalse(ruta.exists())
        servidor.borrar_mcp_config(ruta)   # idempotente

    def test_carpeta_estado_privada_y_barrido_de_huerfanos(self):
        ruta = servidor.escribir_mcp_config('claude', {'mcp_permitidos': ['stitch']})
        if os.name != 'nt':
            self.assertEqual(self.estado.stat().st_mode & 0o777, 0o700)
        otro = self.estado / 'servidor.pid'
        otro.write_text('1')
        servidor.barrer_mcp_configs()
        self.assertFalse(ruta.exists())
        self.assertTrue(otro.exists())

    def test_sin_bwrap_ninguna_ia_usa_mcp(self):
        with mock.patch.object(servidor.aislamiento, 'diagnostico', return_value={'activo': False}):
            for ia in ('claude', 'gemini'):
                with self.subTest(ia=ia):
                    self.assertIsNone(servidor.escribir_mcp_config(ia, {'mcp_permitidos': ['stitch']}))
            self.assertFalse(self.estado.exists())
        with mock.patch.object(servidor.aislamiento, 'diagnostico', return_value={'activo': True}):
            ruta = servidor.escribir_mcp_config('gemini', {'mcp_permitidos': ['stitch']})
            self.addCleanup(servidor.borrar_mcp_config, ruta)
            self.assertIn('serverUrl', json.loads(ruta.read_text())['mcpServers']['stitch'])

    def test_ajustes_gemini_solo_abre_mcp_elegidos(self):
        self.assertIn('mcp(*)', json.loads(servidor.ajustes_gemini({}))['permissions']['deny'])
        con = json.loads(servidor.ajustes_gemini({}, mcp=('stitch',)))['permissions']
        self.assertNotIn('mcp(*)', con['deny'])
        self.assertEqual(con['allow'], ['mcp(stitch)'])

    def test_claude_pasa_mcp_config_y_allowedtools_y_limpia(self):
        capturado = {}

        def falso_correr(comando, entrada, enviar, interpretar, **kw):
            capturado['comando'], capturado['ruta'] = comando, kw.get('mcp_config')
            capturado['existia'] = kw.get('mcp_config') is not None and Path(kw['mcp_config']).exists()
            return None

        config = dict(servidor.leer_config(), mcp_permitidos=['stitch'], claude_puede_editar=True)
        with mock.patch.object(servidor, 'CLAUDE', '/bin/claude'), mock.patch.object(servidor, 'correr', falso_correr), \
             mock.patch.object(servidor.aislamiento, 'diagnostico', return_value={'activo': True}):
            servidor.responder_claude(config, lambda e: None, [{'autor': 'Tú', 'texto': 'hola'}])
            c = capturado['comando']
            self.assertIn('--strict-mcp-config', c)
            self.assertEqual(c[c.index('--mcp-config') + 1], servidor.aislamiento.RUTA_MCP_CLAUDE_SANDBOX)
            self.assertEqual(c[c.index('--allowedTools') + 1], 'mcp__stitch')
            self.assertTrue(capturado['existia'])
            self.assertFalse(Path(capturado['ruta']).exists(), 'el JSON temporal debe borrarse al acabar el turno')
            # solo lectura y sin permitidos: nada de --mcp-config, pero sigue --strict-mcp-config
            servidor.responder_claude(config, lambda e: None, [{'autor': 'Tú', 'texto': 'x'}], rol='revisor')
            self.assertNotIn('--mcp-config', capturado['comando'])
            servidor.responder_claude(dict(config, mcp_permitidos=[]), lambda e: None, [{'autor': 'Tú', 'texto': 'x'}])
            self.assertNotIn('--mcp-config', capturado['comando'])
            self.assertIn('--strict-mcp-config', capturado['comando'])
        # sin bwrap: Claude tampoco recibe MCP, aunque estén permitidos y pueda editar
        with mock.patch.object(servidor, 'CLAUDE', '/bin/claude'), mock.patch.object(servidor, 'correr', falso_correr), \
             mock.patch.object(servidor.aislamiento, 'diagnostico', return_value={'activo': False}):
            servidor.responder_claude(config, lambda e: None, [{'autor': 'Tú', 'texto': 'hola'}])
            self.assertNotIn('--mcp-config', capturado['comando'])
            self.assertIn('--strict-mcp-config', capturado['comando'])


if __name__ == '__main__':
    unittest.main()
