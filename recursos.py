"""Cuidado de los recursos del equipo de quien usa Parley (RAM, CPU, disco, GPU).

Tres perfiles que elige el usuario en Ajustes:
  - «ligero»      equipos justos o trabajo en paralelo: 1 proceso a la vez, prioridad mínima, pocos hilos.
  - «normal»      hasta 3 procesos según los núcleos, prioridad baja.
  - «sin_limites» no se toca nada (el comportamiento de antes).

Qué hace cada pieza:
  - `Cola`: tope de IAs locales (claude/agy) corriendo a la vez. Los turnos que sobran esperan en fila
    (FIFO), se pueden cancelar con ⏹ y avisan de su posición. El límite se lee en cada vuelta, así que
    cambiar de perfil se nota al instante.
  - Memoria: antes de lanzar un proceso se mira la RAM libre (/proc/meminfo, sin dependencias).
    Si falta, se avisa y el proceso sigue sin esperar.
  - `prefijo_prioridad`: antepone `nice` (e `ionice`) al comando. Se hace así y no con `preexec_fn`,
    que puede bloquearse tras un fork en un servidor con hilos.
  - `entorno_hilos` y `pauta_para_ia`: lo que lance la IA (ffmpeg, tests, builds, scripts de imagen)
    hereda topes de hilos y recibe la instrucción de ir secuencial y sin GPU salvo que se pida.
"""

import itertools
import os
import shutil
import sys
import threading
from contextlib import contextmanager

PERFILES_VALIDOS = ("ligero", "normal", "sin_limites")
SONDEO = 0.25             # cada cuánto se revisa si se canceló o cambió el límite de procesos

_IDLE_PRIORITY_CLASS = 0x00000040
_BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def _es_windows():
    return sys.platform == "win32" or os.name == "nt"


def perfil(nombre):
    """Valores del perfil (un nombre desconocido cae en el recomendado). El tope de procesos de «normal» se
    calcula con los núcleos del equipo: uno por cada 4, entre 1 y 3. En «sin_limites» todo vale 0 = sin tope."""
    if nombre not in PERFILES_VALIDOS:
        nombre = PERFIL_DEFECTO
    if nombre == "ligero":
        datos = {"procesos": 1, "ram_min_mb": 2048, "nice": 15, "ionice": ("3", None), "hilos": 2}
    elif nombre == "sin_limites":
        datos = {"procesos": 0, "ram_min_mb": 0, "nice": 0, "ionice": None, "hilos": 0}
    else:
        nucleos = os.cpu_count() or 1
        datos = {"procesos": min(3, max(1, nucleos // 4)), "ram_min_mb": 1536, "nice": 10,
                 "ionice": ("2", "7"), "hilos": 4}
    datos["nombre"] = nombre
    return datos


# ---------- memoria ----------

def _leer_meminfo():
    with open("/proc/meminfo", encoding="ascii", errors="replace") as f:
        return f.read()


def _memoria_windows_mb(campo="ullAvailPhys"):
    """RAM física disponible o total en MB mediante GlobalMemoryStatusEx (Windows, solo stdlib)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_uint64),
                ("ullAvailPhys", ctypes.c_uint64),
                ("ullTotalPageFile", ctypes.c_uint64),
                ("ullAvailPageFile", ctypes.c_uint64),
                ("ullTotalVirtual", ctypes.c_uint64),
                ("ullAvailVirtual", ctypes.c_uint64),
                ("ullAvailExtendedVirtual", ctypes.c_uint64),
            ]

        estado = _MEMORYSTATUSEX()
        estado.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(estado)):
            return int(getattr(estado, campo) // (1024 * 1024))
    except Exception:
        pass
    return None


def memoria_disponible_mb():
    """RAM disponible en MB (Linux vía /proc/meminfo, Windows vía GlobalMemoryStatusEx), o None."""
    if _es_windows():
        return _memoria_windows_mb()
    try:
        for linea in _leer_meminfo().splitlines():
            if linea.startswith("MemAvailable:"):
                return int(linea.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def memoria_total_mb():
    """RAM física total en MiB, o None si el sistema no la informa."""
    if _es_windows():
        return _memoria_windows_mb("ullTotalPhys")
    try:
        for linea in _leer_meminfo().splitlines():
            if linea.startswith("MemTotal:"):
                return int(linea.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def perfil_recomendado():
    total = memoria_total_mb()
    return "ligero" if total is not None and total <= 8192 else "normal"


PERFIL_DEFECTO = perfil_recomendado()


# ---------- prioridad, hilos y pauta para la IA ----------

def prefijo_prioridad(nombre):
    """Lista a anteponer al comando para bajarle la prioridad de CPU y de disco. [] en Windows o sin_limites."""
    if _es_windows():
        return []
    p = perfil(nombre)
    prefijo = []
    if p["ionice"]:
        ionice = shutil.which("ionice")
        if ionice:
            clase, nivel = p["ionice"]
            prefijo += [ionice, "-c", clase] + (["-n", nivel] if nivel else [])
    if p["nice"]:
        nice = shutil.which("nice")
        if nice:
            prefijo += [nice, "-n", str(p["nice"])]
    return prefijo


def creationflags_prioridad(nombre, *, es_windows=None):
    """Flags de prioridad de CPU para CreateProcess en Windows (0 en POSIX o sin_limites)."""
    win = _es_windows() if es_windows is None else bool(es_windows)
    if not win:
        return 0
    p = perfil(nombre)
    if p["nombre"] == "ligero":
        return _IDLE_PRIORITY_CLASS
    if p["nombre"] == "normal":
        return _BELOW_NORMAL_PRIORITY_CLASS
    return 0


def entorno_hilos(nombre):
    """Variables que las librerías numéricas, de imagen y de compilación respetan para no usar todos los núcleos."""
    n = perfil(nombre)["hilos"]
    if not n:
        return {}
    return {clave: str(n) for clave in (
        "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS", "RAYON_NUM_THREADS")}


def pauta_para_ia(nombre, libre_mb):
    """Texto para el prompt de las IAs: cómo trabajar sin saturar el equipo. "" en «sin_limites»."""
    p = perfil(nombre)
    if nombre == "sin_limites":
        return ""
    hilos = p["hilos"]
    texto = (
        "Cuida los recursos del equipo del usuario (RAM, CPU y GPU). Ejecuta los tests de forma secuencial "
        "(un solo worker, p. ej. Playwright con 1 worker y un único navegador abierto) y la suite completa solo "
        "al final. Limita los hilos de ffmpeg, compilaciones, builds y scripts de imagen, vídeo u ofimática "
        f"(p. ej. `-threads {hilos}`, `-j{hilos}`). No uses la GPU salvo que el usuario lo pida. "
        "No lances subagentes en paralelo y no dejes servidores ni navegadores abiertos al terminar.\n"
    )
    if libre_mb is not None and libre_mb < p["ram_min_mb"]:
        texto += (f"AHORA HAY POCA MEMORIA LIBRE (~{libre_mb} MB): evita procesos pesados (vídeo, imágenes grandes, "
                  f"navegadores, builds) y, si hace falta uno, avisa al usuario antes de lanzarlo.\n")
    return texto


# ---------- cola de procesos ----------

class Cola:
    """Tope de procesos simultáneos con fila FIFO. Hilo-seguro y reutilizable."""

    def __init__(self):
        self._cond = threading.Condition()
        self._fila = []                 # tickets esperando, en orden de llegada
        self._tickets = itertools.count()
        self._activos = 0

    def estado(self):
        with self._cond:
            return {"activos": self._activos, "esperando": len(self._fila)}

    def _entrar(self, limite, cancelado, avisar, sondeo):
        """Espera su turno. True = ya ocupa plaza; False = se canceló (no ocupa nada)."""
        ticket = next(self._tickets)
        ultima_pos = None
        with self._cond:
            self._fila.append(ticket)
            try:
                while True:
                    if cancelado():
                        return False
                    tope = limite()
                    if tope <= 0 or (self._fila[0] == ticket and self._activos < tope):
                        self._activos += 1
                        return True
                    pos = self._fila.index(ticket) + 1
                    if pos != ultima_pos:
                        ultima_pos = pos
                        avisar("procesos", pos, self._activos, tope)
                    self._cond.wait(sondeo)
            finally:
                self._fila.remove(ticket)
                self._cond.notify_all()

    def _salir(self):
        with self._cond:
            self._activos -= 1
            self._cond.notify_all()

    @contextmanager
    def plaza(self, limite, cancelado, avisar, ram_min=lambda: 0, sondeo=SONDEO, espera_max_ram=None):
        """`with cola.plaza(...) as ok:` → ok False si el usuario canceló mientras esperaba (no ejecutar nada).
        limite() y cancelado() se consultan durante la espera por procesos; ram_min() al obtener plaza.
        avisar(motivo, posicion, a, b): «procesos» (posición, activos, tope) o «memoria» (0, libre_mb, mínimo_mb).
        espera_max_ram se conserva por compatibilidad, aunque la RAM ya no causa esperas."""
        if not self._entrar(limite, cancelado, avisar, sondeo):
            yield False
            return
        try:
            if not self._avisar_memoria(ram_min, cancelado, avisar):
                yield False
            else:
                yield True
        finally:
            self._salir()

    @staticmethod
    def _avisar_memoria(ram_min, cancelado, avisar):
        """Comprueba una vez la RAM al obtener plaza. False = cancelado."""
        if cancelado():
            return False
        minimo = ram_min()
        if minimo <= 0:
            return True
        libre = memoria_disponible_mb()
        if libre is not None and libre < minimo:
            avisar("memoria", 0, libre, minimo)
        return True


COLA = Cola()
