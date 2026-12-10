# Control de gasto y turnos — contrato servidor ↔ interfaz

Servidor: `control_gasto.py` + rutas en `servidor.py`. Pruebas: `tests/test_control_gasto.py`.
Todas las rutas piden la clave de sesión, igual que `/ias` (sin ella: 403).

## 1. Cupo de llamadas de pago

- Cuenta **llamadas**, no dinero. Cada intento de una IA con `plan: "pago"` (ver `/ias`) gasta 1, reintentos incluidos.
- Por defecto **no hay límite** (`autorizadas: null`): Parley funciona como siempre.
- La reserva se hace **antes** de lanzar el programa. Con el cupo agotado, el programa no se lanza.
- Si el programa no llegó a arrancar (no existe, ⏹ mientras estaba en la fila…), la llamada se devuelve.
- Las IAs gratuitas nunca gastan cupo y siguen funcionando con el cupo agotado.
- El consumo no se reinicia solo: el usuario lo pone a cero desde Ajustes.
- Se guarda en `<estado>/cupo.json` (permisos 0600), fuera de `config.json`.
- Si `cupo.json` existe pero está dañado, el cupo queda **bloqueado** (0 autorizadas, `"danado": true` en la respuesta)
  hasta que el usuario lo vuelva a fijar: borrarlo o estropearlo no quita el límite. Mostrar un aviso si llega `danado`.
- El botón «Probar» de Ajustes → IAs conectadas (`/ias/probar`) no gasta cupo: es una llamada que lanza el usuario a mano.

### `GET /costo`
```json
{"cupo": {"autorizadas": 20, "usadas": 3, "restantes": 17, "agotado": false},
 "uso":  {"claude": {"tokens": 0, "turnos": 0, "coste": 0.0, ...}, "gemini": {...}, ...}}
```
`autorizadas` y `restantes` valen `null` cuando no hay límite. `uso` es el mismo objeto `USO` que ya publica `/estado`.

### `POST /cupo`
Cuerpo: `{"autorizadas": 20 | null, "reiniciar": true?}`. Devuelve el objeto `cupo`.
`autorizadas` es **obligatorio** (sin él: 400). Para quitar el límite hay que mandar `null` expresamente.
`autorizadas` es un entero entre 0 y 100000, o `null` para no poner límite. Si no lo es: 400 con `{"error": "..."}`.
`reiniciar: true` pone `usadas` a 0. 0 = ninguna llamada de pago.

### Evento en vivo `cupo_agotado`
Cuando se bloquea una llamada, el stream del turno emite `{"t": "cupo_agotado", "autorizadas", "usadas", "restantes", "agotado"}`
y luego el `fin` normal. El mensaje guardado lleva el texto
«🛑 No lancé a X: el cupo de llamadas de pago está agotado (N de M usadas). Amplíalo en Ajustes → Control de gasto o elige una IA gratuita.»
En una ronda, las IAs gratuitas siguientes sí responden.

## 2. Detener (⏹) en menos de 2 s
Sigue siendo `POST /parar {"conv": id}`. El servidor envía SIGTERM a todo el árbol del proceso y, si sigue vivo a los
0,8 s (`ESPERA_DETENER`), SIGKILL (en Windows: Job Object y después taskkill). El SIGKILL va al grupo entero aunque el
programa principal ya haya muerto: así no queda vivo un hijo que ignore SIGTERM y mantenga abierta la salida.
Las pruebas usan un programa que ignora SIGTERM y otro cuyo hijo lo ignora, y comprueban que el turno termina en
menos de 2 s con `detenido: true`.

## 3. Aviso de IA sin señales
Solo en IAs que corren como programa (CLIs integradas y personalizadas). En las HTTP de OmniRoute no hay aviso.
Cuenta como señal cualquier línea en stdout o cualquier cosa nueva en stderr.
- A los 15 s sin señales: evento `{"t": "silencio", "segundos": 15}`. Se repite cada 90 s (`segundos` es el total en silencio).
- Cuando la IA vuelve a escribir: `{"t": "silencio", "segundos": 0}` → quitar el aviso.
- Este aviso no corta el turno: el límite real sigue siendo `TIEMPO_MAXIMO` (10 min). Texto sugerido:
  «X lleva N s sin dar señales. Sigue esperando; si no avanza, puedes detenerla.»

## 4. Comandos del chat (los pinta la interfaz; el servidor da los datos)

| Comando    | Ruta                       | Respuesta |
|------------|----------------------------|-----------|
| `/costo`   | `GET /costo`               | ver §1 |
| `/contexto`| `GET /contexto?conv=<id>`  | `{"mensajes", "caracteres", "caracteres_enviados", "tokens_aprox", "limite_caracteres", "porcentaje", "omitidos"}`. 404 si la conversación no existe (o es nueva y sin mensajes). `porcentaje` llega a 100 cuando el historial ya no cabe entero y `omitidos` dice cuántos mensajes antiguos quedan fuera. Colores sugeridos: ≥70 aviso, ≥90 peligro. |
| `/tareas`  | `GET /tareas`              | `{"tareas": [{"conv", "titulo", "ia", "nombre", "segundos", "silencio_s", "lanzada", "detenida"}]}`. `lanzada: false` = está en la fila de procesos. Lista vacía si no responde nadie. |
| `/doctor`  | `GET /doctor`              | `{"comprobaciones": [{"nombre", "estado": "ok"\|"aviso"\|"falla", "detalle"}], "listo": bool, "resumen"}`. Sin red y sin gastar llamadas: carpeta de trabajo, disco (falla < 1 GB, aviso < 5 GB), git, aislamiento, programa de cada IA activa y estado del cupo. |

`/diagnostico` (el del instalador) no cambia.
