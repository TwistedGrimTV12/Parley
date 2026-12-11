# Colmena: diseño del selector y de la vista

Colmena reparte tareas independientes a varios constructores a la vez. Este documento define la interfaz. El servidor es de Codex.

## Selector (modo «Colmena» en el menú de modos)

1. **Planificador.** Un desplegable con una IA. Por defecto, la primera disponible. Reparte el pedido en tareas, igual que en Orquestado.
2. **Constructores.** Casillas con las IAs disponibles, mínimo 2 y máximo 3. Parley deshabilita las demás al llegar a 3 y muestra «Máximo 3 a la vez, para cuidar la RAM».
3. **Auditor (opcional).** Interruptor «Auditar al final». Si se activa, un desplegable con Claude o Codex. No puede ser un constructor cuyo trabajo audita, y Parley lo avisa.
4. **Vista previa.** Una línea de resumen: «3 constructores en paralelo · auditoría por Codex».

## Reglas de validación (las aplica el servidor, la interfaz solo las muestra)

- Menos de 2 constructores: el botón Enviar queda desactivado y explica por qué.
- Más de 3 constructores: el servidor lo rechaza con un error visible, no lo recorta en silencio.
- Tareas que se pisan en los mismos archivos: no se ejecutan a la vez. El plan las encadena con una dependencia.

## Estados nuevos del grafo

- Las tareas que corren a la vez se muestran en la misma fila, con el mismo estado «Hablando».
- En **Dependencias**, las tareas paralelas comparten el origen «Plan de …» y no tienen conector entre sí.
- Una tarea omitida por un fallo previo conserva el estilo punteado.

## Contrato implementado (servidor <-> interfaz)

- El selector reutiliza las casillas de IAs de la ronda: **la primera es el planificador, las del medio construyen y, si se pide auditoría, la última audita**. Opciones del menú: «Colmena» y «Colmena con auditoría».
- Petición `POST /ronda`: `{modo: "colmena", ias: [planificador, constructor, constructor, (constructor), (auditor)], auditor: true|false}`.
- Errores con `codigo` estable: `colmena_pocos_constructores` (menos de 2), `colmena_demasiados_constructores` (más de 3) y `colmena_auditor_invalido` (el auditor debe ser Claude o Codex).
- `/ronda/grafo`: cada nodo de tarea lleva `grupo` (oleada, desde 1). Mismo valor = a la vez; una tarea con `depende_de` va en una oleada posterior a todas sus dependencias. La interfaz muestra «a la vez» y quita la flecha entre hermanas.
- Tope: `hilos_colmena` (3) en todo el servidor, además de la validación de entrada.
- Los eventos de cada constructor entran juntos en el chat al terminar (el chat solo pinta un turno a la vez), no en directo. El grafo sí muestra «Hablando» en todos mientras trabajan.
- Si un constructor agota su tiempo no hay continuación automática: la tarea se da por fallida y se omiten sus dependientes.
- Prueba exigida y hecha: `tests/test_colmena.py::test_dos_constructores_solo_terminan_si_corren_a_la_vez` (barrera de 2; con 1 hilo falla).
