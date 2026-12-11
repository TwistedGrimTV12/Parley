# Espacios Git

Una conversación puede trabajar en su propia rama Git. Las IAs editan en un worktree aparte y la copia del repo del usuario no se toca. Commit, push y PR solo los hace Parley cuando el usuario lo aprueba desde el panel. Paquete 3 del ROADMAP. Idea inspirada en DevAgents (Apache-2.0, ver `NOTICE`); el código está escrito desde cero.

- Módulo: `espacios_git.py`. Rutas y conexión con los turnos: `servidor.py`, en la sección «Espacios Git».
- Interfaz: `espacio-git.js`, el panel `#espacio-git`, que es una franja encima del compositor. Para ver los cambios usa `diff-vista.js`, el mismo visor de Mejor de N.
- Pruebas:
  - `tests/test_espacios_git.py`: el módulo.
  - `tests/test_espacios_git_servidor.py`: las rutas.
  - `e2e/espacio-git.spec.ts`: el flujo real con una IA local simulada y las capturas.

## Flujo
1. Abrir el espacio con `/rama` en el compositor y elegir una carpeta del proyecto y un nombre. Antes hace falta un primer mensaje.
2. Parley crea la rama `parley/<tarea>-<6 hex>` desde `HEAD` y su worktree en `~/.local/share/parley/espacios/`, o en `%LOCALAPPDATA%\Parley\espacios` en Windows. Se puede cambiar con `CHAT_IAS_ESPACIOS`.
   - El worktree queda bloqueado con `git worktree lock`, así que un `git worktree prune` no lo borra.
   - Si el repo tenía cambios sin commit, el panel avisa de que no están en la rama.
3. En esa conversación, cada turno corre con el worktree como carpeta. El prompt («ESPACIO GIT») prohíbe a la IA hacer commit, push, merge y cambiar de rama.
   - El `.git` del repo queda en solo lectura con bubblewrap.
4. «Revisar y entregar» muestra los cambios sin commit, la comparación de cada archivo, el commit con el mensaje del usuario, los commits de la rama, la subida y el PR, y el cierre.
5. «Cerrar espacio» quita el worktree. La rama se conserva salvo que el usuario marque borrarla.

## API (todas con el token de la sesión)
- `GET /espacio-git?conv=`: devuelve `{espacio: null | vista}`. La vista contiene:
  - `rama`, `proyecto`, `repo`, `ruta`, `creado`, `sucio_al_crear`, `pr_url`, `publicado`, `existe`.
  - `cambios`: `[{ruta, estado, tipo?}]`, con un máximo de 2000. `cambios_total` dice cuántos hay en total.
  - `huella`, `commits`, `remoto` (sin credenciales), `gh` y `error?`.
  - Nunca incluye el gitdir.
  - `tipo` puede ser `"enlace"` (enlace simbólico) o `"repo"` (carpeta con su propio `.git`, que impide el commit).
- `GET /espacio-git/diff?conv=&ruta=`: devuelve `{antes, despues, aviso?}` o `{binario, tamano_antes, tamano_despues}`, con el mismo límite de 200 KB que Mejor de N.
  - En un enlace simbólico, `despues` es su destino y `aviso` lo explica. Nunca se lee el archivo al que apunta.
- `POST /espacio-git` con `{conv, proyecto, nombre?}`: devuelve `{ok, espacio}`.
  - 400 si la carpeta no está en un repo propio de la carpeta de trabajo, si el repo no tiene commits, si es un worktree o un submódulo, o si su config define programas.
  - 409 si ya existe o si hay una ronda en curso.
- `POST /espacio-git/commit` con `{conv, mensaje, huella?}`: devuelve `{ok, sha, espacio}`.
  - Con `huella`, falla con 400 si los archivos cambiaron desde que se revisaron. La interfaz siempre la envía.
  - 409 si hay una IA respondiendo.
- `POST /espacio-git/pr` con `{conv, titulo, cuerpo?}`: hace push solo por https o ssh.
  - Si el remoto es de GitHub y está `gh`, abre el PR. Devuelve `{ok, url, aviso, espacio}`.
  - Si `gh` falta o falla, `url` es el enlace de comparar de GitHub.
- `POST /espacio-git/cerrar` con `{conv, borrar_rama?}`: devuelve `{ok}`.
- `POST /borrar-conversacion` en una conversación cuyo espacio tiene cambios sin commit devuelve `409 {codigo: "cambios_sin_commit"}`.
  - La interfaz pide confirmación y reintenta con `descartar_cambios: true`. La rama se conserva siempre.

## Seguridad
- Git se lanza sin hooks ni fsmonitor, con `--git-dir` y `--work-tree` explícitos. Parley nunca se fía del `.git` del worktree, que la IA puede reescribir.
- Antes de cada operación se rechaza:
  - Una config local que defina programas: filtros, `include`, editores, `sshCommand`, `extensions.worktreeConfig`, etc.
  - Un `config.worktree` en el gitdir del espacio.
- El push solo se hace por https o ssh (`protocol.allow=never` y `ext::` rechazado). `gh` hereda las mismas protecciones por `GIT_CONFIG_*`. Los errores de Git se muestran sin usuario ni token.
- Mensaje, título y cuerpo van por stdin o como valor de una opción, nunca como argumento suelto. La rama pasa por un slug y por `check-ref-format`.
- El registro (`espacios-git.json`, modo 0600) solo acepta ramas `parley/…` y un gitdir bajo `repo/.git/worktrees`. Al cerrar, solo se borra a mano la carpeta que Git registró como ese worktree o una que esté dentro de la carpeta de espacios.
- Interfaz: todo se pinta con `textContent`.

## Limitaciones conocidas
- Sin bubblewrap (Windows, o Linux sin `bwrap`), una IA podría escribir en el `.git` del repo. La comprobación de la config reduce el riesgo, pero entre comprobar y usar hay una ventana. Para trabajar con IAs no aisladas, conviene un repo sin datos sensibles.
- El commit incluye todo el worktree, también lo que no se puede revisar (binarios o archivos de más de 200 KB, que muestran su tamaño). La huella garantiza que es lo mismo que se revisó, pero no que se haya revisado cada archivo.
- La limpieza de huérfanos de Mejor de N confía en el `repo` de la marca de cada carpeta temporal y no comprueba que esté dentro de la carpeta de trabajo.
