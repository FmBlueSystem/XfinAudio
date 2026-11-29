import assert from 'node:assert/strict';
import test from 'node:test';
import { eraPrompt, genreFitLine, generateFailedLine, generatingLine, openingGenreLine, rememberedNameLine } from '../.out/renderer/prep-guidance.js';
import { genreFit } from '../.out/renderer/genre-picker.js';
import { localizeReviewNotice, prepSummaries, spectralNotice } from '../.out/renderer/workflow.js';
import { strategyLabel } from '../.out/renderer/strategy-labels.js';

const catalog = { totalGenres: 3, seedTitle: 'Billie Jean', genreAvailable: true, groups: [
  { kind: 'compatible', genres: [{ name: 'Disco', count: 40 }, { name: 'Funk', count: 12 }] },
  { kind: 'library', genres: [{ name: 'Pop & Dance', count: 300 }] },
] };

test('S7: the opening track shows its genre, or says it has none', () => {
  assert.equal(openingGenreLine('Disco'), 'Género: Disco');
  assert.equal(openingGenreLine('  '), 'Género: sin género en la biblioteca');
  assert.equal(openingGenreLine(undefined), 'Género: sin género en la biblioteca');
});
test('S7: the seeded catalog decides whether a preferred genre is compatible', () => {
  assert.equal(genreFit(catalog, 'Disco'), 'compatible', 'the own genre is listed first among the compatible ones');
  assert.equal(genreFit(catalog, ' funk '), 'compatible');
  assert.equal(genreFit(catalog, 'Pop & Dance'), 'distinct');
  assert.equal(genreFit(catalog, 'Reggaetón'), null, 'a genre the catalog does not list is not judged');
  assert.equal(genreFit({ ...catalog, seedTitle: null }, 'Disco'), null, 'without an opening track there is nothing to compare');
  assert.equal(genreFit(null, 'Disco'), null);
});
test('S7: the compatible and the incompatible genre lines', () => {
  assert.equal(genreFitLine('Disco', 'Funk', 'compatible'), 'Compatible con la pista de apertura');
  assert.equal(genreFitLine('Disco', 'Pop & Dance', 'distinct'), 'Distinto al de la pista de apertura (Disco): la lista puede alejarse de su estilo');
  assert.equal(genreFitLine('Disco', 'disco', null), 'Compatible con la pista de apertura', 'the same genre is compatible before the catalog answers');
  assert.equal(genreFitLine('Disco', '', 'distinct'), '', 'no preferred genre, no line');
  assert.equal(genreFitLine('Disco', 'Funk', null), '', 'an unknown fit is never guessed');
});
test('S8: an opening track from 1982 with a remembered period asks before changing it', () => {
  assert.deepEqual(eraPrompt(1982, '1989', '1999'), {
    question: 'La pista de apertura es de 1982. ¿Usar su década (1980–1989)?',
    choices: [
      { action: 'decade', label: 'Usar 1980–1989', yearMin: '1980', yearMax: '1989' },
      { action: 'keep', label: 'Mantener la época actual (1989–1999)', yearMin: '1989', yearMax: '1999' },
      { action: 'none', label: 'Sin límite', yearMin: '', yearMax: '' },
    ],
  });
  assert.equal(eraPrompt(1982, '1989', '').choices[1].label, 'Mantener la época actual (desde 1989)');
  assert.equal(eraPrompt(1982, '', '1999').choices[1].label, 'Mantener la época actual (hasta 1999)');
});
test('S8: with no period set only the decade or no limit is offered', () => {
  assert.deepEqual(eraPrompt(2003, '', '').choices.map((choice) => choice.label), ['Usar 2000–2009', 'Sin límite']);
  assert.equal(eraPrompt(2003, ' ', '').question, 'La pista de apertura es de 2003. ¿Usar su década (2000–2009)?');
});
test('S8: no question for an opening with no year, or when the period already is its decade', () => {
  for (const year of [null, undefined, 0, 1850, 1982.5]) assert.equal(eraPrompt(year, '1989', '1999'), null);
  assert.equal(eraPrompt(1982, '1980', '1989'), null);
});
test('S8: the decade offered never runs past 2100', () => {
  assert.deepEqual(eraPrompt(2100, '', '').choices[0], { action: 'decade', label: 'Usar 2100–2100', yearMin: '2100', yearMax: '2100' });
  assert.equal(eraPrompt(2100, '', '').question, 'La pista de apertura es de 2100. ¿Usar su década (2100–2100)?');
  assert.equal(eraPrompt(2100, '2100', '2100'), null);
  assert.equal(eraPrompt(2099, '', '').choices[0].yearMax, '2099');
});
test('S9: the summary labels its parts and uses the Spanish strategy name', () => {
  const fields = { name: '90s', count: '20', minutes: '', role: '', start: '', end: '', genre: 'Pop & Dance', strategy: 'peak_time', required: [], excluded: [] };
  assert.equal(prepSummaries(fields, false, strategyLabel).music, 'Estrategia: Hora punta · Género: Pop & Dance · Nombre: 90s');
  assert.equal(prepSummaries({ ...fields, strategy: '', genre: '', name: '' }, false, strategyLabel).music, 'Estrategia: predeterminada');
  assert.equal(prepSummaries({ ...fields, end: 'b' }, false, strategyLabel).music, 'Estrategia: Hora punta · Género: Pop & Dance · Con pista de cierre · Nombre: 90s');
  assert.equal(rememberedNameLine('90s'), 'Nombre de la sesión anterior: 90s');
});
test('T12: the summary names the chosen época, with one or both ends, and nothing without one', () => {
  const fields = { name: '90s', count: '20', minutes: '', role: '', start: '', end: '', genre: 'Pop & Dance', strategy: 'peak_time', required: [], excluded: [] };
  assert.equal(prepSummaries({ ...fields, yearMin: '1980', yearMax: '1989' }, false, strategyLabel).music, 'Estrategia: Hora punta · Género: Pop & Dance · Época: 1980–1989 · Nombre: 90s');
  assert.equal(prepSummaries({ ...fields, yearMin: '1980', yearMax: '' }, false, strategyLabel).music, 'Estrategia: Hora punta · Género: Pop & Dance · Época: desde 1980 · Nombre: 90s');
  assert.equal(prepSummaries({ ...fields, yearMin: ' ', yearMax: '1989' }, false, strategyLabel).music, 'Estrategia: Hora punta · Género: Pop & Dance · Época: hasta 1989 · Nombre: 90s');
  assert.equal(prepSummaries({ ...fields, yearMin: '', yearMax: '' }, false, strategyLabel).music, 'Estrategia: Hora punta · Género: Pop & Dance · Nombre: 90s');
});
test('S10: the generating line names the variants, the engine step and the elapsed seconds', () => {
  assert.equal(generatingLine(3, 0), 'Generando 3 variantes… · 0 s');
  assert.equal(generatingLine(3, 4.7), 'Generando 3 variantes… · 4 s');
  assert.equal(generatingLine(3, 2, { index: 2, total: 3, label: 'Ordenando la variante equilibrada' }), 'Generando 3 variantes… · Paso 2 de 3 · Ordenando la variante equilibrada · 2 s');
  assert.equal(generateFailedLine('El servicio local no respondió.'), 'No se pudo generar la lista. El servicio local no respondió.');
});
test('S11: the spectral changes read as plain Spanish with the raw codes kept as detail', () => {
  const raw = 'Cambios espectrales: MIXED→GREEN (1 vez), RED→BLUE (3 veces)';
  assert.deepEqual(spectralNotice(raw), { plain: 'El color del sonido cambia 4 veces en la lista: 1 vez de mezclado a verde y 3 veces de rojo a azul (mezclado: sin banda dominante, verde: medios, rojo: graves, azul: agudos).', detail: raw });
  assert.equal(spectralNotice('Cambios espectrales: red→blue (2 veces)').plain, 'El color del sonido cambia 2 veces en la lista: 2 veces de rojo a azul (rojo: graves, azul: agudos).');
  assert.equal(spectralNotice('Cambios espectrales: GREEN→MIXED (1 vez)').plain, 'El color del sonido cambia 1 vez en la lista: 1 vez de verde a mezclado (verde: medios, mezclado: sin banda dominante).');
  assert.equal(spectralNotice('Cambios espectrales: PURPLE→RED (1 vez)').plain, 'El color del sonido cambia 1 vez en la lista: 1 vez de otro color a rojo (rojo: graves).');
  assert.equal(spectralNotice('Tonalidad Camelot inválida'), null);
  assert.equal(localizeReviewNotice(raw), spectralNotice(raw).plain);
});
