import assert from 'node:assert/strict';
import test from 'node:test';

// S7–S11 through the real app: the Crear lista form and the review, driven by the same
// lightweight DOM the other renderer tests use.
const tracks = [
  { id: 'a'.repeat(64), title: 'Billie Jean', artist: 'Michael Jackson', bpm: 117, key: '10A', energy: 6, duration: 290, genre: 'Disco', year: 1982 },
  { id: 'b'.repeat(64), title: 'Untagged', artist: 'Artist', bpm: 118, key: '10A', energy: 6, duration: 200, genre: '', year: null },
  { id: 'c'.repeat(64), title: 'Other', artist: 'Artist', bpm: 119, key: '9A', energy: 6, duration: 200, genre: 'Pop & Dance', year: 1995 },
];
const strategies = [{ name: 'balanced', displayName: 'Equilibrada', description: 'Continuidad', requiresVibeMetadata: false }, { name: 'peak_time', displayName: 'Peak time', description: 'Alta energía', requiresVibeMetadata: false }];
const planId = 'e80f5eca-8a03-4ed3-b832-c05e9be6566c';
const variants = ['safe', 'balanced', 'adventurous'].map((name) => ({ name, description: `${name} real`, trackCount: 2, readiness: 'ready', warnings: [], blockers: [], qualityScore: 0.8 }));
const review = (patch = {}) => ({ reviewId: 'fresh', planId, variants, tracks: tracks.slice(0, 2), warnings: [], blockers: [], name: 'Sesión equilibrada', variant: 'balanced', readiness: 'ready', ...patch });
const catalog = { totalGenres: 3, seedTitle: 'Billie Jean', genreAvailable: true, groups: [
  { kind: 'compatible', genres: [{ name: 'Disco', count: 40 }, { name: 'Funk', count: 12 }] },
  { kind: 'library', genres: [{ name: 'Pop & Dance', count: 300 }] },
] };

class Element extends EventTarget {
  textContent = ''; value = ''; disabled = false; hidden = false; open = false; dataset = {}; children = []; attrs = {}; classes = new Set(); selectedOptions = []; tagName = 'div';
  get options() { return this.children; }
  classList = { toggle: (name, enabled) => { if (enabled) this.classes.add(name); else this.classes.delete(name); }, contains: (name) => this.classes.has(name) };
  setAttribute(name, value) { this.attrs[name] = value; }
  removeAttribute(name) { delete this.attrs[name]; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  closest() { return null; }
  focus() { document.activeElement = this; }
}
const lastForm = (patch = {}) => ({ targetTrackCount: null, targetMinutes: null, strategy: null, slotRole: null, name: null, startTrackId: null, endTrackId: null, yearMin: null, yearMax: null, ...patch });
const prepSettings = (patch = {}, form = {}) => ({ revision: 'a'.repeat(64), requiredTrackIds: [], excludedTrackIds: [], genreFocus: '', unavailableRequiredCount: 0, unavailableExcludedCount: 0, lastForm: lastForm(form), ...patch });
const tick = () => new Promise((resolve) => setImmediate(resolve));
const settle = async (count = 10) => { for (let index = 0; index < count; index++) await tick(); };
const descendants = (element) => [element, ...element.children.flatMap(descendants)];
const text = (node) => [node.textContent, ...node.children.map(text)].join(' ').replace(/\s+/g, ' ').trim();
let sequence = 0;
async function fixture({ settings = prepSettings(), ...overrides } = {}) {
  const elements = new Map();
  const get = (id) => { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); };
  const oldDocument = globalThis.document; const oldWindow = globalThis.window;
  get('prep-count').value = '2'; get('metadata-filter').value = 'all';
  let progress; const generated = [];
  const api = { listLibrary: async () => ({ tracks, count: tracks.length }), getPrepCatalog: async () => ({ strategies }), onProgress: (callback) => { progress = callback; return () => {}; }, generatePrep: async (input) => { generated.push(input); return review(); }, listPlaylists: async () => [], cancelCurrent: async () => {}, prepSettings: async () => settings, savePrepSettings: async (input) => prepSettings({ ...input, revision: 'b'.repeat(64) }), prepGenres: async () => catalog, ...overrides };
  globalThis.document = { getElementById: get, createElement: (tag) => Object.assign(new Element(), { tagName: tag }), querySelectorAll: (selector) => selector === '[data-mutation]' ? [...elements.values()].flatMap(descendants).filter((node) => 'mutation' in node.dataset) : [], title: '' };
  globalThis.window = Object.assign(new EventTarget(), { xfin: api });
  await import(`../.out/renderer/app.js?guidanceTest=${++sequence}`); await settle();
  const button = (id, caption) => descendants(get(id)).find((node) => node.textContent === caption);
  return { get, generated, button, progress: (event) => progress(event), submit: async () => { get('prep-form').dispatchEvent(new Event('submit', { cancelable: true })); await tick(); }, restore: () => { globalThis.document = oldDocument; globalThis.window = oldWindow; } };
}

test('S7: the opening track shows its genre and an incompatible preferred genre is called out', async () => {
  const f = await fixture({ settings: prepSettings({ genreFocus: 'Pop & Dance' }, { startTrackId: tracks[0].id }) });
  try {
    assert.equal(f.get('prep-opening-genre').hidden, false);
    assert.equal(f.get('prep-opening-genre').textContent, 'Género: Disco');
    assert.equal(f.get('prep-genre-fit').hidden, false);
    assert.equal(f.get('prep-genre-fit').textContent, 'Distinto al de la pista de apertura (Disco): la lista puede alejarse de su estilo');
    f.get('prep-genre').value = 'Funk'; f.get('prep-genre').dispatchEvent(new Event('input'));
    assert.equal(f.get('prep-genre-fit').textContent, 'Compatible con la pista de apertura');
    f.get('prep-genre').value = ''; f.get('prep-genre').dispatchEvent(new Event('input'));
    assert.equal(f.get('prep-genre-fit').hidden, true, 'no preferred genre, no compatibility line');
  } finally { f.restore(); }
});
test('S7: without an opening track there is no genre line', async () => {
  const f = await fixture();
  try { assert.equal(f.get('prep-opening-genre').hidden, true); assert.equal(f.get('prep-genre-fit').hidden, true); } finally { f.restore(); }
});
test('S8: a remembered period is never changed silently; «Usar 1980–1989» applies the decade', async () => {
  const f = await fixture({ settings: prepSettings({}, { startTrackId: tracks[0].id, yearMin: 1989, yearMax: 1999 }) });
  try {
    assert.equal(f.get('prep-era-choice').hidden, false);
    assert.equal(f.get('prep-era-question').textContent, 'La pista de apertura es de 1982. ¿Usar su década (1980–1989)?');
    assert.deepEqual(f.get('prep-era-actions').children.map((node) => node.textContent), ['Usar 1980–1989', 'Mantener la época actual (1989–1999)', 'Sin límite']);
    assert.equal(f.get('prep-year-min').value, '1989', 'asking changes nothing');
    assert.equal(f.get('prep-year-max').value, '1999');
    f.button('prep-era-actions', 'Usar 1980–1989').dispatchEvent(new Event('click'));
    assert.equal(f.get('prep-year-min').value, '1980'); assert.equal(f.get('prep-year-max').value, '1989');
    assert.equal(f.get('prep-era-choice').hidden, true, 'an answered question goes away');
    assert.match(f.get('prep-options-summary').textContent, /· Época: 1980–1989$/, 'T12: the summary names the chosen época');
    await f.submit();
    assert.equal(f.generated[0].yearMin, 1980); assert.equal(f.generated[0].yearMax, 1989);
  } finally { f.restore(); }
});
test('S8: «Mantener la época actual» keeps the remembered period and stops asking for that opening', async () => {
  const f = await fixture({ settings: prepSettings({}, { startTrackId: tracks[0].id, yearMin: 1989, yearMax: 1999 }) });
  try {
    f.button('prep-era-actions', 'Mantener la época actual (1989–1999)').dispatchEvent(new Event('click'));
    assert.equal(f.get('prep-year-min').value, '1989'); assert.equal(f.get('prep-year-max').value, '1999');
    assert.equal(f.get('prep-era-choice').hidden, true);
    f.get('prep-name').dispatchEvent(new Event('input'));
    assert.equal(f.get('prep-era-choice').hidden, true, 'another edit does not ask again');
  } finally { f.restore(); }
});
test('S8: with no period set the choice is the decade or no limit, and «Sin límite» keeps it open', async () => {
  const f = await fixture({ settings: prepSettings({}, { startTrackId: tracks[0].id }) });
  try {
    assert.deepEqual(f.get('prep-era-actions').children.map((node) => node.textContent), ['Usar 1980–1989', 'Sin límite']);
    f.button('prep-era-actions', 'Sin límite').dispatchEvent(new Event('click'));
    assert.equal(f.get('prep-year-min').value, ''); assert.equal(f.get('prep-year-max').value, '');
    assert.doesNotMatch(f.get('prep-options-summary').textContent, /Época/, 'T12: no época, nothing in the summary');
    assert.equal(f.get('prep-era-choice').hidden, true);
  } finally { f.restore(); }
});
test('S8: an opening track with no year asks nothing', async () => {
  const f = await fixture({ settings: prepSettings({}, { startTrackId: tracks[1].id, yearMin: 1989, yearMax: 1999 }) });
  try { assert.equal(f.get('prep-era-choice').hidden, true); assert.equal(f.get('prep-year-min').value, '1989'); } finally { f.restore(); }
});
test('S9: the summary is labelled in Spanish and the remembered name can be cleared', async () => {
  const f = await fixture({ settings: prepSettings({ genreFocus: 'Pop & Dance' }, { strategy: 'peak_time', name: '90s' }) });
  try {
    assert.equal(f.get('prep-options-summary').textContent, 'Estrategia: Hora punta · Género: Pop & Dance · Nombre: 90s');
    assert.equal(f.get('prep-name-remembered').hidden, false);
    assert.equal(f.get('prep-name-remembered-text').textContent, 'Nombre de la sesión anterior: 90s');
    f.get('prep-name-clear').dispatchEvent(new Event('click'));
    assert.equal(f.get('prep-name').value, '');
    assert.equal(f.get('prep-name-remembered').hidden, true);
    assert.equal(f.get('prep-options-summary').textContent, 'Estrategia: Hora punta · Género: Pop & Dance');
  } finally { f.restore(); }
});
test('S9: a fresh form without a remembered name shows no reset note', async () => {
  const f = await fixture();
  try { assert.equal(f.get('prep-name-remembered').hidden, true); } finally { f.restore(); }
});
test('S8/S9: the decade buttons and «Borrar» are disabled and inert while a generation runs', async () => {
  let finish; const f = await fixture({ settings: prepSettings({}, { startTrackId: tracks[0].id, name: '90s' }), generatePrep: () => new Promise((resolve) => { finish = resolve; }) });
  try {
    const decade = () => f.button('prep-era-actions', 'Usar 1980–1989');
    assert.equal(decade().disabled, false, 'idle and connected: available');
    assert.equal(f.get('prep-name-clear').disabled, false);
    await f.submit();
    assert.equal(decade().disabled, true);
    assert.equal(f.get('prep-name-clear').disabled, true);
    decade().dispatchEvent(new Event('click'));
    f.get('prep-name-clear').dispatchEvent(new Event('click'));
    assert.equal(f.get('prep-year-min').value, '', 'a busy decade click changes nothing');
    assert.equal(f.get('prep-year-max').value, '');
    assert.equal(f.get('prep-name').value, '90s', 'a busy «Borrar» changes nothing');
    finish(review()); await settle();
    assert.equal(f.get('prep-name-clear').disabled, false, 'available again once idle');
  } finally { f.restore(); }
});
test('S7: choosing another opening track requests its genre catalog without touching the genre field', async () => {
  const requests = [];
  const f = await fixture({ settings: prepSettings({ genreFocus: 'Funk' }, { startTrackId: tracks[0].id }), prepGenres: async (input) => { requests.push(input); return catalog; } });
  try {
    const before = requests.length;
    f.get('prep-start-search').value = 'Other'; f.get('prep-start-search').dispatchEvent(new Event('input'));
    const option = f.get('prep-start-results').children.find((node) => /Other/.test(text(node)));
    assert.ok(option, 'the other track is listed');
    option.dispatchEvent(new Event('click')); await settle();
    assert.equal(f.get('prep-start').value, tracks[2].id);
    assert.ok(requests.slice(before).some((input) => input.startTrackId === tracks[2].id), 'the new opening track catalog is requested');
    assert.equal(f.get('prep-genre-fit').hidden, false, 'the compatibility line is filled for the new track');
  } finally { f.restore(); }
});
test('S10: generating shows a progress line with the engine step, and clears it when done', async () => {
  let finish; const f = await fixture({ generatePrep: () => new Promise((resolve) => { finish = resolve; }) });
  try {
    await f.submit();
    assert.equal(f.get('prep-progress').hidden, false);
    assert.equal(f.get('prep-progress').textContent, 'Generando 3 variantes… · 0 s');
    assert.equal(f.get('generate-prep').disabled, true);
    f.progress({ jobId: 'prep-job', operation: 'prep.generate', phase: 'prep', current: 1, total: 3, stage: 'Preparando alternativa equilibrada' });
    assert.equal(f.get('prep-progress').textContent, 'Generando 3 variantes… · Paso 2 de 3 · Preparando alternativa equilibrada · 0 s');
    finish(review()); await settle();
    assert.equal(f.get('prep-progress').hidden, true);
    assert.equal(f.get('prep-generate-error').hidden, true);
  } finally { f.restore(); }
});
test('S10: a failed generation shows a Spanish error with «Reintentar» and re-enables the button', async () => {
  let calls = 0; const f = await fixture({ generatePrep: async () => { calls++; if (calls === 1) throw Object.assign(new Error('boom'), { code: 'internal_error' }); return review(); } });
  try {
    await f.submit(); await settle();
    assert.equal(f.get('prep-progress').hidden, true);
    assert.equal(f.get('prep-generate-error').hidden, false);
    assert.match(f.get('prep-generate-error-text').textContent, /^No se pudo generar la lista\. /);
    assert.doesNotMatch(f.get('prep-generate-error-text').textContent, /boom/);
    assert.equal(f.get('prep-generate-retry').textContent, 'Reintentar');
    assert.equal(f.get('generate-prep').disabled, false);
    f.get('prep-generate-retry').dispatchEvent(new Event('click')); await settle();
    assert.equal(calls, 2, 'retry generates again with the same form');
    assert.equal(f.get('prep-generate-error').hidden, true);
  } finally { f.restore(); }
});
test('S11: the review explains spectral changes in plain Spanish and keeps the codes under «más detalle»', async () => {
  const raw = 'Cambios espectrales: MIXED→GREEN (1 vez), RED→BLUE (3 veces)';
  const f = await fixture({ generatePrep: async () => review({ warnings: [raw] }) });
  try {
    await f.submit(); await settle();
    const nodes = descendants(f.get('review-alerts'));
    const item = nodes.find((node) => node.tagName === 'li' && /color del sonido/.test(text(node)));
    assert.ok(item, 'the warning is listed');
    assert.equal(item.children[0].textContent, 'El color del sonido cambia 4 veces en la lista: 1 vez de mezclado a verde y 3 veces de rojo a azul (mezclado: sin banda dominante, verde: medios, rojo: graves, azul: agudos).');
    const detail = item.children.find((node) => node.tagName === 'details');
    assert.ok(detail, 'the raw codes sit behind a disclosure');
    assert.equal(detail.children[0].textContent, 'más detalle');
    assert.equal(detail.children[1].textContent, raw);
  } finally { f.restore(); }
});
test('T12: the empty época inputs read as hints, never as years', async () => {
  const { readFileSync } = await import('node:fs');
  const html = readFileSync(new URL('../renderer/index.html', import.meta.url), 'utf8');
  const placeholder = (id) => html.match(new RegExp(`<input id="${id}"[^>]*placeholder="([^"]*)"`))?.[1];
  assert.equal(placeholder('prep-year-min'), 'Año inicial (opcional)');
  assert.equal(placeholder('prep-year-max'), 'Año final (opcional)');
  for (const id of ['prep-year-min', 'prep-year-max']) assert.doesNotMatch(placeholder(id), /\d/, `${id} placeholder must not look like a value`);
});
