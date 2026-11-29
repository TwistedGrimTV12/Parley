"""Regresiones de permisos y del cierre; nunca envían señales reales."""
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
                self.assertEqual(json.loads(args[args.index('--settings') + 1]), {'permissions': {'allow': []}})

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
                with mock.patch.object(servidor.procesos, 'es_windows', return_value=windows):
                    cap = servidor.capacidades('gemini', config, {'activo': False, 'es_windows': windows})
                args, kw = self._invocar(servidor.responder_gemini, config, windows=windows)
                self.assertEqual(cap['lee'], cap['edita'])
                self.assertEqual(cap['edita'], cap['ejecuta'])
                en_plan = '--mode' in args and args[args.index('--mode') + 1] == 'plan'
                self.assertEqual(cap['edita'], not en_plan)
                self.assertEqual(kw['solo_lectura'], en_plan)
                bloqueada = windows and acceso_pc and not permitir_shell
                sin_sandbox = sin_permisos and not bloqueada
                self.assertEqual('--dangerously-skip-permissions' in args, sin_sandbox)
                if not sin_sandbox:
                    self.assertIn('--settings', args)
                    self.assertEqual(json.loads(args[args.index('--settings') + 1]), {'permissions': {'allow': []}})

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


@unittest.skipUnless(shutil.which('claude'), 'claude CLI no disponible')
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
        env = dict(os.environ)
        env['HOME'] = str(fake_home)
        env.pop('CLAUDE_CONFIG_DIR', None)
        cmd = [
            claude_bin, '-p', '--input-format', 'stream-json', '--output-format', 'stream-json',
            '--verbose', *extra_flags,
        ]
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
        claude_bin = shutil.which('claude')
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


if __name__ == '__main__':
    unittest.main()
