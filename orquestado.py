"""Valida las tareas del planificador y las citas del auditor antes de aceptar sus resultados."""
import json
import re

import mejor_de_n


DEPARTAMENTOS = {
    "Auditoría": "Revisa el trabajo y documenta hallazgos con evidencias.",
    "Programación": "Implementa el cambio y comprueba su comportamiento.",
    "Testing": "Reproduce los casos relevantes y ejecuta las pruebas del cambio.",
    "Documentación": "Documenta el comportamiento comprobado para quien vaya a usarlo.",
    "Corrección": "Corrige el defecto y verifica el caso que lo reproducía.",
}


def comprobar_auditoria(texto, raiz):
    """Solo publica un veredicto si cada cita coincide con una línea de un archivo regular del proyecto."""
    if len(texto) > 32000:
        raise ValueError("El informe de auditoría es demasiado largo.")
    try:
        informe = json.loads(texto)
    except (ValueError, RecursionError):
        raise ValueError("El auditor debe responder con un informe JSON.") from None
    if not isinstance(informe, dict) or informe.get("veredicto") not in ("PASS", "FAIL"):
        raise ValueError("Falta un veredicto PASS o FAIL.")
    motivo, citas = informe.get("motivo"), informe.get("citas")
    if not isinstance(motivo, str) or not 1 <= len(motivo.strip()) <= 1200:
        raise ValueError("El auditor debe justificar su veredicto.")
    if not isinstance(citas, list) or not 1 <= len(citas) <= 8:
        raise ValueError("La auditoría necesita de 1 a 8 citas.")
    referencias = []
    for cita in citas:
        rel = cita.get("archivo") if isinstance(cita, dict) else None
        if (not isinstance(rel, str) or len(rel) > 512 or re.search(r"[\\:\x00-\x1f]", rel)
                or any(not p or p.startswith(".") for p in rel.split("/"))):
            raise ValueError("La cita necesita una ruta relativa del proyecto.")
        n, literal = cita.get("linea"), cita.get("texto")
        if type(n) is not int or n < 1 or not isinstance(literal, str) or not literal.strip():
            raise ValueError("La cita necesita el número y el texto de una línea.")
        try:
            archivo = mejor_de_n._leer_seguro(raiz, rel, limite=2 * 1024 * 1024)
            lineas = archivo[0].decode("utf-8-sig").splitlines() if archivo else []
        except (OSError, UnicodeError, mejor_de_n.ErrorEspacio):
            lineas = []
        if n > len(lineas) or literal.strip() != lineas[n - 1].strip():
            raise ValueError(f"No se pudo comprobar la cita {rel}:{n}.")
        referencias.append(f"{rel}:{n}")
    return f"{informe['veredicto']} — {motivo.strip()}\n" + "\n".join(referencias)


def leer_plan(texto, cantidad):
    """Una tarea por constructor. Solo se admiten dependencias anteriores para preservar el orden elegido."""
    if len(texto) > 32000:
        raise ValueError("El plan es demasiado largo.")
    try:
        plan = json.loads(texto)
    except (ValueError, RecursionError):
        raise ValueError("El planificador debe responder con un array JSON.") from None
    if not isinstance(plan, list) or len(plan) != cantidad:
        raise ValueError("Se esperaba una tarea por constructor.")
    tareas = []
    for n, item in enumerate(plan, 1):
        tarea = item.get("tarea") if isinstance(item, dict) else None
        if not isinstance(tarea, str) or not 1 <= len(tarea.strip()) <= 1200:
            raise ValueError(f"La tarea {n} necesita una descripción de 1 a 1200 caracteres.")
        deps = item.get("depende_de")
        if not isinstance(deps, list) or any(type(d) is not int or not 1 <= d < n for d in deps):
            raise ValueError(f"La tarea {n} solo puede depender de tareas anteriores.")
        departamento = item.get("departamento", "Programación")
        if not isinstance(departamento, str) or departamento not in DEPARTAMENTOS:
            raise ValueError(f"Departamento desconocido en la tarea {n}.")
        tareas.append({"tarea": tarea.strip(), "departamento": departamento, "depende_de": sorted(set(deps))})
    return tareas


def grupos(plan):
    """Oleada de cada tarea (desde 1): las que comparten número pueden correr a la vez; una tarea que depende de
    otras va siempre en una oleada posterior a todas ellas."""
    niveles = []
    for tarea in plan:
        niveles.append(1 + max((niveles[d - 1] for d in tarea["depende_de"]), default=0))
    return niveles
