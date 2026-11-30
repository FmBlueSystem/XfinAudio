import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import test from 'node:test';
import * as model from '../.out/renderer/model.js';
import { trackChoiceKey, trackChoiceMeta } from '../.out/renderer/track-search.js';
import { profileStageNames, profileStatus, profileSummary } from '../.out/renderer/profiles.js';

const require = createRequire(import.meta.url);
const base = { id: 'a'.repeat(64), title: 'Tema', artist: 'DJ', bpm: 124, key: '8A', energy: 6, duration: 200 };
const agrees = { ...base, keyDoubtful: false, keyEstimate: { edma: '8A', bgate: '9A' } };
const oneOther = { ...base, keyDoubtful: true, keyEstimate: { edma: '9A', bgate: '9A' } };
const twoOthers = { ...base, keyDoubtful: true, keyEstimate: { edma: '9A', bgate: '10B' } };

class Element {
  constructor(tag = 'div') { this.tagName = tag; }
  children = []; attrs = {}; dataset = {}; textContent = ''; className = ''; value = ''; disabled = false; hidden = false;
  setAttribute(key, value) { this.attrs[key] = String(value); }
  removeAttribute(key) { delete this.attrs[key]; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  addEventListener() {}
  focus() {}
}
const all = (root) => [root, ...root.children.flatMap(all)];
const withDocument = async (run) => {
  const before = globalThis.document; globalThis.document = { createElement: (tag) => new Element(tag) };
  try { return await run(); } finally { globalThis.document = before; }
};
const oneSentence = 'Tonalidad dudosa: otro detector dice 9A';
const twoSentence = 'Tonalidad dudosa: otros detectores dicen 9A y 10B';
const assertMarker = (marker, mark, sentence) => {
  assert.ok(marker, 'a doubtful key carries a marker');
  assert.equal(marker.tagName, 'span', 'the marker is one inline element');
  assert.equal(marker.className, 'key-doubt');
  assert.equal(marker.attrs.title, sentence, 'hover shows the full sentence');
  const [visible, spoken] = marker.children;
  assert.equal(visible.textContent, mark);
  assert.equal(visible.attrs['aria-hidden'], 'true', 'screen readers skip the short mark…');
  assert.equal(spoken.className, 'sr-only');
  assert.equal(spoken.textContent, sentence, '…and read the full sentence instead');
};

test('a doubtful key is named in plain Spanish with the other detector', () => {
  assert.equal(model.keyDoubtText(oneOther), oneSentence);
  assert.equal(model.keyDoubtText(twoOthers), twoSentence);
  assert.equal(model.keyDoubtText(agrees), '');
  assert.equal(model.keyDoubtText(base), '', 'unanalysed tracks and older backends show no warning');
});

test('the visible doubt mark is short: one estimate, or both when they differ', () => {
  assert.equal(model.keyDoubtMark(oneOther), '⚠ 9A?');
  assert.equal(model.keyDoubtMark(twoOthers), '⚠ 9A/10B?');
  assert.equal(model.keyDoubtMark(agrees), '');
  assert.equal(model.keyDoubtMark(base), '');
  assert.equal(model.keyText(oneOther), '8A ⚠ 9A?');
  assert.equal(model.keyText(twoOthers), '8A ⚠ 9A/10B?');
  assert.equal(model.keyText(agrees), '8A');
  assert.equal(model.keyText({ ...base, key: null }), '—');
});

test('the marker element shows the short mark and gives the full sentence to hover and screen readers', async () => {
  const { keyDoubtMarker, describeKeyDoubt } = await import('../.out/renderer/key-doubt-view.js');
  await withDocument(() => {
    assertMarker(keyDoubtMarker(oneOther), '⚠ 9A?', oneSentence);
    assertMarker(keyDoubtMarker(twoOthers), '⚠ 9A/10B?', twoSentence);
    assert.equal(keyDoubtMarker(agrees), null, 'tracks without doubt get no marker');
    assert.equal(keyDoubtMarker(base), null);
    const meta = new Element('span'); meta.textContent = 'x';
    describeKeyDoubt(meta, twoOthers);
    assert.equal(meta.attrs.title, twoSentence);
    assert.deepEqual(meta.children.map((node) => [node.className, node.textContent]), [['sr-only', twoSentence]]);
    const plain = new Element('span'); plain.setAttribute('title', 'antiguo');
    describeKeyDoubt(plain, agrees);
    assert.equal(plain.attrs.title, undefined, 'a reused element loses a stale sentence');
    assert.equal(plain.children.length, 0);
  });
});

test('the marker never wraps, so a doubtful row is as tall as any other', async () => {
  const css = await readFile(new URL('../renderer/styles.css', import.meta.url), 'utf8');
  const rule = css.match(/\.key-doubt \{([^}]*)\}/)?.[1] ?? '';
  assert.match(rule, /white-space: nowrap/);
  assert.match(rule, /display: inline/);
  assert.doesNotMatch(rule, /display: block/);
  assert.match(rule, /color: var\(--warning\)/, 'the existing amber warning colour');
  assert.match(css, /--warning: #e7c27a;/, 'the warning token keeps the amber');
});

test('the opening-track picker shows the short mark next to the key', () => {
  assert.equal(trackChoiceKey(oneOther), '8A ⚠ 9A?');
  assert.equal(trackChoiceKey(agrees), '8A');
  assert.equal(trackChoiceMeta(twoOthers), '124 BPM · 8A ⚠ 9A/10B?');
  assert.equal(trackChoiceMeta(agrees), '124 BPM · 8A');
});

test('the playlist editor puts the marker right after the key and leaves other rows unchanged', async () => {
  const { createEditorView } = await import('../.out/renderer/editor-view.js');
  await withDocument(() => {
    const tracks = [{ ...twoOthers, missing: false }, { ...agrees, id: 'b'.repeat(64), missing: false }];
    const editor = { draft: { id: '1', name: 'Prueba', tracks }, dirty: false, canSave: false, error: '', preview: null, improvement: null, improvementBound: false, pendingPlaylistId: null, request: '',
      move() {}, remove() {}, rename() {}, async save() {}, async discard() {}, async requestPreview() {}, applyPreview() {}, applyImprovementPreview() {}, setRequest() {}, async confirmSwitch() {}, cancelSwitch() {} };
    const root = new Element();
    createEditorView(root, editor, { canAct: () => true, play() {}, improvement: () => ({ available: true, hint: '' }), openImprovement() {}, improvementApplied() {} })();
    const rows = all(root).filter((node) => node.dataset.editorIndex !== undefined);
    const doubtful = all(rows[0]).find((node) => node.className === 'key-doubt');
    assertMarker(doubtful, '⚠ 9A/10B?', twoSentence);
    const cell = rows[0].children[2];
    assert.deepEqual(cell.children.map((node) => node.textContent || node.className), ['124 BPM · 8A', 'key-doubt', ' · Energía 6']);
    assert.equal(rows[1].children[2].textContent, '124 BPM · 8A · Energía 6');
    assert.equal(rows[1].children[2].children.length, 0);
  });
});

test('every library-track key view uses the shared warning', async () => {
  const app = await readFile(new URL('../renderer/app.ts', import.meta.url), 'utf8');
  assert.match(app, /keyDoubtMarker\(track\)/, 'the library and review tables must show the marker');
  const editor = await readFile(new URL('../renderer/editor-view.ts', import.meta.url), 'utf8');
  assert.match(editor, /keyText\(track\)/, 'the saved-playlist editor must render the key through keyText');
  assert.match(editor, /keyDoubtMarker\(track\)/, 'the saved-playlist editor must show the marker');
  for (const view of ['track-search-view.ts', 'track-picker-view.ts']) {
    const source = await readFile(new URL(`../renderer/${view}`, import.meta.url), 'utf8');
    assert.match(source, /describeKeyDoubt\(/, `${view} must give the full sentence to hover and screen readers`);
  }
  const profiles = await readFile(new URL('../renderer/profiles.ts', import.meta.url), 'utf8');
  assert.match(profiles, /segundo detector de tonalidad \(essentia\) que solo avisa «Tonalidad dudosa»; la tonalidad de Mixed In Key no cambia/);
});

test('the key stage is a named, counted profile analysis', () => {
  assert.equal(profileStageNames.key, 'tonalidad (segundo detector)');
  const { profileProgress } = require('../.out/main/profiles-host.js');
  const event = { phase: 'profiles', stage: 'key', processedCount: 1, totalCount: 2, readyCount: 1, failedCount: 0, estimatedRemainingSeconds: 1 };
  assert.deepEqual(profileProgress(event), event);
  const status = { state: 'partial', totalTracks: 2, readyCount: 1, spectralReadyCount: 2, danceabilityReadyCount: 2, edgeReadyCount: 2, keyReadyCount: 1, spectralPendingCount: 0, danceabilityPendingCount: 0, edgePendingCount: 0, keyPendingCount: 1, edgeNotApplicableCount: 0, pendingCount: 1, failedCount: 0, estimatedRemainingSeconds: 2 };
  assert.deepEqual(profileStatus(status), status);
  assert.match(profileSummary(status, false, false), /Tonalidad \(segundo detector\): 1 pendientes\./);
  assert.throws(() => profileStatus({ ...status, keyReadyCount: 2 }), 'ready + pending must add up to the library');
  assert.throws(() => profileStatus({ ...status, readyCount: 2, pendingCount: 0 }), 'a track is ready only once its key is analysed');
  const { keyReadyCount, keyPendingCount, ...older } = { ...status, readyCount: 2, pendingCount: 0, state: 'complete', estimatedRemainingSeconds: 0 };
  assert.doesNotMatch(profileSummary(profileStatus(older), false, false), /Tonalidad/, 'older cores have no key stage');
});

test('without essentia the key stage is named unavailable and never blocks «Perfiles completos»', () => {
  const status = { state: 'complete', totalTracks: 2, readyCount: 2, spectralReadyCount: 2, danceabilityReadyCount: 2, edgeReadyCount: 2, keyReadyCount: 0, spectralPendingCount: 0, danceabilityPendingCount: 0, edgePendingCount: 0, keyPendingCount: 2, keyAvailable: false, edgeNotApplicableCount: 0, pendingCount: 0, failedCount: 0, estimatedRemainingSeconds: 0 };
  assert.deepEqual(profileStatus(status), status);
  const summary = profileSummary(profileStatus(status), false, false);
  assert.match(summary, /^Perfiles completos: 2 de 2 pistas completas/);
  assert.match(summary, /Tonalidad \(segundo detector\): no disponible \(falta essentia\); no bloquea los perfiles\./);
  assert.doesNotMatch(summary, /2 pendientes\./);
  assert.throws(() => profileStatus({ ...status, keyAvailable: 'no' }), 'keyAvailable is a boolean');
  const available = { ...status, keyAvailable: true };
  assert.throws(() => profileStatus(available), 'with essentia a track is ready only once its key is analysed');
  const partial = { ...available, state: 'partial', readyCount: 0, pendingCount: 2, estimatedRemainingSeconds: 2 };
  assert.deepEqual(profileStatus(partial), partial);
  assert.match(profileSummary(partial, false, false), /Tonalidad \(segundo detector\): 2 pendientes\./);
});
