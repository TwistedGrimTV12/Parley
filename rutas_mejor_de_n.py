"""Rutas de Mejor de N: varias IAs hacen la misma tarea cada una en su espacio y el usuario aplica la mejor.

Sale de servidor.py. El estado de las conversaciones y los turnos sigue siendo de servidor.py: `vincular()`
recibe su módulo (sea `servidor` o `__main__`) para no importarlo dos veces. `mejores` vive aquí y servidor
lo re-exporta (es el mismo diccionario)."""
import secrets
import subprocess
import threading

import aislamiento
import documentos
import mejor_de_n

S = None   # el módulo servidor; lo pone servidor.py al cargarse


def vincular(modulo):
    global S
    S = modulo


mejores = {}                 # id -> {"conv", "proyecto", "espacios": {ia: Espacio}, "mensajes": {ia: índice}}
candado_mejores = threading.Lock()


def ejecutar_mejor_de_n(ronda, conv, id_, espacios, proyecto):
    """Las IAs hacen la misma tarea una detrás de otra, cada una en su espacio y sin ver las respuestas de las
    demás. Al final se ofrecen las propuestas terminadas; ⏹ corta la IA en curso y deja las ya hechas."""
    motivo = "fin"
    hechas = {}
    with S.candado:
        hasta = len(conv["mensajes"])      # todas ven el historial hasta el mensaje del usuario, no más
    try:
        # Sin bubblewrap (Windows, sin bwrap o desactivado) y con las IAs propias, que no pasan por el sandbox,
        # la copia separa el trabajo pero nada impide escribir fuera de ella: que el usuario lo sepa.
        sin_barrera = ronda.ias if not aislamiento.diagnostico().get("activo") else \
            [i for i in ronda.ias if S.es_personalizada(i)]
        if sin_barrera:
            ronda.emitir({"t": "aviso_aislamiento", "ias": sin_barrera})
        for n, ia in enumerate(ronda.ias):
            if ronda.parar:
                motivo = "parada"
                break
            esp = espacios[ia]
            with ronda.cond:
                ronda.desde_turno = len(ronda.eventos)
            ronda.emitir({"t": "espacio", "ia": ia, "tipo": esp.tipo})
            ronda.emitir({"t": "turno", "ia": ia, "n": n, "de": len(ronda.ias), "rol": ""})
            marca = S._TRABAJO_TURNO.set(esp.ruta)
            try:
                r = S.correr_turno(conv, ia, ronda.emitir, al_guardar=ronda.turno_guardado, equipo=ronda.equipo,
                                 historial_hasta=hasta)
            finally:
                S._TRABAJO_TURNO.reset(marca)
            if r["detenido"] or ronda.parar:     # lo que dejó a medias no se ofrece
                motivo = "parada"
                break
            hechas[ia] = r.get("indice")
        propuestas = []
        for ia in hechas:
            try:
                propuestas.append({"ia": ia, "cambios": mejor_de_n.diferencias(espacios[ia])})
            except (OSError, mejor_de_n.ErrorEspacio) as e:
                ronda.emitir({"t": "error", "v": f"No pude leer la propuesta de {S.nombre_ia(ia) or ia}: {e}"})
        for ia, esp in espacios.items():
            if ia not in hechas:
                mejor_de_n.limpiar(esp)
        if propuestas:
            with candado_mejores:
                mejores[id_] = {"conv": conv["id"], "proyecto": proyecto,
                                "espacios": {ia: espacios[ia] for ia in hechas}, "mensajes": hechas}
            ronda.emitir({"t": "mejor_de_n_listo", "id": id_, "propuestas": propuestas})
    except Exception as e:   # no dejar la ronda colgada ni espacios huérfanos
        for esp in espacios.values():
            mejor_de_n.limpiar(esp)
        with candado_mejores:
            mejores.pop(id_, None)
        ronda.emitir({"t": "error", "v": f"Mejor de N falló: {e}"})
        motivo = "error"
    ronda.terminar(motivo)


def _mejor(id_, ia=None):
    with candado_mejores:
        m = mejores.get(str(id_ or ""))
    if not m:
        raise S.ErrorPeticion(404, "Esa comparación ya no existe: se aplicó, se descartó o se reinició Parley.")
    if ia is not None and ia not in m["espacios"]:
        raise S.ErrorPeticion(404, "Esa IA no tiene propuesta en esta comparación.")
    return m


LIMITE_DIFF = 200 * 1024


def _lado_diff(raiz, ruta):
    """(texto, tamaño); texto None si es binario, no UTF-8 o pasa de LIMITE_DIFF."""
    leido = mejor_de_n._leer_seguro(raiz, ruta)
    if leido is None:
        return "", 0
    datos = leido[0]
    if len(datos) > LIMITE_DIFF or b"\0" in datos:
        return None, len(datos)
    try:
        return datos.decode("utf-8"), len(datos)
    except UnicodeDecodeError:
        return None, len(datos)


def diff_mejor_de_n(id_, ia, ruta):
    m = _mejor(id_, ia)
    esp = m["espacios"][ia]
    if ruta not in {c["ruta"] for c in mejor_de_n.diferencias(esp)}:
        raise S.ErrorPeticion(404, "Ese archivo no cambió en esta propuesta.")
    try:
        (antes, t_antes), (despues, t_despues) = _lado_diff(m["proyecto"], ruta), _lado_diff(esp.ruta, ruta)
    except mejor_de_n.ErrorEspacio as e:
        raise S.ErrorPeticion(400, str(e))
    if antes is None or despues is None:   # se aplicaría igual: la interfaz debe decirlo y dar el tamaño
        return {"binario": True, "tamano_antes": t_antes, "tamano_despues": t_despues}
    return {"antes": antes, "despues": despues}


def aplicar_mejor_de_n(id_, ia, forzar=False):
    """Devuelve {"conflictos": [...]} sin tocar nada si el usuario cambió esos archivos y no se fuerza."""
    with candado_mejores:      # se reclama: un segundo aplicar o un descartar a la vez ven 404
        m = mejores.pop(str(id_ or ""), None)
    if not m:
        raise S.ErrorPeticion(404, "Esa comparación ya no existe: se aplicó, se descartó o se reinició Parley.")
    devolver = True
    try:
        if ia not in m["espacios"]:
            raise S.ErrorPeticion(404, "Esa IA no tiene propuesta en esta comparación.")
        S._exigir_sin_ronda_activa(m["conv"])
        esp = m["espacios"][ia]
        with S.turno_de(m["conv"]):     # mientras se aplica no empieza ningún turno en esta conversación
            try:
                foto = documentos.Instantanea(S.TRABAJO)
            except OSError:
                foto = None
            try:
                cambios = mejor_de_n.aplicar(esp, m["proyecto"], forzar=forzar)
            except mejor_de_n.ErrorConflicto as e:
                if foto is not None:
                    foto.descartar()
                return {"conflictos": e.choques}
            except mejor_de_n.ErrorEspacio as e:
                if foto is not None:
                    foto.descartar()
                raise S.ErrorPeticion(400, str(e))
            except Exception:
                if foto is not None:
                    foto.descartar()
                raise
            docs = []
            if foto is not None:
                try:
                    docs = foto.cerrar()
                except Exception:
                    foto.descartar()
        devolver = False
        indice = m["mensajes"].get(ia)
        if docs and indice is not None:      # así «revertir ronda» deshace también lo aplicado
            with S.candado:
                conv = S.conversaciones.get(m["conv"])
                if conv and indice < len(conv["mensajes"]) and conv["mensajes"][indice].get("ia") == ia:
                    conv["mensajes"][indice]["documentos"] = docs
                    S.guardar(conv, tocar=False)
        for e in m["espacios"].values():
            mejor_de_n.limpiar(e)
        return {"ok": True, "cambios": cambios, "documentos": docs}
    finally:
        if devolver:
            with candado_mejores:
                mejores.setdefault(str(id_), m)


def descartar_mejor_de_n(id_):
    with candado_mejores:
        m = mejores.pop(str(id_ or ""), None)
    for esp in (m or {}).get("espacios", {}).values():
        mejor_de_n.limpiar(esp)
    return {"ok": True}


def iniciar(h, datos):
    with S.candado:
        conv = h._conversacion(datos, crear=False)
        if not conv:
            raise S.ErrorPeticion(400, "Falta la conversación. Escribe un mensaje primero.")
    ias = datos.get("ias")
    validas = S.ias_registradas(S.leer_config())
    if not isinstance(ias, list) or not 2 <= len(ias) <= 4 or not all(isinstance(i, str) and i in validas for i in ias):
        raise S.ErrorPeticion(400, "Mejor de N necesita entre 2 y 4 IAs de GET /ias.")
    if len(set(ias)) != len(ias):
        raise S.ErrorPeticion(400, "Cada IA puede aparecer una sola vez en «ias».")
    apagadas = [validas[i]["nombre"] for i in ias if not validas[i]["activa"]]
    if apagadas:
        raise S.ErrorPeticion(400, f"{', '.join(apagadas)} está desactivada. Actívala en Ajustes › IAs conectadas.")
    solo_texto = [validas[i]["nombre"] for i in ias if i in S.IAS_SOLO_TEXTO]
    if solo_texto:
        raise S.ErrorPeticion(400, f"{', '.join(solo_texto)} no puede editar archivos: elige IAs que sí puedan.")
    proyecto = S.carpeta_proyecto(datos.get("proyecto"))
    if S.espacio_de(conv["id"]):
        raise S.ErrorPeticion(409, "Esta conversación trabaja en un espacio Git. Ciérralo o usa otro chat para "
                                 "Mejor de N.")
    S._exigir_sin_ronda_activa(conv["id"])
    ronda = S.Ronda(conv["id"], ias, "libre")
    with S.candado_rondas:
        actual = S.rondas.get(conv["id"])
        if actual and not actual.terminada:
            raise S.ErrorPeticion(409, "Ya hay una ronda en marcha en esa conversación.")
        S.rondas[conv["id"]] = ronda      # reservada: ⏹ y /ronda/eventos ya la ven
    try:
        espacios = {e.ia: e for e in mejor_de_n.preparar(proyecto, ias, raiz_permitida=S.TRABAJO)}
    except (mejor_de_n.ErrorEspacio, OSError, subprocess.SubprocessError) as e:
        ronda.terminar("error")
        raise S.ErrorPeticion(400, str(e))
    id_ = secrets.token_hex(6)
    threading.Thread(target=ejecutar_mejor_de_n, args=(ronda, conv, id_, espacios, proyecto), daemon=True).start()
    h._json({"ok": True, "id": id_, "conv": conv["id"], "ias": ias})
