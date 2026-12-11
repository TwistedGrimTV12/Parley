"""Rutas del Modo Estudiante: crear una ruta con una IA y consultar las ya guardadas.

Sale de servidor.py. El estado (candados, conversaciones, correr_turno…) sigue siendo de servidor.py:
`vincular()` recibe su módulo (sea `servidor` o `__main__`) para no importarlo dos veces."""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import estudio

S = None   # el módulo servidor; lo pone servidor.py al cargarse


def vincular(modulo):
    global S
    S = modulo


def carpeta_estudio():
    """Dónde se guardan las rutas de estudio (CHAT_IAS_ESTUDIO la cambia, sobre todo para las pruebas)."""
    otra = os.environ.get("CHAT_IAS_ESTUDIO")
    return Path(otra) if otra else S.CARPETA / "estudio"


def _quitar_conversacion_oculta(id_):
    """Borra del disco y de la memoria la conversación interna de una ruta de estudio."""
    with S.candado:
        carpeta_convs = S.carpeta_conversaciones()
        try:
            (carpeta_convs / f"{id_}.json").unlink()
        except OSError:
            pass
        S.conversaciones.pop(id_, None)
        S._eliminar_indice_conv(carpeta_convs, id_)


def crear_ruta_estudio(carpeta, ia, salida):
    """Arma una ruta de estudio con las fuentes de `carpeta` (relativa a la carpeta de trabajo).
    La IA corre en una conversación oculta (con cupos, permisos y aislamiento de siempre) y con un rol de solo
    lectura; el servidor valida su JSON, copia él mismo los fragmentos citados y borra la conversación."""
    config_reg = S.leer_config()
    if ia not in S.ias_validas(config_reg):
        raise S.ErrorPeticion(400, "La IA no es válida.")
    if not S.ias_registradas(config_reg)[ia]["activa"]:
        raise S.ErrorPeticion(400, f"{S.nombre_ia(ia, config_reg)} está desactivada. Actívala en Ajustes › IAs conectadas.")
    S.exigir_consentimiento_terceros([ia])
    base = S.carpeta_proyecto(carpeta)
    rel = base.relative_to(S.TRABAJO.resolve()).as_posix()
    info_fuentes = {}
    try:
        fuentes = estudio.leer_fuentes(S.TRABAJO, rel, info_fuentes)
    except ValueError as e:
        raise S.ErrorPeticion(400, str(e)) from e
    if not fuentes:
        raise S.ErrorPeticion(400, "No encuentro archivos de estudio (texto, código, docx, xlsx, pptx…) en esa carpeta.")
    with S.candado:
        conv = S.nueva_conversacion()
        conv["oculta"] = True
        conv["mensajes"].append({"autor": "Tú", "texto": estudio.pedir_temario(fuentes),
                                 "imagenes": [], "archivos": [], "chips": []})
    try:
        cob = estudio.cobertura(fuentes, info_fuentes)
        salida({"t": "estudio", "conv": conv["id"], "archivos": len(fuentes), "cobertura": cob})   # con el id, la interfaz puede parar (⏹)
        resultado = S.correr_turno(conv, ia, salida, rol="consejero")
        if resultado.get("detenido"):
            raise S.ErrorPeticion(409, "Se detuvo la preparación de la ruta.")
        if resultado.get("error") or resultado.get("cupo_agotado") or resultado.get("tiempo_agotado"):
            raise S.ErrorPeticion(502, resultado.get("texto", "")[:300] or "La IA no pudo armar el temario.")
        try:
            lecciones = estudio.leer_temario(resultado.get("texto", ""), fuentes)
        except ValueError as e:
            raise S.ErrorPeticion(422, f"El temario de la IA no es válido: {e}") from e
        return estudio.guardar_ruta(carpeta_estudio(), rel, ia, lecciones, cob)
    finally:
        _quitar_conversacion_oculta(conv["id"])


def crear(h, datos):
    """Arma una ruta de estudio en vivo: eventos del turno de la IA y, al final, {"t": "ruta", "ruta": …}."""
    carpeta, ia = datos.get("carpeta"), datos.get("ia")
    if not isinstance(carpeta, str) or not isinstance(ia, str):
        raise S.ErrorPeticion(400, "Faltan «carpeta» e «ia».")
    cabeceras = [False]

    def enviar(evento):
        if not cabeceras[0]:
            cabeceras[0] = True
            h._ndjson_cabeceras()
        h._escribir_evento(evento)
    try:
        ficha = crear_ruta_estudio(carpeta, ia, enviar)
    except S.ErrorPeticion as e:
        if not cabeceras[0]:        # falló antes de empezar: respuesta de error normal
            raise
        enviar({"t": "error", "v": str(e)})
        return
    enviar({"t": "ruta", "ruta": ficha})


def listar(h):
    h._json({"rutas": estudio.listar_rutas(carpeta_estudio())})


def ruta(h):
    ficha = estudio.leer_ruta(carpeta_estudio(), (parse_qs(urlsplit(h.path).query).get("id") or [""])[0])
    if not ficha:
        raise S.ErrorPeticion(404, "No existe esa ruta de estudio.")
    h._json(ficha)
