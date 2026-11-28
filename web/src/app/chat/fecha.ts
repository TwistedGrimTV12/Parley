/** Fecha relativa en español, igual que `cuando()` de `app.js`: «hoy 14:05», «ayer 09:30», «3 oct 18:00». */
export function cuando(segundos: number, ahora: Date = new Date()): string {
  const d = new Date(segundos * 1000);
  const hora = d.toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === ahora.toDateString()) return `hoy ${hora}`;
  const ayer = new Date(ahora);
  ayer.setDate(ahora.getDate() - 1);
  if (d.toDateString() === ayer.toDateString()) return `ayer ${hora}`;
  const dia = d.toLocaleDateString('es', {
    day: 'numeric',
    month: 'short',
    year: d.getFullYear() === ahora.getFullYear() ? undefined : 'numeric',
  });
  return `${dia} ${hora}`;
}
