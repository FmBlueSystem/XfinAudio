import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import * as model from '../.out/renderer/model.js';
import { trackChoiceBpm, trackChoiceMeta } from '../.out/renderer/track-search.js';

const fixed = { id: 'a'.repeat(64), title: 'Fija', artist: 'DJ', bpm: 124, key: '8A', energy: 6, duration: 200, bpmVariable: false };
const variable = { ...fixed, id: 'b'.repeat(64), title: 'En vivo', bpm: 118.25, bpmVariable: true };

test('the BPM cell names a variable tempo in plain Spanish', () => {
  assert.equal(model.VARIABLE_BPM_LABEL, 'BPM variable');
  assert.equal(model.bpmText(fixed), '124');
  assert.equal(model.bpmText(variable), '118.25 · BPM variable');
  assert.equal(model.bpmText({ ...fixed, bpm: null }), '—');
  assert.equal(model.bpmText({ ...variable, bpm: null }), '— · BPM variable');
  assert.equal(model.bpmText({ ...fixed, bpmVariable: undefined }), '124', 'older backends send no flag');
});

test('the opening-track picker shows the flag next to the BPM', () => {
  assert.equal(trackChoiceBpm(fixed), '124 BPM');
  assert.equal(trackChoiceBpm(variable), '118 BPM · BPM variable');
  assert.equal(trackChoiceMeta(variable), '118 BPM · BPM variable · 8A');
});

test('every library-track BPM view uses the shared label', async () => {
  for (const file of ['app.ts', 'editor-view.ts']) {
    const source = await readFile(new URL(`../renderer/${file}`, import.meta.url), 'utf8');
    assert.match(source, /bpmText\(track\)/, `${file} must render the BPM through bpmText`);
  }
});
