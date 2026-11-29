import assert from 'node:assert/strict';
import test from 'node:test';
import { createGeneratedReviewView } from '../.out/renderer/generated-review-view.js';

class Element extends EventTarget {
  constructor(tag = 'div') { super(); this.tagName = tag; }
  children = []; attrs = {}; dataset = {}; textContent = ''; value = ''; disabled = false; hidden = false; open = false;
  setAttribute(key, value) { this.attrs[key] = String(value); }
  append(...children) { for (const child of children) { child.parentElement = this; this.children.push(child); } }
  replaceChildren(...children) {
    if (this.children.some(child => all(child).includes(document.activeElement))) document.activeElement = null;
    for (const child of this.children) child.parentElement = null;
    this.children = []; this.append(...children);
  }
  focus() { document.activeElement = this; }
  set innerHTML(_) { throw new Error('Unsafe HTML'); }
}
const all = node => [node, ...node.children.flatMap(all)];
const text = node => [node.textContent, ...node.children.map(text)].join(' ');
const visible = node => !node.hidden && (!node.parentElement || (node.parentElement.tagName !== 'details' || node.parentElement.open || node.tagName === 'summary') && visible(node.parentElement));
const tracks = ['a', 'b', 'c'].map(id => ({ id, title: `Track ${id}`, artist: 'DJ' }));
function fixture() {
  const previous = globalThis.document;
  globalThis.document = { createElement: tag => new Element(tag), activeElement: null };
  const calls = []; const root = new Element(); let available = true;
  const controller = {
    editable: true, pending: false, error: '', comparison: null,
    snapshot: { reviewId: 'one', tracks, readiness: 'needs_review', warnings: ['Salto'], blockers: [] },
    details: { engineFacts: '<script>Local evidence</script>', readinessSummary: 'Revisión recomendada', protectedTrackIds: [], transitions: [], readinessChecks: [{ label: 'BPM', status: 'needs_review', detail: 'Revisa este salto' }] },
    load: () => calls.push(['load']), compare: id => calls.push(['compare', id]), remove: id => calls.push(['remove', id]), move: (id, direction) => calls.push(['move', id, direction]), moveTo: (id, position) => calls.push(['moveTo', id, position]), replace: () => calls.push(['replace']), undo: () => calls.push(['undo']), redo: () => calls.push(['redo']), canUndo: false, canRedo: false, status: '',
  };
  const render = createGeneratedReviewView(root, controller, { canAct: () => available }); render();
  const get = id => { const node = all(root).find(item => item.id === id); assert.ok(node, `Missing ${id}`); return node; };
  return { root, controller, calls, render, get, select: id => { get('review-selected-track').value = id; get('review-selected-track').dispatchEvent(new Event('change')); }, block: () => { available = false; render(); }, restore: () => { globalThis.document = previous; } };
}

test('one labeled track selector dispatches only explicit actions for the selected track', () => {
  const f = fixture(); try {
    const select = f.get('review-selected-track');
    assert.equal(all(f.root).filter(node => node.tagName === 'select').length, 1);
    assert.ok(all(f.root).some(node => node.tagName === 'label' && node.attrs.for === select.id && /Ajustar una pista/.test(node.textContent)));
    assert.equal(select.children.length, 3);
    assert.equal(all(f.root).filter(node => node.tagName === 'button' && /^review-(compare|remove|move)-/.test(node.id)).length, 4);
    select.focus(); f.select('b'); assert.equal(document.activeElement, select); assert.deepEqual(f.calls, []);
    for (const id of ['review-compare-1', 'review-remove-1', 'review-move-1--1', 'review-move-1-1']) f.get(id).dispatchEvent(new Event('click'));
    assert.deepEqual(f.calls, [['compare', 'b'], ['remove', 'b'], ['move', 'b', -1], ['move', 'b', 1]]);
  } finally { f.restore(); }
});
test('evidence is disclosed on demand while readiness and errors remain visible', () => {
  const f = fixture(); try {
    const evidence = f.get('review-evidence'); assert.equal(evidence.tagName, 'details'); assert.equal(evidence.open, false);
    assert.match(text(evidence.children[0]), /Por qué esta selección/); assert.equal(visible(f.get('review-engine-facts')), false);
    assert.equal(visible(f.get('review-readiness-summary')), true); assert.match(text(f.get('review-readiness-summary')), /Revisión recomendada/);
    assert.match(text(f.get('review-readiness-notices')), /Revisa este salto/); assert.equal(visible(f.get('review-readiness-notices')), true);
    evidence.open = true; f.controller.error = 'Esta pista está protegida'; f.render();
    assert.equal(f.get('review-evidence'), evidence); assert.equal(evidence.open, true); assert.equal(visible(f.get('review-error')), true);
    assert.match(text(f.get('review-engine-facts')), /<script>/); assert.ok(!all(f.root).some(node => node.tagName === 'script'));
    evidence.open = false; f.render(); assert.equal(evidence.open, false); assert.equal(visible(f.get('review-error')), true);
  } finally { f.restore(); }
});
test('selection and mounted controls survive reorder, pending updates and late completion without taking focus', () => {
  const f = fixture(); try {
    f.select('b'); const select = f.get('review-selected-track'); const compare = f.get('review-compare-1'); compare.focus();
    f.controller.pending = true; f.render(); assert.equal(f.get('review-compare-1'), compare);
    const outside = new Element('button'); outside.focus();
    f.controller.pending = false; f.controller.snapshot = { ...f.controller.snapshot, reviewId: 'two', tracks: [tracks[1], tracks[0], tracks[2]] }; f.render();
    assert.equal(f.get('review-selected-track'), select); assert.equal(select.value, 'b'); assert.equal(f.get('review-compare-0'), compare); assert.equal(document.activeElement, outside);
    f.controller.snapshot = { ...f.controller.snapshot, reviewId: 'three', tracks: [tracks[0], tracks[2]] }; f.render();
    assert.equal(select.value, 'a'); assert.equal(document.activeElement, outside); assert.deepEqual(f.calls, []);
  } finally { f.restore(); }
});
test('protected tracks and protected neighbors retain all action and boundary guards', () => {
  const f = fixture(); try {
    f.controller.details.protectedTrackIds = ['a']; f.render();
    for (const id of ['review-compare-0', 'review-remove-0', 'review-move-0--1', 'review-move-0-1']) { assert.equal(f.get(id).disabled, true); f.get(id).dispatchEvent(new Event('click')); }
    assert.deepEqual(f.calls, []); f.select('b'); assert.equal(f.get('review-move-1--1').disabled, true); assert.equal(f.get('review-move-1-1').disabled, false);
    f.select('c'); assert.equal(f.get('review-move-2-1').disabled, true);
    f.block(); assert.equal(f.get('review-selected-track').disabled, true); f.get('review-remove-2').dispatchEvent(new Event('click')); assert.deepEqual(f.calls, []);
  } finally { f.restore(); }
});
test('a comparison stays associated with its selected track, including a failed later request', () => {
  const f = fixture(); try {
    f.select('b'); f.get('review-compare-1').dispatchEvent(new Event('click'));
    const value = { ...f.controller.details, qualityScore: .8 };
    f.controller.comparison = { replacement: tracks[2], message: 'Solo comparación', original: value, proposed: value };
    f.render(); assert.equal(f.get('review-replacement-comparison').hidden, false);
    f.select('a'); assert.equal(f.get('review-replacement-comparison').hidden, true);
    f.get('review-compare-0').dispatchEvent(new Event('click')); f.controller.error = 'No se pudo comparar'; f.render();
    assert.equal(f.get('review-replacement-comparison').hidden, true);
    f.select('b'); assert.equal(f.get('review-replacement-comparison').hidden, false);
    assert.deepEqual(f.calls, [['compare', 'b'], ['compare', 'a']]);
  } finally { f.restore(); }
});
test('undo and redo are offered only when possible and report the applied change', () => {
  const f = fixture(); try {
    f.controller.canUndo = false; f.controller.canRedo = false; f.controller.status = ''; f.render();
    assert.equal(f.get('review-undo').disabled, true); assert.equal(f.get('review-redo').disabled, true);
    f.get('review-undo').dispatchEvent(new Event('click')); f.get('review-redo').dispatchEvent(new Event('click'));
    assert.deepEqual(f.calls, []);
    f.controller.canUndo = true; f.controller.status = 'Cambio deshecho'; f.render();
    assert.equal(f.get('review-undo').disabled, false); assert.equal(f.get('review-redo').disabled, true);
    assert.match(text(f.get('review-history-status')), /Cambio deshecho/);
    f.get('review-undo').dispatchEvent(new Event('click'));
    assert.deepEqual(f.calls, [['undo']]);
    f.controller.canRedo = true; f.controller.status = 'Cambio rehecho'; f.render();
    f.get('review-redo').dispatchEvent(new Event('click'));
    assert.deepEqual(f.calls, [['undo'], ['redo']]);
    f.block(); f.get('review-undo').dispatchEvent(new Event('click')); assert.deepEqual(f.calls, [['undo'], ['redo']]);
  } finally { f.restore(); }
});
test('the compared replacement is applied only from its visible preview', () => {
  const f = fixture(); try {
    assert.equal(f.get('review-use-replacement').hidden, true);
    f.get('review-use-replacement').dispatchEvent(new Event('click'));
    assert.deepEqual(f.calls, []);
    f.select('b'); f.get('review-compare-1').dispatchEvent(new Event('click'));
    const value = { ...f.controller.details, qualityScore: .8 };
    f.controller.comparison = { replacement: tracks[2], message: 'Preview only', original: value, proposed: value };
    f.render();
    const use = f.get('review-use-replacement');
    assert.equal(use.hidden, false); assert.equal(use.disabled, false);
    assert.match(text(use), /Usar este reemplazo/); assert.match(text(f.get('review-replacement-comparison')), /Preview only/);
    use.dispatchEvent(new Event('click')); assert.deepEqual(f.calls, [['compare', 'b'], ['replace']]);
    f.select('a'); assert.equal(f.get('review-use-replacement').hidden, true);
    f.select('b'); assert.equal(f.get('review-use-replacement').hidden, false);
    f.controller.comparison = { replacement: null, message: 'Sin reemplazo elegible', original: value, proposed: value }; f.render();
    assert.equal(f.get('review-use-replacement').hidden, true);
    f.controller.comparison = { replacement: tracks[2], message: 'Preview only', original: value, proposed: value }; f.block();
    assert.equal(f.get('review-use-replacement').disabled, true);
  } finally { f.restore(); }
});
test('a track moves to a typed position with one guarded control', () => {
  const f = fixture(); try {
    const position = f.get('review-position');
    assert.equal(position.tagName, 'input'); assert.equal(position.type, 'number'); assert.equal(position.min, '1'); assert.equal(position.max, '3');
    assert.equal(all(f.root).filter(node => node.tagName === 'input' && node.type === 'number').length, 1);
    assert.ok(all(f.root).some(node => node.tagName === 'label' && node.attrs.for === 'review-position' && /Posición/.test(node.textContent)));
    assert.match(text(f.get('review-position-move-0')), /Mover/);
    assert.equal(position.value, '1');
    f.select('c'); assert.equal(position.value, '3');
    position.value = '1'; f.get('review-position-move-2').dispatchEvent(new Event('click'));
    assert.deepEqual(f.calls, [['moveTo', 'c', 1]]);
    position.value = '2'; f.controller.pending = true; f.render();
    assert.equal(position.value, '2'); assert.equal(f.get('review-position-move-2').disabled, true);
    f.controller.pending = false; f.render(); assert.equal(f.get('review-position-move-2').disabled, false);
    f.controller.details.protectedTrackIds = ['c']; f.render(); assert.equal(f.get('review-position-move-2').disabled, true);
    f.get('review-position-move-2').dispatchEvent(new Event('click')); assert.deepEqual(f.calls, [['moveTo', 'c', 1]]);
    f.controller.details.protectedTrackIds = []; f.block();
    assert.equal(f.get('review-position-move-2').disabled, true); assert.equal(f.get('review-position').disabled, true);
    f.get('review-position-move-2').dispatchEvent(new Event('click')); assert.deepEqual(f.calls, [['moveTo', 'c', 1]]);
  } finally { f.restore(); }
});
test('transition evidence and readiness text of the review pass through the review-notice localization', () => {
  const f = fixture(); try {
    f.controller.details = { ...f.controller.details, readinessSummary: 'Blocked — 2 blocker(s), 1 review item(s); required tracks missing',
      readinessChecks: [{ label: 'Pistas obligatorias', status: 'blocked', detail: '3 required track(s) could not pass playlist gates' }],
      transitions: [{ index: '1→2', totalScore: .5, compatibilityScore: .5, mixabilityScore: .5, components: { harmonic: .9 }, explanations: ['Harmonic compatibility score is 0.87', 'BPM difference is 1.25%', 'Energy level difference is -1'], warnings: ['invalid Camelot key', 'Edge spectral similarity (out→in) is 0.62'] }] };
    f.render();
    const evidence = text(f.get('review-evidence'));
    assert.match(evidence, /Bloqueada — 2 bloqueo\(s\), 1 aviso\(s\); faltan pistas obligatorias/);
    assert.match(evidence, /3 pista\(s\) obligatoria\(s\) no pudieron pasar los filtros de la lista/);
    assert.match(evidence, /Compatibilidad armónica: 0.87; Diferencia de BPM: 1.25%; Diferencia de nivel de energía: -1; Tonalidad Camelot inválida; Similitud espectral de los extremos \(salida→entrada\): 0.62/);
    assert.doesNotMatch(evidence, /Harmonic compatibility|BPM difference|Camelot key|blocker\(s\)|readinessChecks/);
  } finally { f.restore(); }
});
test('known readiness states use Spanish and raw engine summary stays inside evidence', () => {
  const f = fixture(); try {
    f.controller.details = { ...f.controller.details, readinessSummary: 'Raw engine summary', readinessChecks: [
      { label: 'Metadata', status: 'ready', detail: 'Complete' }, { label: 'BPM', status: 'needs_review', detail: 'Review jump' }, { label: 'Missing', status: 'blocked', detail: 'Unavailable' },
    ] }; f.render();
    assert.match(text(f.get('review-readiness-summary')), /Revisión recomendada.*2 avisos.*0 bloqueos/);
    assert.doesNotMatch(text(f.get('review-readiness-summary')), /Raw engine/);
    assert.match(text(f.get('review-evidence')), /Raw engine summary/);
    for (const label of ['Lista para revisar', 'Revisión recomendada', 'Necesita atención']) assert.ok(text(f.get('review-evidence')).includes(label), label);
    assert.doesNotMatch(text(f.get('review-evidence')), /· (ready|needs_review|blocked):/);
    f.controller.details = null; f.render(); assert.equal(f.get('review-readiness-summary').hidden, false);
  } finally { f.restore(); }
});

test('small fixes S1: the second copy of a repeated track stays selected and is the one moved', () => {
  const f = fixture(); try {
    const sent = []; f.controller.move = (...args) => sent.push(['move', ...args]); f.controller.moveTo = (...args) => sent.push(['moveTo', ...args]);
    const repeated = [tracks[0], tracks[1], tracks[0], tracks[2]];
    f.controller.snapshot = { ...f.controller.snapshot, tracks: repeated }; f.render();
    const selector = f.get('review-selected-track');
    selector.value = 'a'; selector.selectedIndex = 2; selector.dispatchEvent(new Event('change'));
    assert.equal(f.get('review-position').value, '3');
    f.get('review-move-2-1').dispatchEvent(new Event('click'));
    f.controller.snapshot = { ...f.controller.snapshot, tracks: [tracks[0], tracks[1], tracks[2], tracks[0]] }; f.render();
    assert.equal(f.get('review-position').value, '4');
    f.get('review-position').value = '1'; f.get('review-position-move-3').dispatchEvent(new Event('click'));
    assert.deepEqual(sent, [['move', 'a', 1, 2], ['moveTo', 'a', 1, 3]]);
  } finally { f.restore(); }
});
// T5 (S3): the compact replacement panel, its loading state and its Spanish copy.
function candidateFixture(patch = {}, playing = new Set()) {
  const previous = globalThis.document;
  globalThis.document = { createElement: tag => new Element(tag), activeElement: null };
  const calls = []; const root = new Element(); const played = [];
  const listed = [{ id: 'a', title: 'Track a', artist: 'DJ' }, { id: 'b', title: 'Ghostbusters', artist: 'Ray Parker Jr.' }, { id: 'c', title: 'Track c', artist: 'DJ' }];
  const candidate = (id, bpm) => ({ track: { id, title: `Spare ${id}`, artist: 'Other', bpm, key: '8A', energy: 5, duration: 200 }, transitions: [{ from: 1, to: 2, before: 0.95, after: 0.9 }, { from: 2, to: 3, before: 0.93, after: 0.91 }], removesDuplicate: true, duplicatesRemoved: 1 });
  const controller = {
    editable: true, pending: false, error: '', comparison: null, status: '', canUndo: false, canRedo: false, loading: '',
    canListCandidates: true,
    candidateList: { reviewId: 'one', trackId: 'b', position: 2, message: 'Solo es una vista previa; todavía no se ha aplicado nada.', candidates: [candidate('d', 121), candidate('e', 122), candidate('f', 123.5)] },
    snapshot: { reviewId: 'one', tracks: listed, readiness: 'needs_review', warnings: [], blockers: [] },
    details: { engineFacts: '', readinessSummary: '', protectedTrackIds: [], transitions: [], readinessChecks: [] },
    load() {}, compare: id => calls.push(['compare', id]), candidates: id => calls.push(['candidates', id]), useCandidate: value => calls.push(['use', value.track.id]), closeCandidates: () => calls.push(['close']),
    remove() {}, move() {}, moveTo() {}, replace() {}, undo() {}, redo() {}, ...patch,
  };
  const render = createGeneratedReviewView(root, controller, { canAct: () => true, play: track => played.push(track.id), isPlaying: id => playing.has(id) }); render();
  const get = id => { const node = all(root).find(item => item.id === id); assert.ok(node, `Missing ${id}`); return node; };
  return { root, controller, calls, played, render, get, restore: () => { globalThis.document = previous; } };
}
test('the replacement panel lists three candidates as a change with metadata, listen and «Usar»', () => {
  const f = candidateFixture(); try {
    const panel = f.get('review-candidates'); assert.equal(visible(panel), true);
    assert.match(text(panel), /Reemplazar 02 · Ghostbusters/);
    const items = all(panel).filter(node => node.tagName === 'li'); assert.equal(items.length, 3);
    assert.match(text(items[0]), /121 BPM · 8A · E5 · 3:20/);
    assert.match(text(items[2]), /123,5 BPM/);
    assert.match(text(items[0]), /Sale Ghostbusters → Entra Spare d · Transiciones 1→2: 0,95 → 0,90 · 2→3: 0,93 → 0,91 · se quita 1 repetido/);
    assert.match(text(f.get('review-candidate-use-1')), /^Usar/);
    f.get('review-candidate-use-1').dispatchEvent(new Event('click'));
    f.get('review-candidate-play-2').dispatchEvent(new Event('click'));
    assert.match(f.get('review-candidate-play-2').attrs['aria-label'], /Escuchar Spare f/);
    f.get('review-candidates-close').dispatchEvent(new Event('click'));
    assert.deepEqual(f.calls, [['use', 'e'], ['close']]); assert.deepEqual(f.played, ['f']);
  } finally { f.restore(); }
});
test('the selector offers «Reemplazar» for the chosen row once candidates are available', () => {
  const f = candidateFixture({ candidateList: null }); try {
    assert.equal(visible(f.get('review-candidates')), false);
    const action = f.get('review-compare-0'); assert.equal(action.textContent, 'Reemplazar');
    action.dispatchEvent(new Event('click')); assert.deepEqual(f.calls, [['candidates', 'a']]);
  } finally { f.restore(); }
});
test('a loading line is shown while candidates or a comparison load', () => {
  const f = candidateFixture({ candidateList: null, pending: true, loading: 'Buscando reemplazos…' }); try {
    const loading = f.get('review-loading'); assert.equal(visible(loading), true);
    assert.match(text(loading), /Buscando reemplazos…/); assert.equal(loading.attrs.role, 'status');
    assert.equal(f.get('generated-review-controls').attrs['aria-busy'], 'true');
    f.controller.pending = false; f.controller.loading = ''; f.render();
    assert.equal(visible(loading), false); assert.equal(f.get('generated-review-controls').attrs['aria-busy'], 'false');
  } finally { f.restore(); }
});
test('the replacement copy is Spanish and the English preview line is gone', () => {
  const f = candidateFixture(); try {
    const copy = text(f.root);
    assert.doesNotMatch(copy, /Preview only|nothing has been applied|No eligible replacement/);
    assert.match(copy, /Solo es una vista previa; todavía no se ha aplicado nada\./);
    f.controller.candidateList = { ...f.controller.candidateList, candidates: [], message: 'Ninguna pista cumple las condiciones actuales. Retirarla acortará la lista.' }; f.render();
    assert.match(text(f.get('review-candidates')), /Ninguna pista cumple las condiciones actuales/);
  } finally { f.restore(); }
});
// PR #411 review: a doubtful candidate key carries the same compact marker as the table.
test('a candidate with a doubtful key shows the compact marker with its tooltip and spoken sentence', () => {
  const f = candidateFixture(); try {
    const doubtful = { ...f.controller.candidateList.candidates[0], track: { ...f.controller.candidateList.candidates[0].track, keyDoubtful: true, keyEstimate: { edma: '9A', bgate: '9A' } } };
    f.controller.candidateList = { ...f.controller.candidateList, candidates: [doubtful, ...f.controller.candidateList.candidates.slice(1)] }; f.render();
    const items = all(f.get('review-candidates')).filter(node => node.tagName === 'li');
    const markers = all(items[0]).filter(node => node.className === 'key-doubt'); assert.equal(markers.length, 1);
    assert.equal(markers[0].attrs.title, 'Tonalidad dudosa: otro detector dice 9A');
    assert.equal(markers[0].children[0].textContent, '⚠ 9A?'); assert.equal(markers[0].children[0].attrs['aria-hidden'], 'true');
    assert.equal(markers[0].children[1].className, 'sr-only'); assert.equal(markers[0].children[1].textContent, 'Tonalidad dudosa: otro detector dice 9A');
    const line = markers[0].parentElement; assert.equal(line.tagName, 'p');
    assert.deepEqual(line.children.map(node => node.className === 'key-doubt' ? 'marker' : node.textContent), ['121 BPM · 8A', 'marker', ' · E5 · 3:20']);
    assert.equal(all(items[1]).filter(node => node.className === 'key-doubt').length, 0);
  } finally { f.restore(); }
});
// PR #411 review: the player observer in app.ts only refreshes buttons that carry data-track-id.
test('candidate listen buttons carry the track id and title and start from the player state', () => {
  const f = candidateFixture({}, new Set(['e'])); try {
    const idle = f.get('review-candidate-play-0'); const playing = f.get('review-candidate-play-1');
    assert.equal(idle.dataset.trackId, 'd'); assert.equal(idle.dataset.trackTitle, 'Spare d');
    assert.equal(playing.dataset.trackId, 'e'); assert.equal(playing.dataset.trackTitle, 'Spare e');
    assert.equal(idle.textContent, '▶'); assert.equal(idle.attrs['aria-label'], 'Escuchar Spare d');
    assert.equal(playing.textContent, 'Ⅱ'); assert.equal(playing.attrs['aria-label'], 'Pausar Spare e');
  } finally { f.restore(); }
});

test('T10: the review headline counts the readiness checks that need review together with the warnings', () => {
  const f = fixture(); try {
    f.controller.details = { ...f.controller.details, readinessChecks: [
      { label: 'Continuidad de BPM', status: 'needs_review', detail: 'Salto 4.82%' },
      { label: 'Continuidad de energía', status: 'needs_review', detail: '2 niveles' },
      { label: 'Duración de las pistas', status: 'needs_review', detail: 'Edit 2:40' },
      { label: 'Avisos de transición', status: 'needs_review', detail: '9 aviso(s)' },
      { label: 'Metadatos requeridos', status: 'ready', detail: 'Completos' },
    ] }; f.render();
    assert.equal(text(f.get('review-readiness-summary')).trim(), 'Revisión recomendada · 5 avisos · 0 bloqueos');
    f.controller.details = null; f.render();
    assert.equal(text(f.get('review-readiness-summary')).trim(), 'Revisión recomendada · 1 avisos · 0 bloqueos', 'without readiness checks only the warnings count, as before');
  } finally { f.restore(); }
});

test('T10: the review headline counts a list warning once when no transition carries a warning', () => {
  const f = fixture(); try {
    const checks = [{ label: 'Avisos de transición', status: 'needs_review', detail: '1 aviso(s)' }, { label: 'Rango de BPM', status: 'needs_review', detail: '29 %' }];
    f.controller.details = { ...f.controller.details, readinessChecks: checks, transitions: [{ index: 1, leftTrackId: 'a', rightTrackId: 'b', totalScore: .9, compatibilityScore: .9, mixabilityScore: .9, components: {}, explanations: [], warnings: [] }] }; f.render();
    assert.equal(text(f.get('review-readiness-summary')).trim(), 'Revisión recomendada · 2 avisos · 0 bloqueos');
  } finally { f.restore(); }
});
