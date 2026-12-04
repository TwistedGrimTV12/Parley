# Generador del Word de seguimiento de Parley

Convierte los documentos Markdown del repositorio en `docs/Parley-Documentacion-y-Product-Backlog.docx`. El Word se guarda solo en este repositorio privado.

```bash
cd tools/generador-docx-parley
npm ci
node build.js
```

También acepta `node build.js <carpetaRepo> <salida.docx> [carpetaBorradores]`. La carpeta de borradores es opcional y solo sirve para preparar documentos que aún no se hayan incorporado al repositorio. Cada vez que cambie el seguimiento, el registro de cambios o cualquier documento incluido, vuelve a generar el Word y registra ambos cambios en el mismo PR.
