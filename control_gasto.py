"""Control de gasto y turnos: cupo de llamadas de pago, aviso de IA sin señales, /contexto y /doctor.

Contrato para la interfaz: docs/control-gasto.md.

Ideas tomadas de DevAgents (Apache-2.0, ver NOTICE), reescritas para Parley:
- El cupo cuenta LLAMADAS, no dinero: Parley no conoce el precio de cada CLI.
- La reserva se hace con un candado ANTES de lanzar la IA; si el programa no llegó a arrancar se devuelve.
- El aviso de silencio solo informa (no corta): el tope real sigue siendo TIEMPO_MAXIMO.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path

# ---------- cupo de llamadas de pago ----------
# Sin cupo (autorizadas = None) Parley funciona como siempre: no hay límite. Con un número, cada intento de una IA
# de plan «pago» gasta una llamada; al llegar a cero la siguiente NO se lanza. No se reinicia solo.
MAX_AUTORIZADAS = 100_000


class Cupo:
    def __init__(self, ruta: Path):
        self.ruta = Path(ruta)
        self._candado = threading.Lock()
        self._epoca = 0          # cambia con cada ajuste: una reserva de antes no puede devolverse después

    def _leer(self) -> dict:
        """Sin archivo = sin límite. Si existe pero está dañado se BLOQUEA (0 autorizadas) hasta que el usuario
        vuelva a fijar el cupo: borrar o estropear cupo.json no puede quitar el límite."""
        try:
            texto = self.ruta.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {"autorizadas": None, "usadas": 0}
        except OSError:
            return {"autorizadas": 0, "usadas": 0, "danado": True}
        try:
            d = json.loads(texto)
        except ValueError:
            d = None
        aut = d.get("autorizadas", "falta") if isinstance(d, dict) else "falta"
        usadas = d.get("usadas") if isinstance(d, dict) else None
        if not (aut is None or (type(aut) is int and 0 <= aut <= MAX_AUTORIZADAS)) \
                or type(usadas) is not int or usadas < 0:
            return {"autorizadas": 0, "usadas": 0, "danado": True}
        return {"autorizadas": aut, "usadas": usadas}

    def _escribir(self, d: dict) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.ruta.parent, prefix=".cupo-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)
            if os.name != "nt":
                os.chmod(tmp, 0o600)
            os.replace(tmp, self.ruta)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @staticmethod
    def _vista(d: dict) -> dict:
        aut = d["autorizadas"]
        vista = {"autorizadas": aut, "usadas": d["usadas"],
                 "restantes": None if aut is None else max(aut - d["usadas"], 0),
                 "agotado": aut is not None and d["usadas"] >= aut}
        if d.get("danado"):
            vista["danado"] = True
        return vista

    def estado(self) -> dict:
        with self._candado:
            return self._vista(self._leer())

    def reservar(self) -> tuple[bool, dict, object]:
        """Gasta una llamada si queda cupo. Devuelve (permitida, estado, ticket). Si no se puede guardar, NO se
        permite. El ticket solo sirve para devolver ESTA reserva (None si no se descontó nada)."""
        with self._candado:
            d = self._leer()
            if d["autorizadas"] is None:
                return True, self._vista(d), None
            if d["usadas"] >= d["autorizadas"]:
                return False, self._vista(d), None
            d["usadas"] += 1
            try:
                self._escribir(d)
            except OSError:
                d["usadas"] -= 1
                return False, {**self._vista(d), "error_guardado": True}, None
            return True, self._vista(d), self._epoca

    def devolver(self, ticket) -> None:
        """Solo cuando el programa no llegó a arrancar (nada se envió al proveedor), y solo si el cupo no se
        ajustó ni reinició desde la reserva."""
        if ticket is None:
            return
        with self._candado:
            if ticket != self._epoca:
                return
            d = self._leer()
            if d["autorizadas"] is None or d["usadas"] <= 0:
                return
            d["usadas"] -= 1
            try:
                self._escribir(d)
            except OSError:
                pass

    def ajustar(self, autorizadas, reiniciar: bool = False) -> dict:
        if autorizadas is not None and (type(autorizadas) is not int or not 0 <= autorizadas <= MAX_AUTORIZADAS):
            raise ValueError(f"El cupo tiene que ser un número entre 0 y {MAX_AUTORIZADAS}, o vacío para no limitar.")
        with self._candado:
            d = self._leer()
            d.pop("danado", None)
            d["autorizadas"] = autorizadas
            if reiniciar:
                d["usadas"] = 0
            self._escribir(d)
            self._epoca += 1
            return self._vista(d)


def texto_cupo_agotado(estado: dict, nombre: str) -> str:
    return (f"🛑 No lancé a {nombre}: el cupo de llamadas de pago está agotado "
            f"({estado['usadas']} de {estado['autorizadas']} usadas). Amplíalo en Ajustes → Control de gasto "
            f"o elige una IA gratuita.")


# ---------- aviso de IA sin señales ----------
PRIMER_AVISO_S = 15
REPETIR_AVISO_S = 90


class VigiaSilencio:
    """Avisa si una IA lleva PRIMER_AVISO_S sin escribir nada (stdout o stderr) y repite cada REPETIR_AVISO_S.
    `avisar(segundos)` recibe los segundos de silencio; con 0 indica que volvió a dar señales. Un hilo por turno
    que despierta una vez por segundo: sin coste apreciable."""

    def __init__(self, avisar, otra_actividad=None, primer=PRIMER_AVISO_S, repetir=REPETIR_AVISO_S, paso=1.0):
        self._avisar = avisar
        self._otra = otra_actividad          # callable -> valor que cambia cuando hay actividad (p. ej. tamaño de stderr)
        self._primer, self._repetir, self._paso = primer, repetir, paso
        self.ultima = time.monotonic()
        self._marca_otra = self._leer_otra()
        self._proximo = self._primer
        self._avisado = False
        self._candado = threading.Lock()       # decisión + aviso van juntos: nunca llega un «N s» después de un «0»
        self._fin = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, daemon=True, name="vigia-silencio")

    def _leer_otra(self):
        try:
            return self._otra() if self._otra else None
        except Exception:
            return None

    def empezar(self):
        self._hilo.start()
        return self

    def actividad(self):
        """La IA escribió algo. Si había un aviso puesto, se quita al momento (avisar(0))."""
        with self._candado:
            self.ultima = time.monotonic()
            volvio, self._avisado = self._avisado, False
            self._proximo = self._primer
            if volvio and not self._fin.is_set():
                self._llamar(0)

    def _bucle(self):
        while not self._fin.wait(self._paso):
            otra = self._leer_otra()
            if otra != self._marca_otra:
                self._marca_otra = otra
                self.actividad()
                continue
            with self._candado:
                silencio = time.monotonic() - self.ultima
                if silencio >= self._proximo and not self._fin.is_set():
                    self._avisado = True
                    self._proximo = silencio + self._repetir
                    self._llamar(max(1, int(silencio)))   # 0 significa «volvió a dar señales»

    def _llamar(self, segundos):
        try:
            self._avisar(segundos)
        except Exception:
            pass

    def parar(self):
        """Tras parar no sale ningún aviso más (no llega un «sin señales» después del fin del turno)."""
        with self._candado:
            self._fin.set()
        if self._hilo.is_alive() and self._hilo is not threading.current_thread():
            self._hilo.join(timeout=2)


# ---------- /contexto ----------
def contexto(mensajes: list, maximo: int) -> dict:
    """Cuánto historial entra en el próximo prompt (las IAs reciben como mucho `maximo` caracteres de historial)."""
    lineas = [f"[{m.get('autor', '')}]: {m.get('texto', '')}" for m in mensajes if isinstance(m, dict)]
    total = len("\n\n".join(lineas))
    entran, usado = 0, 0
    for linea in reversed(lineas):
        coste = len(linea) + (2 if entran else 0)
        if usado + coste > maximo:
            break
        entran += 1
        usado += coste
    enviados = min(total, maximo)
    return {"mensajes": len(lineas), "caracteres": total, "caracteres_enviados": enviados,
            "tokens_aprox": (enviados + 3) // 4, "limite_caracteres": maximo,
            "porcentaje": min(100, round(100 * total / maximo)) if maximo else 0,
            "omitidos": len(lineas) - entran if total > maximo else 0}


# ---------- /doctor ----------
GIB = 1024 ** 3


def _comp(nombre, estado, detalle):
    return {"nombre": nombre, "estado": estado, "detalle": detalle}


def doctor(*, trabajo: Path, ias: list[dict], binarios: dict, aislamiento: dict | None, cupo: dict) -> dict:
    """Comprobaciones locales (sin red ni llamadas de pago). estado: ok | aviso | falla."""
    res = []
    trabajo = Path(trabajo)
    if trabajo.is_dir() and os.access(trabajo, os.W_OK):
        res.append(_comp("Carpeta de trabajo", "ok", str(trabajo)))
    else:
        res.append(_comp("Carpeta de trabajo", "falla", f"No puedo escribir en {trabajo}"))
    try:
        libre = shutil.disk_usage(trabajo if trabajo.exists() else trabajo.parent).free
        estado = "falla" if libre < GIB else "aviso" if libre < 5 * GIB else "ok"
        res.append(_comp("Espacio en disco", estado, f"{libre / GIB:.1f} GB libres"))
    except OSError:
        res.append(_comp("Espacio en disco", "aviso", "No pude medirlo"))
    res.append(_comp("Git", "ok" if shutil.which("git") else "aviso",
                     "Encontrado" if shutil.which("git") else "No está instalado: no podrás revertir rondas"))
    if aislamiento is not None:
        activo = bool(aislamiento.get("activo") or aislamiento.get("disponible"))
        res.append(_comp("Aislamiento de las IAs", "ok" if activo else "aviso",
                         str(aislamiento.get("detalle") or aislamiento.get("motivo")
                             or ("Activo" if activo else "Sin aislamiento del sistema"))))
    activas = [d for d in ias if d.get("activa")]
    if not activas:
        res.append(_comp("IAs", "falla", "No hay ninguna IA activa en «Quién responde»"))
    for d in activas:
        if d.get("tipo") == "omniroute":
            continue        # HTTP: se comprueba al usarla (aquí no se hace ninguna petición)
        ruta = binarios.get(d["id"])
        if ruta is None and not d.get("integrada"):
            prog = (d.get("comando") or "").split()
            ruta = shutil.which(prog[0]) if prog else None
        res.append(_comp(d.get("nombre", d["id"]), "ok" if ruta else "falla",
                         "Programa encontrado" if ruta else "No encuentro su programa en este equipo"))
    if cupo.get("autorizadas") is None:
        res.append(_comp("Cupo de llamadas de pago", "ok", "Sin límite"))
    else:
        res.append(_comp("Cupo de llamadas de pago", "aviso" if cupo["agotado"] else "ok",
                         f"{cupo['usadas']} de {cupo['autorizadas']} usadas"))
    falla = any(c["estado"] == "falla" for c in res)
    return {"comprobaciones": res, "listo": not falla,
            "resumen": "Todo listo para trabajar." if not falla else "Falta algo: revisa las comprobaciones en rojo."}
