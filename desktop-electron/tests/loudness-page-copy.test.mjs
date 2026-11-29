import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';
const read=path=>readFile(new URL(path,import.meta.url),'utf8');
test('T1 S2: the Sonoridad page intro says the comments are not changed',async()=>{
  const html=await read('../renderer/index.html');
  const page=html.match(/<section id="page-loudness"[\s\S]*?<\/section>/);
  assert.ok(page,'Sonoridad page section found');
  assert.doesNotMatch(page[0],/reemplaz/i);
  assert.match(page[0],/su propia etiqueta/);
  assert.match(page[0],/no cambia comentarios ni descripciones/i);
});
test('T1 S2: the Sonoridad view copy never says comments are replaced',async()=>{
  const view=await read('../renderer/loudness-view.ts');
  assert.doesNotMatch(view,/reemplaz[^'\n]*comentario/i);
  assert.doesNotMatch(view,/comentario[^'\n]*reemplaz/i);
  const warning=view.match(/identify\(make\('p', '(Este único ajuste[^']*)'/);
  assert.ok(warning,'settings warning found');
  assert.match(warning[1],/su propia etiqueta/);
  assert.match(warning[1],/No cambia comentarios, descripciones ni las muestras de audio\./);
  const preview=view.match(/make\('p', '(Esta vista previa no escribe archivos\.[^']*)'/);
  assert.ok(preview,'preview notice found');
  assert.match(preview[1],/su propia etiqueta/);
  assert.match(preview[1],/no se cambian comentarios ni descripciones/i);
});
