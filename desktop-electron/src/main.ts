import {app,BrowserWindow,dialog,ipcMain,protocol,session,shell} from './electron-shim';
import {nativeImage} from 'electron';
import type {BrowserWindow as BrowserWindowType,NativeImage} from 'electron';
import path from 'node:path';
import {readFile,rename,stat,unlink,writeFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PythonBridge} from './bridge';
import {CoreSupervisor} from './core-supervisor';
import {RotatingLog,revealLogFolder} from './log-file';
import {coreEnvironment} from './core-environment';
import {APP_ORIGIN,APP_URL,CSP,assetPath,isTrustedSender,permissionCheckAllowed,validateRequest} from './security';
import {savedPlaylistReview} from './review-security';
import {audioResponse} from './audio';
import {configureStorage} from './storage';
import {CloseFlow} from './close-flow';
import {SeratoHost,confirmationDetail} from './serato-host';
import {revealLoudnessBackups} from './loudness-backups';
import {OptionalAiHost} from './optional-ai-host';
import {assertDispatchable,INLINE_CORE_METHODS} from './ipc-reads';
import {LoudnessHost} from './loudness-host';
import {LegacyImportHost} from './legacy-import-host';
import {OfflineHost} from './offline-host';
import {ProfilesHost,profileProgress} from './profiles-host';
import {LibraryHost} from './library-host';
import {LibraryWatch} from './library-watch';
import {createNativeWatchFactory} from './native-watch';
import {createDragTracks} from './drag-track';
import {createPreviewSetupStore} from './preview-setup';
import type {DragTracks} from './drag-track';
app.setName('XfinAudio Next');
const dataDir=configureStorage(app,process.env.XFIN_DATA_DIR);
const log=new RotatingLog(path.join(dataDir,'logs'));
/**
 * S14a: the preview setup of S11-S13 survives a restart in the app's data folder, because the
 * window's session is in memory. It is host-local: no core job is involved, so it also answers
 * while one runs.
 */
const previewSetup=createPreviewSetupStore({directory:app.getPath('userData'),fs:{readFile,stat,writeFile,rename,unlink}});
/** The two actions the busy boundary below never refuses: they never reach the core. */
const PREVIEW_SETUP_ACTIONS:ReadonlySet<string>=new Set(['getPreviewSetup','savePreviewSetup']);
/** Only an error name and message reach the log; a rejection value is never serialized. */
const describeFailure=(value:unknown):string=>value instanceof Error?`${value.name}: ${value.message}`.slice(0,500):`non-error failure (${typeof value})`;
const ownsInstance=app.requestSingleInstanceLock();
if(!ownsInstance)app.quit();
protocol.registerSchemesAsPrivileged([
  {scheme:'xfin-app',privileges:{standard:true,secure:true,supportFetchAPI:true}},
  // corsEnabled: the app page reads the audio into Web Audio to route it to a channel pair (S11);
  // audio.ts answers with Access-Control-Allow-Origin for the app origin only.
  {scheme:'xfin-audio',privileges:{standard:true,secure:true,stream:true,supportFetchAPI:true,corsEnabled:true}},
]);
let window:BrowserWindowType|null=null;
let dragTrack:DragTracks|null=null;
let core:PythonBridge;
let supervisor:CoreSupervisor<PythonBridge>|null=null;
let current:{id:string;method:string}|null=null;
let draftDirty=false;
let dialogOpen=false;
/**
 * S9's drag image: a small accent disc, built here instead of shipping an image file.
 * Serato only needs something under the cursor, so it is 16×16 and never album art.
 */
const dragIcon=():NativeImage=>{
  const size=16,bitmap=Buffer.alloc(size*size*4);
  for(let y=0;y<size;y++)for(let x=0;x<size;x++){
    const offset=(y*size+x)*4;
    bitmap[offset]=230;bitmap[offset+1]=180;bitmap[offset+2]=40;bitmap[offset+3]=Math.hypot(x-7.5,y-7.5)<=7.5?255:0;
  }
  return nativeImage.createFromBitmap(bitmap,{width:size,height:size});
};
const libraryHost=new LibraryHost(new LibraryWatch(createNativeWatchFactory(dataDir),status=>{
  if(window&&!window.isDestroyed())window.webContents.send('xfin:library-status',status);
}),run);
const closeFlow=new CloseFlow(
  ()=>draftDirty,
  async()=>{
    const options:Electron.MessageBoxOptions={type:'warning',buttons:['Seguir editando','Descartar y salir'],defaultId:0,cancelId:0,title:'Cambios sin guardar',message:'Hay cambios sin guardar',detail:'Si sales ahora perderás los cambios del borrador. Tus playlists guardadas no se modificarán.'};
    const result=window?await dialog.showMessageBox(window,options):await dialog.showMessageBox(options);
    return result.response===1;
  },
  async()=>{supervisor?.shutdown();await legacy.shutdown();await profiles.shutdown();await optionalAi.shutdown();await loudness.shutdown();await libraryHost.close();await serato.waitForCommit();await offline.waitForCommit();await core?.close();},
  ()=>app.quit(),
);
const serato=new SeratoHost({
  request:run,
  choose:async()=>{
    const selected=await dialog.showOpenDialog(window!,{title:'Elige la carpeta _Serato_ o la carpeta que la contiene (por ejemplo, la raíz del disco o Música)',properties:['openDirectory']});
    return selected.canceled||selected.filePaths.length!==1?null:selected.filePaths[0];
  },
  confirm:async summary=>{
    const detail=confirmationDetail(summary);
    const result=await dialog.showMessageBox(window!,{type:'warning',title:'Confirmar exportación a Serato',message:`¿Exportar ${summary.filename}?`,detail,buttons:['Cancelar','Exportar a Serato'],defaultId:0,cancelId:0,noLink:true});
    return result.response===1;
  },
  reveal:filename=>shell.showItemInFolder(filename),
  isClosing:()=>closeFlow.isClosing,
});
const loudness=new LoudnessHost({
  request:run,
  confirm:async summary=>{
    const detail=[`${summary.trackCount} pistas seleccionadas`,...summary.folders,`Copias de seguridad: ${summary.backupDirectory}`,`Espacio estimado para copias: ${Math.ceil(summary.backupBytes/1024/1024)} MiB`,'El análisis escribirá automáticamente la sonoridad en su propia etiqueta. No cambia comentarios, descripciones ni las muestras de audio.'].join('\n\n');
    const result=await dialog.showMessageBox(window!,{type:'warning',title:'Confirmar sonoridad y escritura',message:'¿Analizar y actualizar las pistas seleccionadas?',detail,buttons:['Cancelar','Analizar y actualizar etiquetas'],defaultId:0,cancelId:0,noLink:true});
    return result.response===1;
  },
  cancel:()=>current?.method==='loudness.run'?core.request('cancel',{jobId:current.id}):Promise.resolve({cancelled:false}),
  isClosing:()=>closeFlow.isClosing,
});
const optionalAi=new OptionalAiHost({
  request:run,
  choose:async()=>{const result=await dialog.showOpenDialog(window!,{title:'Selecciona el archivo de credenciales de Nan Builders (no se leerá hasta una petición confirmada)',properties:['openFile','showHiddenFiles']});return result.canceled||result.filePaths.length!==1?null:result.filePaths[0];},
  confirm:async summary=>{
    const detail=[`Destinatario: ${summary.recipient}`,...summary.disclosure,summary.requestPreview,'La petición puede generar consumo en tu proveedor. Cancelar después del envío descarta la respuesta; no puede recuperar los datos ya enviados.'].filter(Boolean).join('\n\n');
    const result=await dialog.showMessageBox(window!,{type:'warning',title:'Confirmar solicitud opcional a Nan Builders',message:'¿Enviar solo esta solicitud?',detail,buttons:['Cancelar','Enviar esta solicitud'],checkboxLabel:'No volver a preguntar en cada consulta (activa la IA; puedes revertirlo en Ajustes)',defaultId:0,cancelId:0,noLink:true});
    if(result.response!==1)return false;
    if(!result.checkboxChecked)return true;
    // S4: «No volver a preguntar» is stored after the approved turn runs, so the save can never
    // revoke the turn the DJ just approved. It turns that switch on and nothing else: the enabled
    // state and revision come from the settings the host read right before, so a deferred save
    // never re-enables an AI the DJ turned off, and the chosen model is kept. S3 says in the chat
    // when it could not be stored.
    return {confirmed:true,storePreference:async status=>{await run('ai.settings.update',{revision:status.revision,enabled:status.enabled,autoAuthorize:true});}};
  },
  autoAuthorize:async()=>{try{const status=await run('ai.status',{});return status.autoAuthorize===true;}catch{optionalAi.note('auto_authorize_unavailable');return false;}},
  cancel:()=>current?.method==='ai.run'?core.request('cancel',{jobId:current.id}):Promise.resolve({cancelled:false}),
  isClosing:()=>closeFlow.isClosing,
});
const legacy=new LegacyImportHost({
  request:run,isClosing:()=>closeFlow.isClosing,canStart:()=>!draftDirty&&!current&&!dialogOpen&&!libraryHost.busy&&!serato.busy&&!optionalAi.busy&&!loudness.busy&&!profiles.busy&&!offline.busy,
  chooseDirectory:async()=>{const selected=await dialog.showOpenDialog(window!,{title:'Elige la carpeta de datos de XfinAudio anterior, con la aplicación cerrada',properties:['openDirectory']});return selected.canceled||selected.filePaths.length!==1?null:selected.filePaths[0];},
  confirm:async preview=>{const detail=[`Origen: ${preview.sourceDirectory}`,`${preview.playlistCount} playlists · ${preview.trackCount} registros · ${preview.referenceCount} referencias`,
    'Cierra la aplicación anterior y deja que finalice sus escrituras antes de continuar. Solo se admite el esquema compatible actual y un perfil nuevo vacío de XfinAudio.',
    'La carpeta original queda intacta y se conserva una copia de respaldo. Solo se importan volumen inicial y cohesión espectral de las preferencias; IA, vigilancia y sonoridad permanecen desactivadas.',
    'Después de importar debes cerrar y volver a abrir XfinAudio. Selecciona explícitamente tus carpetas de música y vuelve a escanear para autorizar sus pistas.'].join('\n\n');
    const result=await dialog.showMessageBox(window!,{type:'warning',title:'Confirmar importación de datos anteriores',message:'¿Importar estos datos en el perfil nuevo?',detail,buttons:['Cancelar','Importar y reiniciar después'],defaultId:0,cancelId:0,noLink:true});return result.response===1;},
});
const offline=new OfflineHost({request:run,isClosing:()=>closeFlow.isClosing,confirm:async preview=>{
  const result=await dialog.showMessageBox(window!,{type:'warning',title:'Eliminar playlist guardada',message:`¿Eliminar «${preview.name}»?`,detail:`${preview.trackCount} pistas en la playlist guardada. Se conservará una copia recuperable en los datos de XfinAudio. No se borrarán archivos de música.`,buttons:['Cancelar','Eliminar playlist'],defaultId:0,cancelId:0,noLink:true});return result.response===1;
}});
const profiles=new ProfilesHost({request:run,cancel:()=>current?.method==='profiles.complete'?core.request('cancel',{jobId:current.id}):Promise.resolve({cancelled:false}),isClosing:()=>closeFlow.isClosing});
const editSnapshot=(value:any)=>({...value,id:String(value.id)});
const summaries=(items:any[])=>items.map(item=>({id:String(item.id),name:item.name,trackCount:item.trackCount,createdAt:item.updatedAt}));
async function run(method:string,params:Record<string,unknown>={}) {
  if(current){
    // The core answers genuinely read-only queries inline; anything else would need
    // the slot the running job owns, so it keeps the exact exclusive refusal.
    // The reviewed inline set is the only path that may reach the core during a job.
    if(INLINE_CORE_METHODS.has(method))return core.request(method,params);
    throw new Error('Another task is still running');
  }
  const id=randomUUID();current={id,method};
  window?.webContents.send('xfin:progress',{jobId:id,operation:method,phase:'started',message:'Procesando…'});
  try{return await core.request(method,params,id);}finally{if(current?.id===id)current=null;}
}
async function action(method:string,raw:unknown) {
  const params=validateRequest(method,raw);
  if(!PREVIEW_SETUP_ACTIONS.has(method))assertDispatchable(method,{legacy:legacy.busy,offline:offline.busy,profiles:profiles.busy,serato:serato.busy,optionalAi:optionalAi.busy,loudness:loudness.busy,library:libraryHost.busy,dialog:dialogOpen,job:current!==null});
  if(legacy.restartRequired&&method!=='setDraftDirty')throw new Error('[legacy_restart_required] Restart required after import');
  if(closeFlow.isClosing&&method!=='setDraftDirty')throw new Error('La aplicación se está cerrando');
  if(draftDirty&&method==='deletePlaylist')throw new Error('[dirty_saved_draft] Save or discard drafts before deletion');
  if(draftDirty&&['previewLoudness','runLoudness'].includes(method))throw new Error('[dirty_draft] Save or discard drafts before loudness writes');
  switch(method) {
    case 'previewLegacyImport':return legacy.preview();
    case 'applyLegacyImport':try{return await legacy.apply(params.previewId as string);}finally{if(legacy.restartRequired)await libraryHost.close();}
    case 'discardLegacyImport':return legacy.discard(params.previewId as string);
    case 'reviewDetails':return run('review.details',params);
    case 'reviewCompare':return run('review.compare',params);
    case 'reviewRemove':return run('review.remove',params);
    case 'reviewReplace':return run('review.replace',params);
    case 'reviewExtend':return run('review.extend',params);
    case 'reviewCandidates':return run('review.candidates',params);
    case 'reviewSwap':return run('review.swap',params);
    case 'reviewResolveDuplicates':return run('review.resolve_duplicates',params);
    case 'reviewReorder':return run('review.reorder',params);
    case 'reviewUndo':return run('review.undo',params);
    case 'reviewRedo':return run('review.redo',params);
    case 'reviewResume':return run('review.resume',params);
    case 'prepSettings':return run('prep.settings.get');
    case 'savePrepSettings':return run('prep.settings.update',params);
    case 'queryLibrary':return offline.query(params);
    case 'searchPlaylists':return offline.search(params.request as string);
    case 'comparePlaylists':return offline.compare(params.playlistIds as string[]);
    case 'deletePlaylist':return offline.delete(params.playlistId as string);
    case 'listDeletedPlaylists':return offline.deleted();
    case 'restorePlaylist':return offline.restore(params.deletionId as string);
    case 'getProfileStatus':return run('profiles.status');
    case 'completeProfiles':return profiles.complete();
    case 'getProfileSettings':return run('profiles.settings.get');
    case 'saveProfileSettings':return run('profiles.settings.update',params);
    case 'getAiStatus':return run('ai.status');
    case 'saveAiSettings':return run('ai.settings.update',params);
    case 'chooseAiCredential':return optionalAi.choose(params);
    case 'clearAiCredential':return run('ai.credential.set',{revision:params.revision,path:null});
    case 'prepareAiRequest':return optionalAi.prepare(params);
    case 'inspectAiPayload':return run('ai.payload',params);
    case 'runAiRequest':return optionalAi.ask(params.previewId as string);
    case 'aiChatHistory':return run('ai.chat.history');
    case 'aiChatReset':return run('ai.chat.reset');
    case 'aiChatApply':return run('ai.chat.apply',params);
    case 'applyAiSuggestion':return run('ai.apply',params);
    case 'revealLoudnessBackups':return revealLoudnessBackups(dataDir,filename=>shell.showItemInFolder(filename));
    case 'revealLogs':return revealLogFolder(dataDir,filename=>shell.showItemInFolder(filename));
    case 'getLoudnessStatus':return run('loudness.status');
    case 'saveLoudnessSettings':return run('loudness.settings.update',params);
    case 'previewLoudness':return loudness.preview(params);
    case 'runLoudness':return loudness.run(params.previewId as string);
    case 'getPreferences':return run('settings.get');
    case 'savePreferences':return libraryHost.savePreferences(params);
    case 'getPreviewSetup':return previewSetup.load();
    case 'savePreviewSetup':return previewSetup.save(params);
    case 'getLibraryStatus':return libraryHost.status;
    case 'rescanLibrary':return libraryHost.rescan();
    case 'openLive':return run('live.open',params);
    case 'getLiveStatus':return run('live.status',params);
    case 'liveFollow':{const answer=await core.request('live.follow',params);void dragTrack?.remember(answer);return answer;}
    case 'dragTrack':return dragTrack?.drag(params)??null;
    case 'advanceLive':return run('live.next',params);
    case 'clearLive':return run('live.clear',params);
    case 'chooseSeratoDestination':return serato.choose();
    case 'detectSeratoDestination':return serato.detect();
    case 'previewSeratoExport':return serato.preview(params);
    case 'quickSeratoExport':return serato.quickExport(params);
    case 'commitSeratoExport':return serato.commit(params.previewId as string);
    case 'revealSeratoExport':return serato.reveal(params.receiptId as string);
    case 'setDraftDirty':draftDirty=params.dirty as boolean;return {dirty:draftDirty};
    case 'renamePlaylist':return summaries([await run('playlist.rename',{...params,playlistId:Number(params.playlistId)})])[0];
    case 'duplicatePlaylist':return summaries([await run('playlist.duplicate',{playlistId:Number(params.playlistId)})])[0];
    case 'openPlaylistEditor':return editSnapshot(await run('playlist.edit.open',{playlistId:Number(params.playlistId)}));
    case 'previewPlaylistEdit':return run('playlist.edit.preview',params);
    case 'savePlaylistEdit':return editSnapshot(await run('playlist.edit.save',params));
    case 'savePlaylistImprovement':return editSnapshot(await run('playlist.edit.save_improvement',params));
    case 'discardPlaylistEdit':return editSnapshot(await run('playlist.edit.discard',params));
    case 'chooseLibrary': {
      if(dialogOpen||current)throw new Error('Another task is still running');
      dialogOpen=true;
      try {
        const selected=await dialog.showOpenDialog(window!,{title:'Elige una carpeta de música',properties:['openDirectory']});
        if(selected.canceled||selected.filePaths.length!==1)return null;
        return await libraryHost.scan(selected.filePaths[0]);
      }finally{dialogOpen=false;}
    }
    case 'listLibrary': {const result=await core.request('library.list');return {...result,count:result.tracks.length};}
    case 'getMetadataReport':return run('metadata.report');
    case 'getPrepCatalog':return core.request('prep.catalog');
    case 'prepGenres':return core.request('prep.genres',params);
    case 'selectPrepVariant':return run('prep.select',params);
    case 'generatePrep':return run('prep.generate',params);
    case 'savePlaylist':return summaries([await run('playlist.save',params)])[0];
    case 'listPlaylists':return summaries((await core.request('playlist.list')).playlists);
    case 'savePlaylistReview':return run('playlist.save_review',params);
    case 'openPlaylist': {
      // The core answers the review a saved list now has; only a legacy answer without a review
      // identity gets the read-only fallback the host used to fabricate for every saved list.
      return savedPlaylistReview(await run('playlist.open',{playlistId:Number(params.playlistId)}));
    }
    case 'cancelCurrent':if(profiles.busy)return profiles.cancel();if(optionalAi.asking)return optionalAi.cancel();if(loudness.busy)return loudness.cancel();return current&&['library.scan','library.rescan','prep.generate','prep.select'].includes(current.method)?core.request('cancel',{jobId:current.id}):{cancelled:false};
    default:throw new Error('Unsupported action');
  }
}
/** Progress from whichever core the supervisor is running is forwarded to the window. */
function onCoreProgress(message:any):void {
  const job=current;
  if(!job||message.jobId!==job.id)return;
  const data=message.data??{};
  if(job.method==='profiles.complete'){const progress=profileProgress(data);if(progress)window?.webContents.send('xfin:progress',{jobId:message.jobId,operation:job.method,...progress,current:progress.processedCount,total:progress.totalCount});return;}
  if(job.method==='loudness.run'&&data.phase==='loudness_write'&&Array.isArray(data.trackIds)&&data.trackIds.length<=2){
    for(const trackId of data.trackIds)if(typeof trackId==='string'&&/^[a-f0-9]{64}$/.test(trackId))void core.request('track.resolve',{trackId}).then(track=>libraryHost.suppressPaths([track.path],5000)).catch(error=>console.error('Owned-write observation suppression unavailable',error));
    return;
  }
  window?.webContents.send('xfin:progress',{jobId:message.jobId,operation:job.method,phase:data.phase,current:data.processedCount,total:data.totalCount,stage:typeof data.stage==='string'?data.stage:undefined,message:data.fileName??data.message??data.phase});
}
/**
 * A stopped core can neither finish the running job nor keep watching the library.
 * Releasing the slot here is what keeps the host usable after a timeout, a crash or
 * a supervised restart; the supervisor decides whether a fresh core follows.
 */
function onCoreStopped(message:string):void {
  current=null;
  // The dead process kept every Serato destination, preview and receipt id in memory.
  serato.reset();
  void libraryHost.close();
  if(window&&!window.isDestroyed())window.webContents.send('xfin:progress',{jobId:'',operation:'core',phase:'error',message});
}
/**
 * The window was told the core stopped, so a supervised restart must tell it the core is
 * back; otherwise the app keeps asking for a restart that already happened.
 */
function notifyCoreRestarted():void {
  if(window&&!window.isDestroyed())window.webContents.send('xfin:progress',{jobId:'',operation:'core',phase:'restarted',message:'El servicio local volvió a estar disponible.'});
}
async function start() {
  const repoRoot=path.resolve(__dirname,'../../..');
  const env=coreEnvironment(process.env);
  let executable=path.join(process.resourcesPath,'core','xfinaudio-core');
  let args=['--data-dir',dataDir];
  if(!app.isPackaged){
    executable=process.env.XFIN_PYTHON??path.join(repoRoot,'.venv-headless','bin','python');
    args=['-m','xfinaudio.headless',...args];env.PYTHONPATH=path.join(repoRoot,'src');
  }
  /** Every core the supervisor creates is wired here, so main keeps one event contract across restarts. */
  const wireCore=(next:PythonBridge):PythonBridge=>{
    core=next;
    // A fresh core knows no id the previous one issued, so nothing may survive a restart.
    serato.reset();
    next.on('progress',message=>onCoreProgress(message));
    next.on('stopped',message=>onCoreStopped(message));
    return next;
  };
  supervisor=new CoreSupervisor<PythonBridge>({
    create:()=>wireCore(new PythonBridge(executable,args,env,{log:line=>log.write(`[core] ${line}`)})),
    onStarted:(_next,attempt)=>{
      log.write(attempt===0?'core started':`core restarted (attempt ${attempt})`);
      // The watcher and the window were bound to the previous process; a fresh
      // core must reload its roots before anything else waits on it.
      if(attempt>0)void libraryHost.initialize().then(notifyCoreRestarted,notifyCoreRestarted);
    },
    onStopped:message=>log.write(`core stopped: ${message}`),
    onRestart:(attempt,delayMs)=>log.write(`core restart ${attempt} scheduled in ${delayMs} ms`),
    onExhausted:restarts=>{
      log.write(`core restart limit reached after ${restarts} restarts; the app keeps its restart message`);
      // The retry budget is spent: the existing restart-the-app message stands.
      if(window&&!window.isDestroyed())window.webContents.send('xfin:progress',{jobId:'',operation:'core',phase:'error',message:'El servicio local se detuvo y no se pudo reiniciar.'});
    },
  });
  supervisor.start();
  const isolated=session.fromPartition('xfin-offline');
  // S11a: the window may check that it can select an output device for preview playback,
  // and only from the app's own page; granting any request would allow capture.
  isolated.setPermissionRequestHandler((_contents,_permission,callback)=>callback(false));
  isolated.setPermissionCheckHandler((_contents,permission,requestingOrigin,details)=>permissionCheckAllowed(permission,requestingOrigin,APP_ORIGIN,(details as {mediaType?:string}).mediaType));
  isolated.webRequest.onBeforeRequest((details,callback)=>{
    const url=new URL(details.url);callback({cancel:!['xfin-app:','xfin-audio:'].includes(url.protocol)});
  });
  isolated.on('will-download',(event)=>event.preventDefault());
  const rendererRoot=path.resolve(__dirname,'../renderer');
  isolated.protocol.handle('xfin-app',async request=>{
    try{
      if(request.method!=='GET')return new Response(null,{status:405});
      const filename=assetPath(request.url,rendererRoot);
      const mime=filename.endsWith('.html')?'text/html':filename.endsWith('.css')?'text/css':'text/javascript';
      return new Response(await readFile(filename),{headers:{'Content-Type':mime,'Content-Security-Policy':CSP,'X-Content-Type-Options':'nosniff'}});
    }catch{return new Response(null,{status:404});}
  });
  isolated.protocol.handle('xfin-audio',request=>legacy.restartRequired||legacy.busy?new Response(null,{status:409}):audioResponse(request,id=>core.request('track.resolve',{trackId:id}))); 
  dragTrack=createDragTracks<NativeImage>({
    request:run,
    startDrag:drag=>{if(window&&!window.isDestroyed())window.webContents.startDrag(drag);},
    fileExists:async file=>{try{return (await stat(file)).isFile();}catch{return false;}},
    icon:dragIcon(),
  });
  window=new BrowserWindow({width:1440,height:940,minWidth:900,minHeight:650,backgroundColor:'#10151b',show:false,webPreferences:{
    preload:path.join(__dirname,'preload.js'),session:isolated,nodeIntegration:false,contextIsolation:true,sandbox:true,
    webSecurity:true,allowRunningInsecureContent:false,webviewTag:false,devTools:!app.isPackaged,
  }});
  window.removeMenu();
  window.webContents.setWindowOpenHandler(()=>({action:'deny'}));
  window.webContents.on('will-navigate',(event)=>event.preventDefault());
  window.webContents.on('will-attach-webview',(event)=>event.preventDefault());
  ipcMain.handle('xfin:action',(event,method,params)=>{
    if(event.sender!==window?.webContents||!event.senderFrame||event.senderFrame!==window.webContents.mainFrame||!isTrustedSender(event.senderFrame.url))throw new Error('Untrusted caller');
    return action(method,params);
  });
  window.once('ready-to-show',()=>window?.show());
  window.on('close',event=>{if(!closeFlow.readyToQuit){event.preventDefault();void closeFlow.request().catch(error=>console.error(error));}});
  window.on('closed',()=>{window=null;});
  await libraryHost.initialize();
  await window.loadURL(APP_URL);
}
app.on('before-quit',event=>{
  if(closeFlow.readyToQuit)return;
  event.preventDefault();
  void closeFlow.request().catch(error=>console.error(error));
});
app.on('window-all-closed',()=>app.quit());
// A normal signal (kill, Ctrl+C) closes the app in order without asking; unsaved drafts are discarded.
const quitOnSignal=(signal:NodeJS.Signals):void=>{
  log.write(`received ${signal}: closing without the unsaved-changes dialog`);
  void closeFlow.request(true).catch(error=>console.error(error));
};
process.on('SIGTERM',()=>quitOnSignal('SIGTERM'));
process.on('SIGINT',()=>quitOnSignal('SIGINT'));
app.on('second-instance',()=>{if(window){if(window.isMinimized())window.restore();window.focus();}});
process.on('uncaughtException',error=>{log.write(`uncaught exception: ${describeFailure(error)}`);console.error(error);});
process.on('unhandledRejection',reason=>{log.write(`unhandled rejection: ${describeFailure(reason)}`);console.error(reason);});
// The brand that publishes the app, shown in the system About panel.
app.setAboutPanelOptions({applicationName:'XfinAudio',applicationVersion:app.getVersion(),copyright:'by BlueSystemAudio'});
if(ownsInstance)app.whenReady().then(start).catch(error=>{console.error(error);app.quit();});
