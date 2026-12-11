# Mejor de N — contrato servidor ↔ interfaz

Estado: servidor hecho (`mejor_de_n.py`, rutas en `servidor.py`; pruebas en `tests/test_mejor_de_n.py` y `tests/test_mejor_de_n_servidor.py`). Interfaz y `e2e/`: Codex.

## Cómo funciona
1. El usuario elige una **carpeta de proyecto** dentro de la carpeta de trabajo, de 2 a 4 IAs y escribe la tarea.
2. Parley crea un espacio por IA: worktree de Git si el proyecto está en un repo (incluye cambios sin commit de archivos seguidos; los archivos sin seguir no entran) o copia temporal si no lo está y pesa menos de 200 MB. Se ignoran `.git`, `node_modules`, `__pycache__` y `.venv`.
3. Las IAs trabajan **una detrás de otra** (no en paralelo), cada una en su espacio y sin ver lo que hicieron las demás. Cada una gasta una llamada del cupo si es de pago.
4. Al terminar, el usuario ve qué archivos cambió cada IA, abre las diferencias y aplica una propuesta. Si cambió esos archivos en el proyecto entretanto, se avisa del conflicto y solo se aplica con «forzar».
5. Aplicar crea una instantánea del panel de documentos, así que se puede revertir como cualquier ronda. Descartar o aplicar borra los espacios.

## API
- `POST /mejor-de-n` `{conv, proyecto, ias:[...]}` → `{ok, id, conv, ias}`. El mensaje del usuario se guarda antes con `POST /mensaje`, como en una ronda normal (`texto` se ignora). `proyecto` es una carpeta relativa a la carpeta de trabajo (no la carpeta entera, ni ocultas, ni `..`). Errores 400: menos de 2 o más de 4 IAs, repetidas, desactivadas, de solo texto (OpenRouter free, AI Studio), carpeta inexistente o demasiado grande sin Git. 409 si ya hay una ronda en la conversación. La ronda usa el canal de siempre: `GET /ronda/eventos` y ⏹ con `POST /parar`.
- Cada IA ve el historial solo hasta el mensaje del usuario: no ve las respuestas de las demás. Su carpeta de trabajo (cwd, `-C` de Codex, bubblewrap y prompt) es su espacio; la carpeta de trabajo real queda de solo lectura en ese turno.
- Eventos de la ronda (mismo canal que el resto): los de siempre por turno, más
  - `{"t":"espacio","ia","tipo":"worktree"|"copia"}` al crear cada espacio;
  - `{"t":"aviso_aislamiento","ias":[...]}` al empezar, si esas IAs no tienen barrera del sistema (sin bubblewrap, o IAs propias): la copia separa su trabajo, pero nada les impide escribir fuera. La interfaz debería mostrarlo;
  - `{"t":"mejor_de_n_listo","id","propuestas":[{"ia","cambios":[{"ruta","estado":"nuevo"|"modificado"|"borrado"}]}]}` al final.
- `GET /mejor-de-n/diff?id=&ia=&ruta=` → `{antes, despues}` (texto, máximo 200 KB por lado; binarios, no UTF-8 o de más de 200 KB → `{"binario":true, "tamano_antes", "tamano_despues"}`: se aplican igual, así que la interfaz debe decirlo y mostrar el tamaño).
- `POST /mejor-de-n/aplicar` `{id, ia, forzar?}` → `{ok, cambios, documentos}`; `409 {error, codigo:"conflicto", conflictos:[ruta...]}` si el usuario tocó esos archivos (se aplica con `forzar:true`). Los `documentos` quedan en el mensaje de esa IA, así que «revertir ronda» deshace lo aplicado. Tras aplicar, la comparación se borra (otro aplicar da 404).
- `POST /mejor-de-n/descartar` `{id}` → `{ok}`. Las comparaciones viven en memoria: si se reinicia Parley, `id` da 404.
- ⏹ Parar corta la IA en curso y deja las propuestas ya terminadas para elegir.

## Interfaz (Codex)
- Activarlo desde el selector de modo o con `/mejor-de-n`, eligiendo la carpeta del proyecto.
- Al final de la ronda, una tarjeta con una columna por IA: archivos cambiados, ver diferencias, «Aplicar esta» y «Descartar todas».
- Probar en `e2e/` con dos IAs locales simuladas que escriban archivos distintos: aplicar una y comprobar que la otra no llega al proyecto, y el caso de conflicto.

## Seguridad (revisión de `security-reviewer`, arreglada)
- Git se lanza sin hooks ni fsmonitor; si la config local del repo define filtros, `include`, `sshCommand`, etc., o el repo está fuera de la carpeta de trabajo, se usa copia.
- Aplicar baja carpeta a carpeta sin seguir enlaces (`O_NOFOLLOW` + `dir_fd`), rechaza rutas con `.git` o `..` y escribe con modo 644/755 (sin setuid).
- En un espacio nunca se monta `$HOME` en escritura aunque esté activo «acceso al PC».
- Aplicar reclama la comparación (un segundo aplicar o un descartar a la vez dan 404) y bloquea los turnos de esa conversación mientras copia.
- Las comparaciones viven en memoria. Si Parley se cierra de golpe, al arrancar borra las carpetas `parley-mejor-de-n-*` que dejó un Parley que ya no está (marca con pid y repo, solo del mismo usuario, sin seguir enlaces); las de un Parley vivo se respetan.
