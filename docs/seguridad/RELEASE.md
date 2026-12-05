# Guía de release de Parley

Procedimiento para generar, firmar offline y publicar una nueva versión de Parley en `TwistedGrimTV12/Parley-releases`.

---

## Requisitos previos

- Estar en la rama `main`, limpia y sincronizada con `origin/main`.
- Tener `gh` autenticado con permisos sobre:
  - `TwistedGrimTV12/Parley` (repositorio privado de código y borradores).
  - `TwistedGrimTV12/Parley-releases` (repositorio público de distribución).
- Contar con la clave privada de firma offline en `~/.config/parley-releases/clave_privada.hex` (permisos `600`, nunca dentro del repositorio).
- Confirmar que la clave pública embebida en `actualizador.py` (`CLAVES_RELEASE_HEX`) corresponde a la versión actual:
  ```python
  CLAVES_RELEASE_HEX = ("083c9a21f2fbf676962bbbcee1a4f59a9268d6ffb76563b3d350d91016967233",)
  ```

---

## 1. Preparar versión y build en `main`

1. Edita el archivo `VERSION` en la raíz del proyecto con el formato canónico `X.Y.Z` (ASCII, sin prefijo `v`).
2. Si hubo cambios en el frontend Angular (`web/`), compílalo y asegúrate de commitear `web/dist`:
   ```fish
   cd ~/proyectos/chat-ias-v2-mejorado/web
   npm ci
   npm run build
   ```
   > El paquete se genera con `git archive HEAD`, por lo que `release.yml` fallará si `web/dist` no está al día y commiteado.
3. Ejecuta las pruebas locales antes de commitear:
   ```fish
   cd ~/proyectos/chat-ias-v2-mejorado
   python3 -m unittest discover -s tests -v
   node --check app.js
   ```
4. Haz commit de los cambios y súbelos a `main`:
   ```fish
   git status
   git add VERSION web/dist ...
   git commit -m "Preparar release vX.Y.Z"
   git push origin main
   ```

---

## 2. Crear y subir el tag

Crea un tag anotado con prefijo `v` coincidente con `VERSION` y súbelo:

```fish
git tag -a vX.Y.Z -m "Parley vX.Y.Z"
git push origin vX.Y.Z
```

Al subir `v*`, GitHub Actions ejecuta `.github/workflows/release.yml`:
1. **Job `release`**:
   - Verifica que el tag forme parte de la historia de `main`.
   - Comprueba que `VERSION` coincida con `vX.Y.Z` y que existan `claves_release()` en `actualizador.py`.
   - Ejecuta pruebas de Python (`unittest`), `node --check app.js`, pruebas de `web/`, `npm audit --audit-level=high`, `npm run build` y verifica que `web/dist` no tenga diferencias sin commitear.
   - Empaqueta el `.zip` plano desde `git archive HEAD` excluyendo material interno (`.git*`, `tests/`, `e2e/`, `tools/`, `empaquetado/`, `web/src/`, `docs/seguridad/`, `docs/superpowers/`, `docs/adr/`, documentos de diseño/auditoría internos, etc.).
   - Genera el `.sha256` y sube el artefacto `release-sin-firmar`.
2. **Job `borrador`** (environment `publicacion`):
   - Descarga `release-sin-firmar` y crea un **borrador** en `TwistedGrimTV12/Parley` con `Parley-vX.Y.Z.zip` y `Parley-vX.Y.Z.zip.sha256`.

---

## 3. Descargar, revisar y firmar offline

Cuando el workflow termine correctamente, descarga los archivos del borrador en `fish`:

```fish
set VER vX.Y.Z
mkdir -p /tmp/release-$VER
gh release download $VER --repo TwistedGrimTV12/Parley --dir /tmp/release-$VER
cd /tmp/release-$VER
sha256sum -c Parley-$VER.zip.sha256
```

> Si `gh release download` no encuentra el borrador por tag, descarga el artefacto `release-sin-firmar` directamente del último run del workflow `release.yml` (y verifica después con `sha256sum -c`):
> ```fish
> set RUN_ID (gh run list --repo TwistedGrimTV12/Parley --workflow release.yml --limit 1 --json databaseId -q '.[0].databaseId')
> gh run download $RUN_ID -n release-sin-firmar --repo TwistedGrimTV12/Parley --dir /tmp/release-$VER
> ```

Inspecciona el contenido del zip para confirmar que no incluya archivos internos ni `web/node_modules/`:

```fish
unzip -l /tmp/release-$VER/Parley-$VER.zip | less
```

Firma el paquete offline y verifica localmente la firma con la clave pública:

```fish
python3 -I ~/proyectos/chat-ias-v2-mejorado/tools/firma_release.py firmar \
  /tmp/release-$VER/Parley-$VER.zip --tag $VER

python3 -I ~/proyectos/chat-ias-v2-mejorado/tools/firma_release.py verificar \
  /tmp/release-$VER/Parley-$VER.zip \
  --tag $VER \
  --publica 083c9a21f2fbf676962bbbcee1a4f59a9268d6ffb76563b3d350d91016967233
```

Debe imprimir `Firma creada:` en el primer paso (creando `Parley-$VER.zip.sig`) y `Firma verificada.` en el segundo.

---

## 4. Publicar en `TwistedGrimTV12/Parley-releases`

Desde la 0.2.5 el actualizador lee `latest.json` (descarga web, sin cuota de la API de GitHub). **Es obligatorio subirlo en cada release**; si falta, el cliente usa la redirección de `/releases/latest`, pero sin notas. Genera el archivo con las notas para clientes y súbelo junto al resto:

```fish
python3 -I ~/proyectos/chat-ias-v2-mejorado/tools/firma_release.py latest \
  --tag $VER --notas /tmp/release-$VER/notas.md --salida /tmp/release-$VER/latest.json
```

Sube el `.zip`, la firma `.sig`, el `.sha256` y `latest.json` al repositorio público:

```fish
gh release create $VER \
  /tmp/release-$VER/latest.json \
  /tmp/release-$VER/Parley-$VER.zip \
  /tmp/release-$VER/Parley-$VER.zip.sig \
  /tmp/release-$VER/Parley-$VER.zip.sha256 \
  --repo TwistedGrimTV12/Parley-releases \
  --title "Parley $VER" \
  --notes "Resumen de cambios para usuarios."
```

---

## 5. Verificación post-publicación

1. Comprueba que `actualizador.ultimo_release()` resuelve la nueva versión:
   ```fish
   cd ~/proyectos/chat-ias-v2-mejorado
   python3 -c 'import actualizador; print(actualizador.ultimo_release())'
   ```
2. Descarga lo publicado desde el repo público y vuelve a verificar la firma:
   ```fish
   mkdir -p /tmp/verif-pub-$VER
   gh release download $VER --repo TwistedGrimTV12/Parley-releases --dir /tmp/verif-pub-$VER
   python3 -I ~/proyectos/chat-ias-v2-mejorado/tools/firma_release.py verificar \
     /tmp/verif-pub-$VER/Parley-$VER.zip \
     --tag $VER \
     --publica 083c9a21f2fbf676962bbbcee1a4f59a9268d6ffb76563b3d350d91016967233
   ```
3. *(Opcional, recomendado si se modificó `actualizador.py`)* Prueba la actualización de punta a punta en una carpeta temporal: extrae el `.zip`, ajusta su `VERSION` a una versión anterior, coloca un `config.json` ficticio y ejecuta `actualizador.comprobar()` y `actualizador.actualizar()` para confirmar que aplica los cambios y respeta los datos protegidos.

---

## 6. Limpieza

Borra los temporales locales:

```fish
rm -r /tmp/release-$VER /tmp/verif-pub-$VER
```

Si deseas eliminar el borrador del repositorio privado `TwistedGrimTV12/Parley` (esto **conserva** el tag Git):

```fish
gh release delete $VER --repo TwistedGrimTV12/Parley --yes
```

---

## 7. Clave de firma (respaldo y rotación)

### Respaldo cifrado

Para crear un respaldo cifrado de `~/.config/parley-releases/clave_privada.hex`:

```fish
gpg --symmetric --cipher-algo AES256 --no-symkey-cache \
  -o ~/clave_privada.hex.gpg ~/.config/parley-releases/clave_privada.hex
chmod 600 ~/clave_privada.hex.gpg
gpg --decrypt --no-symkey-cache ~/clave_privada.hex.gpg | cmp - ~/.config/parley-releases/clave_privada.hex; and echo "Respaldo verificado"
```

Copia `~/clave_privada.hex.gpg` a un medio externo o gestor de contraseñas, guarda la frase de paso por separado y borra `~/clave_privada.hex.gpg`.

### Rotación de clave

`actualizador.py` usa una clave pública única en `CLAVES_RELEASE_HEX` (con soporte de transición mediante versión puente). Si alguna vez necesitas rotar la clave:

1. Genera el nuevo par fuera del repo con `tools/firma_release.py generar --privada <nueva_ruta>`.
2. Publica primero una **versión puente** firmada con la **clave anterior**, cuyo `actualizador.py` **sustituya** la clave antigua por la **nueva clave pública** en `CLAVES_RELEASE_HEX`. Debe quedar una tupla de un solo elemento: `claves_release()` exige `len == 1`, así que no pongas ambas claves.
3. Una vez que los clientes actualicen a esa versión puente, las releases siguientes ya deben firmarse con la clave nueva.
