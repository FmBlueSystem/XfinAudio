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

test('a doubtful key is named in plain Spanish with the other detector', () => {
  assert.equal(model.keyDoubtText(oneOther), 'Tonalidad dudosa: otro detector dice 9A');
  assert.equal(model.keyDoubtText(twoOthers), 'Tonalidad dudosa: otros detectores dicen 9A y 10B');
  assert.equal(model.keyDoubtText(agrees), '');
  assert.equal(model.keyDoubtText(base), '', 'unanalysed tracks and older backends show no warning');
  assert.equal(model.keyText(oneOther), '8A · Tonalidad dudosa: otro detector dice 9A');
  assert.equal(model.keyText(agrees), '8A');
  assert.equal(model.keyText({ ...base, key: null }), '—');
});

test('the opening-track picker shows the warning next to the key', () => {
  assert.equal(trackChoiceKey(oneOther), '8A · Tonalidad dudosa: otro detector dice 9A');
  assert.equal(trackChoiceKey(agrees), '8A');
  assert.equal(trackChoiceMeta(twoOthers), '124 BPM · 8A · Tonalidad dudosa: otros detectores dicen 9A y 10B');
});

test('every library-track key view uses the shared warning', async () => {
  const app = await readFile(new URL('../renderer/app.ts', import.meta.url), 'utf8');
  assert.match(app, /keyDoubtText\(track\)/, 'the library and review tables must show the warning');
  const editor = await readFile(new URL('../renderer/editor-view.ts', import.meta.url), 'utf8');
  assert.match(editor, /keyText\(track\)/, 'the saved-playlist editor must render the key through keyText');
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
