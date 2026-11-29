import assert from 'node:assert/strict';
import test from 'node:test';
import { GeneratedReviewController } from '../.out/renderer/generated-review.js';
const track = (id) => ({id:id.repeat(64),title:id,artist:'DJ',bpm:120,key:'8A',energy:5,duration:120});
const review = (id='review-1') => ({reviewId:id,tracks:[track('a'),track('b'),track('c')],name:'Set',variant:'balanced',warnings:[],blockers:[],readiness:'ready',qualityScore:.8,transitions:[],readinessChecks:[{label:'Metadata',status:'ready',detail:'Complete'}],readinessSummary:'Ready',engineFacts:'Local engine: 3 tracks',protectedTrackIds:[]});
function fixture(overrides={}) {
 const calls=[];let current=review();let enabled=true;
 const api={reviewDetails:async(i)=>{calls.push(['details',i]);return current;},reviewCompare:async(i)=>{calls.push(['compare',i]);return {reviewId:i.reviewId,available:true,replacement:track('d'),message:'Preview only',original:current,proposed:current};},reviewRemove:async(i)=>{calls.push(['remove',i]);return review('review-2');},reviewReorder:async(i)=>{calls.push(['reorder',i]);return {...review('review-2'),tracks:i.trackIds.map(id=>current.tracks.find(t=>t.id===id))};},reviewReplace:async(i)=>{calls.push(['replace',i]);return review('review-2');},reviewUndo:async(i)=>{calls.push(['undo',i]);return review('review-2');},reviewRedo:async(i)=>{calls.push(['redo',i]);return review('review-2');},...overrides};
 const controller=new GeneratedReviewController(api,{current:()=>current,canAct:()=>enabled,changed:()=>{},applied:v=>{current=v;},perform:async(_label,task,apply,fail)=>{try{apply(await task());}catch(error){fail(error);}}});
 return {controller,calls,get current(){return current;},change:v=>{current=v;},block:()=>{enabled=false;}};
}
test('offline compare is read-only and remove sends exact revision and replaces current review',async()=>{const f=fixture();await f.controller.compare('b'.repeat(64));assert.equal(f.current.reviewId,'review-1');assert.equal(f.controller.comparison.replacement.id,'d'.repeat(64));await f.controller.remove('b'.repeat(64));assert.equal(f.current.reviewId,'review-2');assert.equal(f.controller.comparison,null);assert.deepEqual(f.calls[1],['remove',{reviewId:'review-1',trackId:'b'.repeat(64)}]);});
test('pending requests prevent repeats and late replies cannot replace newer review',async()=>{let finish;const f=fixture({reviewRemove:()=>new Promise(resolve=>{finish=resolve;})});const pending=f.controller.remove('b'.repeat(64));assert.equal(f.controller.pending,true);await f.controller.remove('b'.repeat(64));f.change(review('newer'));finish(review('late'));await pending;assert.equal(f.current.reviewId,'newer');assert.equal(f.controller.pending,false);});
test('moves use exact current permutation and a read-only list or busy host cannot edit',async()=>{const f=fixture();await f.controller.move('b'.repeat(64),-1);assert.deepEqual(f.calls[0][1].trackIds,['b','a','c'].map(x=>x.repeat(64)));f.change({...review(),variant:'saved',reviewId:''});await f.controller.remove('a'.repeat(64));assert.equal(f.calls.length,1);f.change(review());f.block();await f.controller.compare('a'.repeat(64));assert.equal(f.calls.length,1);});
test('undo and redo send the exact current revision and report the applied state',async()=>{const sent=[];const undone={...review('review-3'),canUndo:false,canRedo:true},redone={...review('review-4'),canUndo:true,canRedo:false};const f=fixture({reviewRemove:async()=>({...review('review-2'),canUndo:true,canRedo:false}),reviewUndo:async(i)=>{sent.push(['undo',i]);return undone;},reviewRedo:async(i)=>{sent.push(['redo',i]);return redone;}});await f.controller.remove('b'.repeat(64));assert.equal(f.controller.canUndo,true);assert.equal(f.controller.canRedo,false);await f.controller.undo();assert.deepEqual(sent[0],['undo',{reviewId:'review-2'}]);assert.equal(f.current.reviewId,'review-3');assert.equal(f.controller.status,'Cambio deshecho');assert.equal(f.controller.canUndo,false);assert.equal(f.controller.canRedo,true);await f.controller.redo();assert.deepEqual(sent[1],['redo',{reviewId:'review-3'}]);assert.equal(f.current.reviewId,'review-4');assert.equal(f.controller.status,'Cambio rehecho');});
test('nothing to undo keeps the revision and surfaces the refusal without leaking paths',async()=>{const f=fixture({reviewUndo:async()=>{throw Object.assign(new Error('/private/path'),{code:'nothing_to_undo'});}});f.change({...review('review-1'),canUndo:true});await f.controller.undo();assert.equal(f.current.reviewId,'review-1');assert.equal(f.controller.status,'');assert.ok(f.controller.error);assert.doesNotMatch(f.controller.error,/private/);});
test('the compared replacement is applied for its exact revision, track and offer',async()=>{const f=fixture();assert.equal(f.controller.canReplace,false);await f.controller.compare('b'.repeat(64));assert.equal(f.controller.canReplace,true);await f.controller.replace();assert.deepEqual(f.calls[1],['replace',{reviewId:'review-1',trackId:'b'.repeat(64),replacementId:'d'.repeat(64)}]);assert.equal(f.current.reviewId,'review-2');assert.equal(f.controller.comparison,null);assert.equal(f.controller.canReplace,false);});
test('using a replacement needs an available comparison of the current revision',async()=>{let sent=0;const f=fixture({reviewReplace:async()=>{sent+=1;return review('review-2');}});await f.controller.replace();assert.equal(sent,0);assert.equal(f.calls.length,0);await f.controller.compare('a'.repeat(64));f.change(review('review-9'));await f.controller.replace();assert.equal(sent,0);assert.equal(f.controller.comparison,null);});
test('a track jumps to any typed position in one call and out-of-range input never reaches the core',async()=>{const f=fixture();await f.controller.moveTo('c'.repeat(64),1);assert.deepEqual(f.calls,[['reorder',{reviewId:'review-1',trackIds:['c','a','b'].map(x=>x.repeat(64))}]]);await f.controller.moveTo('b'.repeat(64),1);assert.deepEqual(f.calls[1],['reorder',{reviewId:'review-2',trackIds:['b','c','a'].map(x=>x.repeat(64))}]);
 const sent=f.calls.length;
 for (const position of [0,4,-1,2.5,Number.NaN,undefined,'dos']) await f.controller.moveTo('a'.repeat(64),position);
 await f.controller.moveTo('b'.repeat(64),1);
 assert.equal(f.calls.length,sent);assert.equal(f.current.reviewId,'review-2');assert.deepEqual(f.current.tracks.map(track=>track.id),['b','c','a'].map(x=>x.repeat(64)));
 f.change({...review(),variant:'saved',reviewId:''});await f.controller.moveTo('a'.repeat(64),3);f.change(review());f.block();await f.controller.moveTo('a'.repeat(64),3);assert.equal(f.calls.length,sent);});
test('S6: a saved list with a reviewId edits like a generated one, and one without it never reaches the core',async()=>{const f=fixture();f.change({...review(),variant:'saved'});assert.equal(f.controller.editable,true);await f.controller.remove('b'.repeat(64));assert.deepEqual(f.calls[0],['remove',{reviewId:'review-1',trackId:'b'.repeat(64)}]);assert.equal(f.current.reviewId,'review-2');f.change({...review(),variant:'saved',reviewId:''});assert.equal(f.controller.editable,false);await f.controller.remove('b'.repeat(64));assert.equal(f.calls.length,1);assert.equal(f.current.reviewId,'');});
test('an older bridge without replace asks for an update instead of sending',async()=>{const f=fixture({reviewReplace:undefined});await f.controller.compare('b'.repeat(64));await f.controller.replace();assert.equal(f.calls.some(([kind])=>kind==='replace'),false);assert.match(f.controller.error,/Actualiza la aplicación/);});
test('small fixes S1: a repeated track moves from the row the user chose, not from its first copy',async()=>{const f=fixture();const a=track('a'),b=track('b'),c=track('c');f.change({...review(),tracks:[a,b,a,c]});await f.controller.move(a.id,1,2);assert.deepEqual(f.calls[0],['reorder',{reviewId:'review-1',trackIds:[a.id,b.id,c.id,a.id]}]);f.change({...review(),tracks:[a,b,a,c]});await f.controller.moveTo(a.id,4,2);assert.deepEqual(f.calls[1],['reorder',{reviewId:'review-1',trackIds:[a.id,b.id,c.id,a.id]}]);f.change({...review(),tracks:[a,b,a,c]});await f.controller.move(a.id,1,1);assert.deepEqual(f.calls[2],['reorder',{reviewId:'review-1',trackIds:[b.id,a.id,a.id,c.id]}]);});
// T5 (S3): ranked candidates for one row, «Usar» through review.swap, and «Resolver repetidos».
const candidateList=(reviewId)=>({reviewId,trackId:'b'.repeat(64),position:2,message:'Solo es una vista previa; todavía no se ha aplicado nada.',candidates:['d','e','f'].map(id=>({track:track(id),transitions:[{from:1,to:2,before:.95,after:.9},{from:2,to:3,before:.93,after:.91}],removesDuplicate:true,duplicatesRemoved:1}))});
test('candidates load for the exact revision behind a loading state and «Usar» swaps the chosen one',async()=>{
 const sent=[];let finish;
 const f=fixture({reviewCandidates:(i)=>{sent.push(['candidates',i]);return new Promise(resolve=>{finish=resolve;});},reviewSwap:async(i)=>{sent.push(['swap',i]);return review('review-2');}});
 assert.equal(f.controller.canListCandidates,true);
 const pending=f.controller.candidates('b'.repeat(64));
 assert.equal(f.controller.pending,true);assert.equal(f.controller.loading,'Buscando reemplazos…');assert.equal(f.controller.candidateList,null);
 finish(candidateList('review-1'));await pending;
 assert.equal(f.controller.loading,'');assert.deepEqual(sent[0],['candidates',{reviewId:'review-1',trackId:'b'.repeat(64)}]);
 assert.equal(f.controller.candidateList.candidates.length,3);assert.equal(f.current.reviewId,'review-1');
 await f.controller.useCandidate(f.controller.candidateList.candidates[1]);
 assert.deepEqual(sent[1],['swap',{reviewId:'review-1',trackId:'b'.repeat(64),replacementTrackId:'e'.repeat(64)}]);
 assert.equal(f.current.reviewId,'review-2');assert.equal(f.controller.candidateList,null);
});
test('candidates of an older revision are never offered or used',async()=>{
 const sent=[];const f=fixture({reviewCandidates:async(i)=>candidateList(i.reviewId),reviewSwap:async(i)=>{sent.push(i);return review('review-2');}});
 await f.controller.candidates('b'.repeat(64));const offered=f.controller.candidateList.candidates[0];
 f.change(review('review-9'));assert.equal(f.controller.candidateList,null);
 await f.controller.useCandidate(offered);assert.deepEqual(sent,[]);
});
test('comparing shows its own loading label while it runs',async()=>{
 let finish;const f=fixture({reviewCompare:(i)=>new Promise(resolve=>{finish=()=>resolve({reviewId:i.reviewId,available:false,replacement:null,message:'x',original:review(),proposed:review()});})});
 const pending=f.controller.compare('b'.repeat(64));assert.match(f.controller.loading,/Comparando reemplazo/);finish();await pending;assert.equal(f.controller.loading,'');
});
test('«Resolver repetidos» is one edit and undo restores the previous list',async()=>{
 const sent=[];const before=review('review-1');
 const resolved={...review('review-2'),tracks:[track('a'),track('d'),track('c')],canUndo:true,duplicates:{replaced:1,kept:[]}};
 const f=fixture({reviewResolveDuplicates:async(i)=>{sent.push(['resolve',i]);return resolved;},reviewUndo:async(i)=>{sent.push(['undo',i]);return {...review('review-3'),canRedo:true};}});
 assert.equal(f.controller.canResolveDuplicates,true);
 await f.controller.resolveDuplicates();
 assert.deepEqual(sent[0],['resolve',{reviewId:'review-1'}]);assert.equal(f.current.reviewId,'review-2');
 assert.equal(f.controller.status,'1 pista repetida reemplazada. Deshacer restaura la lista anterior.');
 await f.controller.undo();
 assert.deepEqual(sent[1],['undo',{reviewId:'review-2'}]);assert.deepEqual(f.current.tracks,before.tracks);
});
test('a host without the new commands keeps the old single comparison',async()=>{
 const f=fixture();assert.equal(f.controller.canListCandidates,false);assert.equal(f.controller.canResolveDuplicates,false);
 await f.controller.candidates('b'.repeat(64));await f.controller.resolveDuplicates();assert.deepEqual(f.calls,[]);
});
