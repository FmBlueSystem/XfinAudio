/**
 * Crear lista guidance copy (S7–S10): what the form tells the user about the opening track's
 * genre and decade, the name a previous session left behind, and a generation in progress.
 * Presentation only: nothing here changes a field; the form applies a choice the user made.
 */
import { stageLine } from './operation-status.js';
import type { OperationStage } from './operation-status.js';
import { sameGenre } from './genre-picker.js';

/** Whether a preferred genre mixes with the opening track, as the seeded genre catalog ranks it. */
export type GenreFit = 'compatible' | 'distinct' | null;
export interface EraChoice { action: 'decade' | 'keep' | 'none'; label: string; yearMin: string; yearMax: string; }
export interface EraPrompt { question: string; choices: EraChoice[]; }
export const GENERATE_RETRY = 'Reintentar';
export const REMEMBERED_NAME_CLEAR = 'Borrar';
export const PREP_VARIANT_COUNT = 3;

export function openingGenreLine(genre: string | undefined): string {
  return `Género: ${genre?.trim() || 'sin género en la biblioteca'}`;
}
/** A line only when the answer is known: the same genre, or the catalog's compatible group. */
export function genreFitLine(opening: string, preferred: string, fit: GenreFit): string {
  if (!preferred.trim()) return '';
  if ((opening.trim() && sameGenre(opening, preferred)) || fit === 'compatible') return 'Compatible con la pista de apertura';
  if (fit === 'distinct') return `Distinto al de la pista de apertura (${opening.trim() || 'sin género'}): la lista puede alejarse de su estilo`;
  return '';
}
const validYear = (year: number | null | undefined): year is number => Number.isInteger(year) && Number(year) >= 1900 && Number(year) <= 2100;
function periodLabel(yearMin: string, yearMax: string): string {
  if (yearMin && yearMax) return `${yearMin}–${yearMax}`;
  return yearMin ? `desde ${yearMin}` : `hasta ${yearMax}`;
}
/**
 * S8: the opening track's decade is offered, never applied. No question when its year is
 * unknown or the period already is that decade.
 */
export function eraPrompt(year: number | null | undefined, yearMin: string, yearMax: string): EraPrompt | null {
  if (!validYear(year)) return null;
  // The decade never runs past the last valid year (2100 offers 2100–2100, not 2100–2109).
  const from = String(Math.floor(year / 10) * 10), to = String(Math.min(Math.floor(year / 10) * 10 + 9, 2100));
  const min = yearMin.trim(), max = yearMax.trim();
  if (min === from && max === to) return null;
  const choices: EraChoice[] = [{ action: 'decade', label: `Usar ${from}–${to}`, yearMin: from, yearMax: to }];
  if (min || max) choices.push({ action: 'keep', label: `Mantener la época actual (${periodLabel(min, max)})`, yearMin: min, yearMax: max });
  choices.push({ action: 'none', label: 'Sin límite', yearMin: '', yearMax: '' });
  return { question: `La pista de apertura es de ${year}. ¿Usar su década (${from}–${to})?`, choices };
}
export function rememberedNameLine(name: string): string { return `Nombre de la sesión anterior: ${name}`; }
/** «Generando 3 variantes… · Paso 2 de 3 · Preparando alternativa equilibrada · 2 s». */
export function generatingLine(variants: number, elapsedSeconds: number, stage?: OperationStage | null): string {
  const step = stageLine(stage ? { index: stage.index, total: stage.total, label: stage.label } : null);
  return [`Generando ${variants} variantes…`, step, `${Math.max(0, Math.floor(elapsedSeconds))} s`].filter(Boolean).join(' · ');
}
export function generateFailedLine(reason: string): string { return `No se pudo generar la lista. ${reason}`; }
