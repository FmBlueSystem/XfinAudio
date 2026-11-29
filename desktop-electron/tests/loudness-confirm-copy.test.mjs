import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';
test('T1 S2: the loudness confirmation says comments are never changed',async()=>{
  const main=await readFile(new URL('../src/main.ts',import.meta.url),'utf8');
  const confirm=main.match(/const loudness=new LoudnessHost\(\{[\s\S]*?confirm:async summary=>\{([\s\S]*?)\n  \},/);
  assert.ok(confirm,'loudness confirm handler found');
  const body=confirm[1];
  assert.doesNotMatch(body,/reemplazar[áa] los comentarios/);
  assert.doesNotMatch(body,/reemplaza/);
  assert.match(body,/su propia etiqueta/);
  assert.match(body,/No cambia comentarios, descripciones ni las muestras de audio\./);
});
