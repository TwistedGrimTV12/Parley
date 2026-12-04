// Genera el Word «Parley — Documentación y Product Backlog» a partir de los .md del repo.
// Uso:  node build.js [carpetaRepo] [archivoSalida.docx]
// Por defecto: repo = raíz de este repositorio
//              salida = docs/Parley-Documentacion-y-Product-Backlog.docx
// Requiere: npm install (dependencia docx) dentro de esta carpeta.

const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType, Table, TableRow,
  TableCell, WidthType, ShadingType, BorderStyle, Footer, PageNumber, LevelFormat,
} = require('docx');

const RAIZ = process.argv[2] || path.resolve(__dirname, '..', '..');
const SALIDA = process.argv[3] || path.join(RAIZ, 'docs', 'Parley-Documentacion-y-Product-Backlog.docx');
// Carpeta opcional de borradores (4.º argumento).
const BORRADORES = process.argv[4] || null;
const ANCHO_TEXTO = 9638; // A4 con márgenes de 2 cm (twips)

// Orden y título de cada documento. Las rutas son relativas a RAIZ.
const PARTES = [
  {
    titulo: 'Parte 0: Seguimiento del desarrollo',
    docs: [
      ['docs/SEGUIMIENTO.md', 'Seguimiento por bloques'],
      ['CHANGELOG.md', 'Registro de cambios'],
    ],
  },
  {
    titulo: 'Parte 1: Product backlog',
    docs: [
      ['ROADMAP.md', 'Roadmap'],
      ['PRODUCT.md', 'Producto'],
      ['docs/PRODUCTO-VENTA-Y-MEJORAS.md', 'Producto: venta y mejoras'],
    ],
  },
  {
    titulo: 'Parte 2: Proyecto y arquitectura',
    docs: [
      ['README.md', 'README'],
      ['CONTEXTO.md', 'Contexto'],
      ['AGENTS.md', 'Agentes'],
      ['docs/adr/ADR-001-arquitectura.md', 'ADR-001: arquitectura'],
      ['DESIGN.md', 'Diseño'],
      ['web/README.md', 'Web: README'],
      ['docs/INSTALACION.md', 'Instalación'],
      ['docs/instalar-ias.md', 'Instalar IAs'],
      ['docs/HANDOFF-EQUIPO-SUBAGENTES-2026-11-29.md', 'Traspaso del equipo de subagentes'],
      ['docs/REVISION-ORQUESTADOR.md', 'Revisión del orquestador'],
    ],
  },
  {
    titulo: 'Parte 3: Seguridad',
    docs: [
      ['SEGURIDAD.md', 'Seguridad'],
      ['docs/AUDITORIA-SEGURIDAD-2026-11.md', 'Auditoría de seguridad 2026-11'],
      ['docs/seguridad/REPORT.md', 'Informe de seguridad'],
      ['docs/seguridad/REPORT-parte-claude.md', 'Informe de seguridad (parte Claude)'],
    ],
  },
  {
    titulo: 'Parte 4: Historial',
    docs: [['CAMBIOS.md', 'Cambios']],
  },
];

// ---------- utilidades de texto ----------

const numRefs = []; // una referencia de numeración por cada lista numerada (para reiniciar el conteo)

function inlineRuns(texto, base = {}) {
  const runs = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*|\[[^\]]+\]\([^)]+\))/g;
  let ultimo = 0;
  let m;
  while ((m = re.exec(texto))) {
    if (m.index > ultimo) runs.push(new TextRun({ ...base, text: texto.slice(ultimo, m.index) }));
    const tok = m[0];
    if (tok.startsWith('**')) {
      runs.push(...inlineRuns(tok.slice(2, -2), { ...base, bold: true }));
    } else if (tok.startsWith('`')) {
      runs.push(new TextRun({ ...base, text: tok.slice(1, -1), font: 'Consolas', size: 19 }));
    } else if (tok.startsWith('[')) {
      const enlace = tok.match(/^\[([^\]]+)\]/);
      runs.push(new TextRun({ ...base, text: enlace[1], color: '1F4E79', underline: {} }));
    } else {
      runs.push(...inlineRuns(tok.slice(1, -1), { ...base, italics: true }));
    }
    ultimo = m.index + tok.length;
  }
  if (ultimo < texto.length) runs.push(new TextRun({ ...base, text: texto.slice(ultimo) }));
  if (runs.length === 0) runs.push(new TextRun({ ...base, text: '' }));
  return runs;
}

function espacio(despues = 120) {
  return new Paragraph({ spacing: { before: 0, after: despues }, children: [new TextRun('')] });
}

function separador() {
  return new Paragraph({
    spacing: { before: 120, after: 120 },
    border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: 'BFBFBF', space: 1 } },
    children: [new TextRun('')],
  });
}

function tabla(filas) {
  const n = Math.max(...filas.map((f) => f.length));
  const w = Math.floor(ANCHO_TEXTO / n);
  return new Table({
    width: { size: ANCHO_TEXTO, type: WidthType.DXA },
    columnWidths: Array(n).fill(w),
    rows: filas.map(
      (fila, ri) =>
        new TableRow({
          tableHeader: ri === 0,
          children: Array.from(
            { length: n },
            (_, ci) =>
              new TableCell({
                width: { size: w, type: WidthType.DXA },
                shading: ri === 0 ? { type: ShadingType.CLEAR, fill: 'D9E2F3', color: 'auto' } : undefined,
                margins: { top: 60, bottom: 60, left: 100, right: 100 },
                children: [
                  new Paragraph({
                    spacing: { before: 0, after: 0 },
                    children: inlineRuns(fila[ci] || '', ri === 0 ? { size: 18, bold: true } : { size: 18 }),
                  }),
                ],
              }),
          ),
        }),
    ),
  });
}

// ---------- conversor Markdown -> bloques docx ----------

function mdABloques(md, desplazamiento) {
  const lineas = md.replace(/\r/g, '').split('\n');
  const out = [];
  let parrafo = [];
  let numeradaActiva = null; // referencia de la lista numerada en curso

  const vaciarParrafo = () => {
    if (parrafo.length) {
      out.push(new Paragraph({ children: inlineRuns(parrafo.join(' ')) }));
      parrafo = [];
    }
  };

  let i = 0;
  while (i < lineas.length) {
    const linea = lineas[i];

    // bloque de código
    if (/^\s*```/.test(linea)) {
      vaciarParrafo();
      numeradaActiva = null;
      const codigo = [];
      i++;
      while (i < lineas.length && !/^\s*```/.test(lineas[i])) codigo.push(lineas[i++]);
      i++;
      for (const c of codigo) {
        out.push(
          new Paragraph({
            spacing: { before: 0, after: 0 },
            indent: { left: 284 },
            shading: { type: ShadingType.CLEAR, fill: 'F2F2F2', color: 'auto' },
            children: [new TextRun({ text: c.length ? c : ' ', font: 'Consolas', size: 18 })],
          }),
        );
      }
      out.push(espacio(120));
      continue;
    }

    // comentarios HTML
    if (/^\s*<!--/.test(linea)) {
      while (i < lineas.length && !/-->/.test(lineas[i])) i++;
      i++;
      continue;
    }

    if (/^\s*$/.test(linea)) {
      vaciarParrafo();
      numeradaActiva = null;
      i++;
      continue;
    }

    // separador horizontal
    if (/^\s*(---+|\*\*\*+)\s*$/.test(linea)) {
      vaciarParrafo();
      numeradaActiva = null;
      out.push(separador());
      i++;
      continue;
    }

    // encabezados
    const h = linea.match(/^(#{1,6})\s+(.*)$/);
    if (h) {
      vaciarParrafo();
      numeradaActiva = null;
      const nivel = Math.min(h[1].length + desplazamiento, 6);
      out.push(
        new Paragraph({
          heading: HeadingLevel[`HEADING_${nivel}`],
          children: inlineRuns(h[2].replace(/\*\*/g, '')),
        }),
      );
      i++;
      continue;
    }

    // tabla: línea con | seguida de línea separadora
    if (/^\s*\|/.test(linea) && i + 1 < lineas.length && /^\s*\|?\s*:?-{2,}/.test(lineas[i + 1])) {
      vaciarParrafo();
      numeradaActiva = null;
      const filas = [];
      const partir = (l) => l.trim().replace(/^\|/, '').replace(/\|\s*$/, '').split('|').map((c) => c.trim());
      filas.push(partir(linea));
      i += 2;
      while (i < lineas.length && /^\s*\|/.test(lineas[i])) filas.push(partir(lineas[i++]));
      out.push(tabla(filas));
      out.push(espacio(160));
      continue;
    }

    // cita
    const cita = linea.match(/^\s*>\s?(.*)$/);
    if (cita) {
      vaciarParrafo();
      numeradaActiva = null;
      out.push(
        new Paragraph({
          indent: { left: 284 },
          border: { left: { style: BorderStyle.SINGLE, size: 18, color: '8EAADB', space: 8 } },
          children: inlineRuns(cita[1], { italics: true, color: '404040' }),
        }),
      );
      i++;
      continue;
    }

    // listas
    const bullet = linea.match(/^(\s*)[-*+]\s+(.*)$/);
    const numero = linea.match(/^(\s*)\d+[.)]\s+(.*)$/);
    if (bullet || numero) {
      vaciarParrafo();
      const coincidencia = bullet || numero;
      const nivel = Math.min(Math.floor(coincidencia[1].length / 2), 2);
      let referencia;
      if (bullet) {
        referencia = 'vinetas';
        numeradaActiva = null;
      } else {
        if (!numeradaActiva) {
          numeradaActiva = `lista-${numRefs.length + 1}`;
          numRefs.push(numeradaActiva);
        }
        referencia = numeradaActiva;
      }
      out.push(
        new Paragraph({
          numbering: { reference: referencia, level: nivel },
          spacing: { after: 60 },
          children: inlineRuns(coincidencia[2]),
        }),
      );
      i++;
      continue;
    }

    // párrafo normal (líneas consecutivas se unen)
    numeradaActiva = null;
    parrafo.push(linea.trim());
    i++;
  }
  vaciarParrafo();
  return out;
}

// ---------- datos del proyecto ----------

function leerVersion() {
  try {
    return fs.readFileSync(path.join(RAIZ, 'VERSION'), 'utf8').trim();
  } catch {
    return 'desconocida';
  }
}

function leerRama() {
  try {
    return execSync('git branch --show-current', { cwd: RAIZ, encoding: 'utf8' }).trim() || 'desconocida';
  } catch {
    return 'desconocida';
  }
}

// ---------- construcción del documento ----------

function portada(version, fecha, rama) {
  const grande = (texto, tam, extra = {}) =>
    new Paragraph({ alignment: AlignmentType.LEFT, spacing: { after: 200 }, children: [new TextRun({ text: texto, size: tam, ...extra })] });
  return [
    espacio(2400),
    grande('Parley', 96, { bold: true, color: '1F3864' }),
    grande('Documentación, seguimiento y Product Backlog', 40, { color: '2F5496' }),
    espacio(600),
    grande(`Versión ${version}`, 26),
    grande(`Fecha: ${fecha}`, 26),
    grande(`Rama: ${rama}`, 26),
    espacio(400),
    grande('Control del documento', 28, { bold: true, color: '2F5496' }),
    tabla([
      ['Campo', 'Valor'],
      ['Tipo', 'Documento de seguimiento de software'],
      ['Versión del producto', version],
      ['Fecha de generación', fecha],
      ['Rama', rama],
      ['Elaboración', 'Claude (documentación), Codex (código y PRs), Gemini (revisión y auditoría)'],
      ['Distribución', 'Solo repositorio privado'],
    ]),
    new Paragraph({ children: [new TextRun({ text: '', break: 1 })], pageBreakBefore: true, spacing: { after: 0 } }),
  ];
}

function indice() {
  const bloques = [new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun('Índice')] })];
  for (const parte of PARTES) {
    bloques.push(
      new Paragraph({
        spacing: { before: 200, after: 80 },
        children: [new TextRun({ text: parte.titulo, bold: true, size: 24 })],
      }),
    );
    for (const [archivo, titulo] of parte.docs) {
      bloques.push(
        new Paragraph({
          indent: { left: 425 },
          spacing: { after: 40 },
          children: [
            new TextRun({ text: titulo, size: 21 }),
            new TextRun({ text: `  (${archivo})`, size: 17, color: '7F7F7F' }),
          ],
        }),
      );
    }
  }
  return bloques;
}

function contenidoParte(parte) {
  const bloques = [
    new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun(parte.titulo)] }),
  ];
  for (const [archivo, titulo] of parte.docs) {
    bloques.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(titulo)] }));
    bloques.push(
      new Paragraph({
        spacing: { after: 160 },
        children: [new TextRun({ text: `Archivo original: ${archivo}`, italics: true, size: 18, color: '7F7F7F' })],
      }),
    );
    let ruta = path.join(RAIZ, archivo);
    if (!fs.existsSync(ruta) && BORRADORES) ruta = path.join(BORRADORES, path.basename(archivo));
    if (!fs.existsSync(ruta)) {
      console.warn(`AVISO: no existe ${ruta}`);
      bloques.push(new Paragraph({ children: [new TextRun({ text: 'Documento no encontrado.', italics: true, color: 'C00000' })] }));
      continue;
    }
    let md = fs.readFileSync(ruta, 'utf8')
      .replace(/^---\n[\s\S]*?\n---\n/, '')
      .replace(/\/home\/[A-Za-z0-9._-]+/g, '~'); // no publicar rutas de usuario en el Word
    // el primer encabezado # ya lo pone el generador como título de sección
    md = md.replace(/^\s*#\s+[^\n]*\n*/, '');
    bloques.push(...mdABloques(md, 2));
  }
  return bloques;
}

async function main() {
  const version = leerVersion();
  const rama = leerRama();
  const fecha = new Date().toLocaleDateString('es-ES', { day: 'numeric', month: 'long', year: 'numeric' });

  const children = [
    ...portada(version, fecha, rama),
    ...indice(),
  ];
  for (const parte of PARTES) children.push(...contenidoParte(parte));

  const doc = new Document({
    creator: 'Parley',
    title: 'Parley — Documentación y Product Backlog',
    styles: {
      default: {
        document: { run: { font: 'Calibri', size: 21 }, paragraph: { spacing: { after: 120, line: 276 } } },
        heading1: { run: { size: 34, bold: true, color: '1F3864' }, paragraph: { spacing: { before: 360, after: 200 } } },
        heading2: { run: { size: 28, bold: true, color: '2F5496' }, paragraph: { spacing: { before: 320, after: 120 } } },
        heading3: { run: { size: 24, bold: true, color: '2F5496' }, paragraph: { spacing: { before: 240, after: 100 } } },
        heading4: { run: { size: 22, bold: true, color: '404040' }, paragraph: { spacing: { before: 200, after: 80 } } },
      },
    },
    numbering: {
      config: [
        {
          reference: 'vinetas',
          levels: [
            { level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 425, hanging: 283 } } } },
            { level: 1, format: LevelFormat.BULLET, text: '–', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 851, hanging: 283 } } } },
            { level: 2, format: LevelFormat.BULLET, text: '·', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 1276, hanging: 283 } } } },
          ],
        },
        ...numRefs.map((ref) => ({
          reference: ref,
          levels: [
            { level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 425, hanging: 283 } } } },
            { level: 1, format: LevelFormat.LOWER_LETTER, text: '%2)', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 851, hanging: 283 } } } },
            { level: 2, format: LevelFormat.LOWER_ROMAN, text: '%3.', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 1276, hanging: 283 } } } },
          ],
        })),
      ],
    },
    sections: [
      {
        properties: {
          page: {
            size: { width: 11906, height: 16838 },
            margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 },
          },
        },
        footers: {
          default: new Footer({
            children: [
              new Paragraph({
                alignment: AlignmentType.CENTER,
                children: [new TextRun({ children: ['Parley · Página ', PageNumber.CURRENT], size: 16, color: '808080' })],
              }),
            ],
          }),
        },
        children,
      },
    ],
  });

  const buffer = await Packer.toBuffer(doc);
  fs.writeFileSync(SALIDA, buffer);
  console.log(`Generado: ${SALIDA} (${buffer.length} bytes, versión ${version}, rama ${rama})`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
