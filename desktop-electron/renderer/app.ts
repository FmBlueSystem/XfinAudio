import {prepSummaries,localizeReviewNotice,prepErrorField,revealControl,spectralNotice,workflowStep,ToolOrigins} from './workflow.js';
import {localizeStrategy,strategyLabel} from './strategy-labels.js';
import {GENERATE_RETRY,PREP_VARIANT_COUNT,REMEMBERED_NAME_CLEAR,eraPrompt,generateFailedLine,generatingLine,genreFitLine,openingGenreLine,rememberedNameLine} from './prep-guidance.js';
import type {GenreFit} from './prep-guidance.js';
import {genreFit} from './genre-picker.js';
import type {GenreCatalog} from './genre-picker.js';
import type {OperationStage} from './operation-status.js';
import {pendingReviewChecks,reviewNoticeCount,transitionQuality,transitionScoresOf} from './review-facts.js';
import { SHORT_LIST_NO_CANDIDATES, SHORT_LIST_WITHOUT_GENRE, alternativeLabel, extendLabel, extendedLine, isShortListWarning, largerAlternative, shortListGenre, shortListOf, shortListTitle } from './short-list-notice.js';
import type { ShortListFact } from './short-list-notice.js';
import {LegacyImportController} from './legacy-import.js';
import type {LegacyImportApi} from './legacy-import.js';
import {createLegacyImportView} from './legacy-import-view.js';
import {GeneratedReviewController} from './generated-review.js';
import type {DetailedReview, GeneratedReviewApi} from './generated-review.js';
import {createGeneratedReviewView} from './generated-review-view.js';
import {PrepSettingsController} from './prep-settings.js';
import type {PrepFormSnapshot, PrepSettingsApi} from './prep-settings.js';
import {createPrepSettingsView} from './prep-settings-view.js';
import {OfflineBrowseView,LIBRARY_COLUMNS} from './offline-browse.js';
import type {OfflineBrowseApi} from './offline-browse.js';
import {createProfilesView,profileShortTracksLabel,profileStatus,profileUnanalyzableLabel,profileStageNames} from './profiles.js';
import type {ProfilesApi,ProfileStatus} from './profiles.js';
import {ProfileSettingsController,createProfileSettingsView} from './profile-settings.js';
import { draftMessage } from './draft-notice.js';
import type { DraftBlocker } from './draft-notice.js';
import { createDiscardGuard, createDiscardPrompt } from './discard-guard.js';
import type {ProfileSettingsApi} from './profile-settings.js';
import { OptionalAiController } from './optional-ai.js';
import type { OptionalAiApi, AiSurface, AiContext } from './optional-ai.js';
import { createOptionalAiView } from './optional-ai-view.js';
import { ListChatController } from './list-chat.js';
import type { ListChatApi } from './list-chat.js';
import { createListChatView } from './list-chat-view.js';
import { BotWindowController } from './bot-window.js';
import { createBotWindowView } from './bot-window-view.js';
import { PreferencesController } from './preferences.js';
import { LoudnessController } from './loudness.js';
import type { LoudnessApi } from './loudness.js';
import { createLoudnessView } from './loudness-view.js';
import type { PreferencesApi } from './preferences.js';
import { createPreferencesView } from './preferences-view.js';
import { createLeftOutNotice } from './left-out-notice.js';
import { createLibraryStatusView } from './library-status.js';
import type { LibraryStatus } from './library-status.js';
import { createOperationStatus } from './operation-status.js';
import { LiveController } from './live.js';
import { createLiveView } from './live-view.js';
import { LiveFollowController } from './live-follow.js';
import { createLiveFollowView } from './live-follow-view.js';
import { SeratoExportController } from './serato-export.js';
import type { SeratoExportSource } from './serato-export.js';
import { createSeratoExportView } from './serato-export-view.js';
import { SeratoQuickExportController, createSeratoQuickExportView, quickExportAvailable } from './serato-quick-export.js';
import { errorCode,userErrorMessage } from './errors.js';
import { SavedPlaylistEditor } from './editor.js';
import { createEditorView } from './editor-view.js';
import { keyDoubtMarker } from './key-doubt-view.js';
import { bpmText, buildPrepInput, canSaveAsNew, canSaveReview, filterTracks, formatDuration, formatYear, formatAudioFormat, formatBitrate, hasPrepMetadata, isCoreFailure, isCoreRestored, normalizePrepName, OperationGate } from './model.js';
import type { LibraryResult, MetadataFilter, PlaylistSummary, PrepFields, PrepStrategy, PrepVariant, PrepVariantSummary, Readiness, ReviewResult, Route as ExistingRoute, Track, XfinApi } from './model.js';
import { renderMetadataPanel } from './metadata.js';
import type { MetadataReport } from './metadata.js';
import { createPlayer } from './player.js';
import { createPreviewOutput } from './preview-output.js';
import { createPreviewSetupStorage } from './preview-setup-storage.js';
import { createTrackSearchView } from './track-search-view.js';
import { createTrackPicker } from './track-picker-view.js';

type Route = ExistingRoute | 'preferences' | 'loudness' | 'ai';
type AppApi = XfinApi & LegacyImportApi & GeneratedReviewApi & PrepSettingsApi & OfflineBrowseApi & ProfilesApi & ProfileSettingsApi & PreferencesApi & LoudnessApi & OptionalAiApi & Partial<ListChatApi> & { getLibraryStatus(): Promise<LibraryStatus>; rescanLibrary(): Promise<LibraryResult>; onLibraryStatus(callback: (status: LibraryStatus) => void): () => void; };
declare global { interface Window { xfin: AppApi; } }
const api = window.xfin;
let coreAvailable = Boolean(api);
let restartRequired=false;
let renderLegacyImport=():void=>{};
let coreFailure = api ? '' : 'Abre XfinAudio desde su aplicación de escritorio';
const element = <T extends HTMLElement = HTMLElement>(id: string): T => document.getElementById(id) as T;
const make = <K extends keyof HTMLElementTagNameMap>(tag: K, text = '', className = '') => {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
};
const gate = new OperationGate();
// The session bar offers the list the core kept in progress after every change. The
// control is created here so the recovered list needs no new page markup, and it holds
// only the opaque payload the review page always renders.
const resumeReview = document.createElement('button');
resumeReview.id = 'resume-review';
resumeReview.type = 'button';
resumeReview.className = 'text-button';
resumeReview.hidden = true;
resumeReview.textContent = 'Continuar con la lista en curso';
element('session-resume').append(resumeReview);
// One global status region: it owns whether the app is working, where it is inside the work,
// and how the last operation ended.
const operationStatus = createOperationStatus(element('operation-status'));
// The generated review counts as edited once its reviewId differs from the one it had when it
// was generated, chosen as a variant or opened: the three actions that replace it ask first.
const discardGuard = createDiscardGuard();
const discardPrompt = createDiscardPrompt(element('main-content'), { canAct: () => coreAvailable && !gate.busy });
// Only an edited review turns an action into a question; without edits the action runs
// synchronously, exactly as it did before the guard existed.
const unlessEditsWouldBeLost = (action: () => void): void => {
  if (!discardGuard.edited(review)) { action(); return; }
  void discardPrompt.ask().then((discard) => { if (discard) action(); });
};
let operationTrigger: HTMLElement | null = null;
let operationFinishing = false;
// Chained work is one job with numbered steps: a scan that hands over to automatic profile
// completion shows «Paso 1 de 2» and then «Paso 2 de 2». The kind keeps each step honest, so
// an unrelated read in between never borrows the chain's numbering.
let jobSteps: { index: number; total: number; kind: string } | null = null;
const stepsOf = (kind: string): { index: number; total: number } | null => jobSteps && jobSteps.kind === kind ? { index: jobSteps.index, total: jobSteps.total } : null;
const NOT_A_JOB = ['[data-route]', '.nav-item', '[data-track-id]', '[data-library-sort]', '#tool-back', '#cancel-operation', '#context-ai', '#context-status-open'];
// Chromium focuses a clicked button, but Enter inside a form does not, so the app remembers the
// control that started the work and marks exactly that one as working.
if (typeof document.addEventListener === 'function') document.addEventListener('click', (event) => {
  const target = event.target as HTMLElement | null;
  const button = target && typeof target.closest === 'function' ? target.closest('button') : null;
  operationTrigger = button && !(button as HTMLButtonElement).disabled && typeof button.matches === 'function' && !NOT_A_JOB.some((selector) => (button as HTMLElement).matches(selector)) ? button : null;
  // A click that started nothing must never mark an unrelated control during the next job.
  void Promise.resolve().then(() => { if (!gate.busy) operationTrigger = null; });
}, true);
// The core remembers the last form it generated with, but a form the user already
// changed always wins over that memory.
let prepFormEdited = false;
let rememberedStrategy: string | null = null;
// S7: the genre catalog the picker last loaded, with the opening track it was seeded with.
let seededGenres: { catalog: GenreCatalog; seedId: string } | null = null;
// S8: the opening track whose decade question the user already answered (never asked twice).
let eraAnsweredFor = '';
let eraOpenedFor = '';
// S9: the non-empty name a previous session left in the form, until the user clears or edits it.
let rememberedName = '';
// S10: the visible progress line under «Generar lista» while one generation runs.
let prepProgress: { started: number; stage: OperationStage | null; timer: ReturnType<typeof setInterval> | null } | null = null;
// The opening track is chosen with a searchable combobox. The picker keeps the selected
// opaque id in #prep-start, so PrepFields, its validations and startTrackId are unchanged.
const trackSearch = createTrackSearchView({
  // A new opening track also asks the genre picker for its catalog (S7 compatibility line).
  changed: () => { prepFormEdited = true; renderPrepSummaries(); renderPrepSettings(); element('prep-validation').hidden = true; syncAiContext(); },
});
// Closing, required and excluded tracks are chosen with the same searchable picker as the
// opening track. Each picker writes only into its existing select, so the generate request,
// the saved controls and the remembered form keep reading the very same values.
const pickerChanged = (settings: boolean): void => { prepFormEdited = true; if (settings) prepSettings?.edited(); renderPrepSummaries(); element('prep-validation').hidden = true; syncAiContext(); };
const endPicker = createTrackPicker({ id: 'end', kind: 'end', multiple: false, changed: () => pickerChanged(false) });
const requiredPicker = createTrackPicker({ id: 'required', kind: 'required', multiple: true, changed: () => pickerChanged(true) });
const excludedPicker = createTrackPicker({ id: 'excluded', kind: 'excluded', multiple: true, changed: () => pickerChanged(true) });
const trackPickers = [endPicker, requiredPicker, excludedPicker];
const syncTrackPickers = (): void => { for (const picker of trackPickers) picker.sync(); };
// An improvement preview can only be persisted through the dedicated proposal-bound
// route. Without that bridge the editor improvement surface is disabled rather than
// producing a bound draft that could not be saved safely.
const editorImprovementAvailable = (): boolean => typeof api?.savePlaylistImprovement === 'function';
let route: Route = 'library';
const toolOrigins = new ToolOrigins();
const toolTriggers = new Map<Route, HTMLElement>();
let routeRevision = 0;
let library: Track[] = [];
const LIBRARY_WINDOW = 200;
let libraryVisibleLimit = LIBRARY_WINDOW;
let libraryWindowKey = '';
let libraryRevision = 0;
let visibleRevision = 0;
let renderedTrackChoicesRevision = -1;
let offlineLibrary:Track[]|null=null;
let libraryWorklist:SeratoExportSource|null=null;
let offline:OfflineBrowseView|undefined;
let libraryStatus: LibraryStatus | null = null;
let libraryGeneration = 0;
let profilesSnapshot:ProfileStatus|null=null;
let profilesStale=false;
let profilesError='';
let profilesProgressEta:number|null=null;
let profileAutoPending:number|null=null;
let profileBootstrapPending=typeof api?.getProfileStatus==='function';
let profileSettingsAttempted=false;
let profileSettingsDirty=false;
let prepSettingsDirty=false;
let prepSettings:PrepSettingsController|undefined;
let prepSettingsBootstrapPending=typeof api?.prepSettings==='function'&&typeof api?.savePrepSettings==='function';
let renderPrepSettings=():void=>{};
let renderGeneratedReview=():void=>{};
// T5: the review editor, when the host offers it; the table's «Reemplazar» and the duplicate
// warning's «Resolver repetidos» reach the core through it, like every other review edit.
let reviewEditor:GeneratedReviewController|null=null;
const prepSettingsAvailable=():boolean=>typeof api?.prepSettings==='function'&&typeof api?.savePrepSettings==='function';
let renderProfiles=():void=>{};
let renderProfileSettings=():void=>{};
const profilesAvailable=():boolean=>typeof api?.getProfileStatus==='function'&&typeof api?.completeProfiles==='function';
const profileSettingsAvailable=():boolean=>typeof api?.getProfileSettings==='function'&&typeof api?.saveProfileSettings==='function';
let libraryBootstrapped = false;
let libraryBootError: string | null = null;
// The core stores the generated review it had after every change and rebinds it at
// start; this start-screen offer is the only way back to it, and it holds the same
// opaque payload the review page always renders — never a path.
let recoveredReview: ReviewResult | null = null;
let reviewResumePending = typeof api?.reviewResume === 'function';
let preferencesBootstrapPending = typeof api?.getPreferences === 'function' && typeof api?.savePreferences === 'function';
let statusBootstrapPending = Boolean(api?.getLibraryStatus);
let editorDirty = false;
let preferencesDirty = false;
let preferenceLabelsPending = false;
let loudnessDirty = false;
let aiDirty = false;
let ai: OptionalAiController | undefined;
let renderAi = (): void => {};
let listChat: ListChatController | undefined;
let renderListChat = (): void => {};
let renderBotWindow = (): void => {};
let aiContextKey = '';
let deferredAiApply: (() => void) | null = null;
let aiLibraryFilter: Set<string> | null = null;
let aiFilterRevision = 0;
const aiSavedScope = new Set<string>();
let aiSavedSelection: { ids: string[]; names: string[]; comparison: string } | null = null;
let metadataReport: MetadataReport | null = null;
let review: ReviewResult | null = null;
let strategies: PrepStrategy[] = [];
let catalogLoaded = false;
let prepPlan: { id: string; variants: PrepVariantSummary[] } | null = null;
/** The genre the current generation used: the prep genre field at that moment, empty if none. */
let generationGenre = '';
/** The line the last extension of the review in hand answered; empty until one runs. */
let shortListResult = '';
const variantNames: Record<PrepVariant, string> = { safe: 'Segura', balanced: 'Equilibrada', adventurous: 'Aventurera' };
const readinessNames: Record<Readiness, string> = { ready: 'Lista para revisar', needs_review: 'Revisión recomendada', blocked: 'Necesita atención' };
let playlists: PlaylistSummary[] = [];
let playlistsLoaded = false;
let activeKind = '';
let activeJobId = '';
let cancellable = false;
const titles: Record<Route, string> = { library: 'Biblioteca', metadata: 'Metadatos', prep: 'Crear lista', review: 'Revisar y exportar', playlists: 'Playlists guardadas', editor: 'Editar playlist', serato: 'Exportar a Serato', live: 'Asistente Live', preferences: 'Ajustes', loudness: 'Sonoridad', ai: 'IA opcional' };
// S11 (b)-(e): the browser reaches this module as arguments, so the routing itself is tested
// with fakes. S14 (b): the choice is kept by the host (`preview-setup.json`), never by
// `localStorage`, whose session is in memory and empty after every restart.
const previewSetup = createPreviewSetupStorage(api);
const previewOutput = createPreviewOutput({
  enumerateDevices: () => (navigator.mediaDevices ? navigator.mediaDevices.enumerateDevices() : Promise.resolve([])),
  createAudioContext: (options) => new AudioContext(options as AudioContextOptions),
  storage: previewSetup,
  listenDeviceChange: (listener) => {
    const devices = navigator.mediaDevices;
    if (!devices) return () => {};
    devices.addEventListener('devicechange', listener);
    return () => devices.removeEventListener('devicechange', listener);
  },
  changed: () => { renderLiveFollow(); renderLive(); },
});
// S14 (b): the remembered output, pair and calibration are applied as soon as the host answers.
void previewSetup.load().then((restored) => { if (restored) previewOutput.reload(); });
void previewOutput.refresh();
const player = createPlayer(() => {
  document.querySelectorAll<HTMLButtonElement>('[data-track-id]').forEach((button) => {
    const playing = player.isPlaying(button.dataset.trackId ?? '');
    button.textContent = playing ? 'Ⅱ' : '▶';
    button.setAttribute('aria-label', `${playing ? 'Pausar' : 'Escuchar'} ${button.dataset.trackTitle ?? 'pista'}`);
    button.closest('tr')?.classList.toggle('playing', playing);
  });
}, previewOutput);

let renderLive = (): void => {};
let live: LiveController;
let renderSerato = (): void => {};
let serato: SeratoExportController;
let renderEditor = (): void => {};
const editor = new SavedPlaylistEditor(api, {
  canAct: () => coreAvailable && !gate.busy,
  changed: () => { renderEditor(); syncAiContext(); },
  dirtyChanged: (dirty) => {
    serato?.invalidatePreview();
    editorDirty = dirty;
    syncDraftDirty();
  },
  navigate: () => navigate('editor', false),
  perform: (label, task, apply, failure) => perform('editor', label, task, (result, current) => {
    apply(result, current);
    // The bound improvement save ran a different route, so the generic "only kept by pressing
    // Guardar cambios" copy would contradict the draft state it just persisted.
    if (label.startsWith('Guardando mejora')) showStatus('Mejora guardada en la playlist. Ya no hay cambios pendientes.');
    else showStatus(label.startsWith('Guardando') ? 'Cambios guardados' : 'Borrador actualizado', 'Los cambios solo se conservan al pulsar Guardar cambios');
  }, false, failure),
});
renderEditor = createEditorView(element('editor-container'), editor, {
  canAct: () => coreAvailable && !gate.busy,
  play: (track) => { void player.select(track).catch(() => showStatus('No se puede abrir esta pista', 'Comprueba que el archivo siga disponible', true)); },
  improvement: editorImprovementStatus,
  openImprovement,
  // Applying to the draft replaces the read-only review banner it invalidates.
  improvementApplied: () => showStatus('Mejora aplicada al borrador. Usa «Guardar mejora» para conservarla en la playlist.'),
});
renderEditor();
/** Availability and actionable reason for the editor improvement CTA, derived from the exact draft. */
function editorImprovementStatus(): { available: boolean; hint: string } {
  const draft = editor.draft;
  if (!draft) return { available: false, hint: 'Abre una playlist guardada para mejorarla con IA.' };
  if (!editorImprovementAvailable()) return { available: false, hint: 'Esta versión no puede guardar una mejora con IA, así que no se enviará nada. Pide una propuesta local desde el editor.' };
  const count = draft.tracks.length;
  if (count < 2 || count > 80) return { available: false, hint: `La mejora con IA necesita entre 2 y 80 pistas en el borrador (ahora hay ${count}). Ajusta el borrador para continuar.` };
  // The panel's prepare action also depends on the AI settings, so refuse the CTA with the
  // reason instead of opening a panel where nothing can be clicked.
  const aiStatus = ai?.snapshot;
  if (aiStatus && (!aiStatus.enabled || !aiStatus.configured)) return { available: false, hint: 'Configura la asistencia IA en Ajustes antes de mejorar con IA.' };
  if (aiDirty) return { available: false, hint: 'Guarda o descarta los cambios de IA pendientes antes de mejorar con IA.' };
  return { available: true, hint: '' };
}
/** Explicit reveal only: opens the existing AI panel and focuses its instruction. Never prepares or contacts the provider. */
function openImprovement(): void {
  const panel = element<HTMLDetailsElement>('ai-panel');
  if (panel.hidden || !editor.draft || !editorImprovementStatus().available) return;
  panel.open = true;
  syncAiContext();
  revealControl(element('optional-ai-request'));
  loadAiIfOpen();
}

serato = new SeratoExportController(api, {
  canAct: () => coreAvailable && !gate.busy && !(editor.dirty && serato.source?.kind === 'saved' && serato.source.playlistId === editor.draft?.id),
  changed: () => renderSerato(),
  perform: (label, task, apply, failure) => perform('serato', label, task, (result, current) => { apply(result, current); showStatus('Serato', serato.status || 'Operación completada'); }, false, failure),
});
renderSerato = createSeratoExportView(element('serato-container'), serato, { canAct: () => coreAvailable && !gate.busy && !(editor.dirty && serato.source?.kind === 'saved' && serato.source.playlistId === editor.draft?.id) });
renderSerato();
let renderSeratoQuick = (): void => {};
const seratoQuickCanAct = (): boolean => coreAvailable && !gate.busy;
const seratoQuick = new SeratoQuickExportController(api, {
  canAct: seratoQuickCanAct,
  changed: () => renderSeratoQuick(),
  // The result must survive a navigation; the quick notice keeps its own receipt.
  perform: (label, task, apply, failure) => perform('serato-quick', label, task, (value, current) => {
    apply(value, current);
    // A success is reported in the quick notice; the bar keeps a short completion so it
    // never keeps saying the export is still running.
    if (seratoQuick.tone === 'success') showStatus('Exportación a Serato completada', seratoQuick.receipt?.filename ?? '');
    else showStatus(seratoQuick.notice, seratoQuick.detail, seratoQuick.tone === 'blocked');
  }, false, failure),
});
renderSeratoQuick = createSeratoQuickExportView(element('serato-quick-export-container'), seratoQuick, { canAct: seratoQuickCanAct }, (source, name) => openSerato(source, name));
renderSeratoQuick();
live = new LiveController(api, {
  canAct: () => coreAvailable && !gate.busy,
  changed: () => { renderLive(); syncAiContext(); },
  perform: (label, task, apply, failure) => perform('live', label, task, (result, current) => { apply(result, current); showStatus('Guía Live actualizada', 'Las marcas son manuales y no controlan la reproducción de Serato'); }, false, failure),
});
const liveView = createLiveView(element('live-container'), live, {
  canAct: () => coreAvailable && !gate.busy,
  isConnected: () => coreAvailable,
  previewEnabled: () => previewOutput.available,
  play: track => { void player.select(track).catch(() => showStatus('No se puede abrir esta pista', 'Comprueba que siga disponible', true)); },
});
renderLive = liveView.render;
renderLive();
window.addEventListener('beforeunload', () => liveView.dispose(), { once: true });
// S5: the follow-Serato section lives on the same Live screen and opens without a generated
// list. It polls the read-only `liveFollow` answer every 3 seconds while the screen is open.
let renderLiveFollow = (): void => {};
const liveFollow = new LiveFollowController(api, {
  canAct: () => coreAvailable && !gate.busy,
  changed: () => renderLiveFollow(),
});
const liveFollowView = createLiveFollowView(element('live-follow-container'), liveFollow, {
  play: track => { void player.select(track).catch(() => showStatus('No se puede abrir esta pista', 'Comprueba que siga disponible', true)); },
  // S9: the rows ask the bridge for their own file; the path never comes back here.
  api,
  // S11 (c): the output setting lives under the follow section.
  preview: previewOutput,
});
renderLiveFollow = liveFollowView.render;
renderLiveFollow();
window.addEventListener('beforeunload', () => liveFollowView.dispose(), { once: true });
let renderPreferences = (): void => {};
const preferencesAvailable = (): boolean => typeof api?.getPreferences === 'function' && typeof api?.savePreferences === 'function';
const preferences = new PreferencesController(api, {
  canAct: () => coreAvailable && !gate.busy && preferencesAvailable(),
  changed: () => renderPreferences(),
  dirtyChanged: (dirty) => { preferencesDirty = dirty; syncDraftDirty(); },
  applied: (snapshot, reason) => player.applyPreferencesVolume(snapshot.previewVolume, reason),
  perform: (label, task, apply, failure) => perform(label.startsWith('Actualizando bibliotecas') ? 'preferences-labels' : 'preferences', label, task, (result, current) => {
    apply(result, current); showStatus(label.startsWith('Guardando') ? 'Preferencias guardadas' : label.startsWith('Actualizando bibliotecas') ? 'Bibliotecas registradas actualizadas' : 'Preferencias actualizadas');
  }, false, failure),
});
renderPreferences = createPreferencesView(element('preferences-container'), preferences, { canAct: () => coreAvailable && !gate.busy && preferencesAvailable() });
const profileSettings=new ProfileSettingsController(api,{
  canAct:()=>coreAvailable&&!gate.busy&&profileSettingsAvailable(),changed:()=>renderProfileSettings(),
  dirtyChanged:dirty=>{profileSettingsDirty=dirty;syncDraftDirty();},
  applied:()=>{libraryGeneration++;invalidateAiSource();editor.invalidatePreview();serato.invalidatePreview();invalidatePrep();},
  perform:(label,task,apply,failure)=>perform('profile-settings',label,task,value=>{apply(value);showStatus('Ajustes de cohesión guardados', 'Se aplican a las próximas generaciones de listas.');},false,failure),
});
renderProfileSettings=createProfileSettingsView(element('profile-settings-container'),profileSettings,{canAct:()=>coreAvailable&&!gate.busy&&profileSettingsAvailable()});
let renderLoudness = (): void => {};
const loudnessAvailable = (): boolean => ['getLoudnessStatus', 'saveLoudnessSettings', 'previewLoudness', 'runLoudness'].every((key) => typeof api?.[key as keyof AppApi] === 'function');
const loudness = new LoudnessController(api, {
  canAct: () => coreAvailable && !gate.busy && loudnessAvailable(),
  changed: () => renderLoudness(),
  dirtyChanged: (dirty) => { loudnessDirty = dirty; syncDraftDirty(); },
  applied: (snapshot, reason) => {
    if (reason === 'save') { serato.invalidatePreview(); invalidatePrep(); }
    if (reason === 'run' && loudness.result && (!loudness.result.cancelled || loudness.result.changedCount + loudness.result.unchangedCount + loudness.result.failureCount + loudness.result.backupCount > 0)) {
      libraryGeneration++; metadataReport = null; editor.invalidatePreview(); serato.invalidatePreview(); invalidatePrep();
      if (!loudness.result.warning) applyLibrary({ tracks: snapshot.tracks.map((entry) => entry.track), count: snapshot.totalTracks });
    }
  },
  perform: async (label, task, apply, failure) => {
    const isRun = loudness.pending === 'run';
    const drafts = draftBlockers();
    if ((isRun || loudness.pending === 'preview') && drafts.length) {
      const error = { code: 'dirty_draft' }; failure(error);
      loudness.error = draftMessage(drafts, 'analizar sonoridad'); renderLoudness();
      showStatus('Hay cambios sin guardar', loudness.error, true); return;
    }
    if (isRun) player.stopIfMissing(new Set());
    await perform(isRun ? 'loudness' : 'loudness-settings', label, task, (result, current) => {
      apply(result, current);
      if (isRun && loudness.result) {
        const receipt = loudness.result;
        showStatus(receipt.warning ? 'Sonoridad finalizada con aviso' : receipt.cancelled ? 'Sonoridad cancelada' : 'Sonoridad finalizada', `${receipt.changedCount} escrituras completadas · ${receipt.unchangedCount} sin cambios · ${receipt.failureCount} fallidas · ${receipt.backupCount} copias. Las escrituras ya completadas se conservan con sus copias de seguridad.${receipt.warning ? ` ${receipt.warning}` : ''}`, Boolean(receipt.warning), receipt.cancelled && !receipt.warning ? 'cancelled' : 'done');
      } else showStatus(label.startsWith('Guardando') ? 'Ajustes de sonoridad guardados' : 'Sonoridad actualizada');
    }, isRun, failure);
  },
});
renderLoudness = createLoudnessView(element('loudness-container'), loudness, { canAct: () => coreAvailable && !gate.busy && loudnessAvailable(), draftBlockers });
const aiAvailable = (): boolean => ['getAiStatus', 'saveAiSettings', 'chooseAiCredential', 'clearAiCredential', 'prepareAiRequest', 'inspectAiPayload', 'runAiRequest', 'applyAiSuggestion'].every((key) => typeof api?.[key as keyof AppApi] === 'function');
ai = new OptionalAiController(api, {
  canAct: () => coreAvailable && !gate.busy && aiAvailable(),
  // The improvement replacement toggle changes the disclosed scope, so it must refresh
  // the app-level context identity too. syncAiContext is idempotent: it only calls
  // setContext while the identity differs, which bounds the re-entry.
  changed: () => { renderAi(); syncAiContext(); renderEditor(); },
  dirtyChanged: (dirty) => { aiDirty = dirty; syncDraftDirty(); },
  applied: (surface, data) => {
    const change = planAiApply(surface, data); const context = aiContextKey;
    deferredAiApply = () => { if (context === aiContextKey) change(); };
  },
  perform: (label, task, apply, failure) => perform(ai?.pending === 'ask' ? 'ai' : ai?.pending === 'apply' ? 'ai-apply' : 'ai-settings', label, task, (value, current) => {
    apply(value, current); showStatus('Asistencia IA', ai?.notice || 'Operación local completada; el envío exige tu autorización explícita');
  }, ai?.pending === 'ask', failure),
});
renderAi = createOptionalAiView(element('optional-ai-container'), ai, { canAct: () => coreAvailable && !gate.busy && aiAvailable(), busy: () => coreAvailable && gate.busy, openSettings: () => {navigate('ai');revealControl(element('optional-ai-enabled'));} });
renderAi();
// The list assistant is a second panel over the review screen: it reads the same generated
// list, keeps its own conversation and never changes the selection on its own. Its bridge
// methods are optional until the host ships them, so the panel stays hidden instead of half-working.
/**
 * The one place a review the core just returned replaces the one on screen: the same hand-off
 * whether a manual edit or an applied assistant proposal produced it. The list assistant adopts
 * the minted reviewId first, so this never turns its own conversation into another one.
 */
function applyReview(value: DetailedReview): void {
  const previous = review?.reviewId;
  // The review is published before anything reacts to the change: every listener that re-syncs
  // the screen reads this one, so it must already be the review the edit minted.
  review = value;
  if (previous !== value.reviewId) {
    // A review nobody has extended yet has no extension line to show.
    shortListResult = '';
    if (serato.source?.kind === 'review') serato.setSource(null);
    live.invalidate(); invalidateAiSource();
  }
  // S9: any edit that is not the assistant's own batch retires its «Deshacer estos cambios».
  listChat?.reviewReplaced();
  renderVariants(); renderReview();
}
const listChatApi: ListChatApi | null = (() => {
  const history = api?.aiChatHistory; const reset = api?.aiChatReset;
  const prepare = api?.prepareAiRequest; const run = api?.runAiRequest; const inspect = api?.inspectAiPayload;
  const apply = api?.aiChatApply; const undo = api?.reviewUndo;
  if (typeof history !== 'function' || typeof reset !== 'function' || typeof prepare !== 'function' || typeof run !== 'function' || typeof inspect !== 'function' || typeof apply !== 'function') return null;
  return {
    aiChatHistory: () => history(), aiChatReset: () => reset(),
    prepareAiRequest: (input) => prepare(input), runAiRequest: (input) => run(input), inspectAiPayload: (input) => inspect(input),
    aiChatApply: (input) => apply(input),
    // S9's batch undo goes through the same core command; an older host simply keeps it off.
    ...(typeof undo === 'function' ? { reviewUndo: (input: { reviewId: string }) => undo(input) } : {}),
  };
})();
listChat = listChatApi ? new ListChatController(listChatApi, {
  canAct: () => coreAvailable && !gate.busy,
  // The badge counts the proposals the reply still holds, so the bot button follows them.
  changed: () => { renderListChat(); renderBotWindow(); },
  applied: (value) => applyReview(value),
  // S6: a proposed alternative is chosen by this screen, never applied in the core.
  chooseVariant: (variant) => chooseAlternative(variant),
  perform: (label, task, apply, failure) => perform('ai-chat', label, task, (value, current) => {
    apply(value, current);
    if (!listChat?.error) showStatus('Asistente de lista', listChat?.notice || 'El asistente propone cambios y la app los aplica en tu equipo; puedes deshacerlos.');
  }, false, failure),
  // S1: the panel's own Cancelar uses the app's routing; the host decides whether the running
  // provider call can be stopped, so a turn that already left cannot be "cancelled" on paper.
  cancel: () => {
    gate.requestCancel();
    operationStatus.describe(null, 'Consulta cancelada. Los datos ya enviados no se pueden recuperar.');
    syncControls();
    void api.cancelCurrent().catch(() => showStatus('No se pudo solicitar la cancelación', 'Espera a que termine la operación antes de intentarlo de nuevo', true));
  },
}) : undefined;
/**
 * S1: the list chat is a bot button with a floating window on the review screen, not a section
 * of the AI panel. The window owns only its own visibility; the chat keeps its conversation.
 */
const botWindow = new BotWindowController({
  canAct: () => coreAvailable && !gate.busy,
  changed: () => { renderBotWindow(); if (botWindow.open) loadChatIfOpen(); },
  pending: () => listChat?.actions.length ?? 0,
});
renderBotWindow = createBotWindowView(element('bot-window-root'), botWindow, {
  mount: (container) => { if (listChat) renderListChat = createListChatView(container, listChat, { idPrefix: 'list-chat', hideHeading: true }); },
});
function invalidateAiSource(): void { aiContextKey = ''; deferredAiApply = null; ai?.invalidate(); }
/** Selected values of a carrier select: what it reports selected and what its options mark. */
function selectedPrepValues(id: string): string[] {
  const select = element<HTMLSelectElement>(`prep-${id}`);
  const values = Array.from(select.selectedOptions ?? [], (item) => item.value).filter(Boolean);
  for (const item of Array.from(select.options ?? [])) if (item.selected && item.value && !values.includes(item.value)) values.push(item.value);
  return values;
}
function prepFields(): PrepFields {
  const value = (id: string): string => element<HTMLInputElement | HTMLSelectElement>(`prep-${id}`).value;
  return { name: value('name'), count: value('count'), strategy: value('strategy'), minutes: value('minutes'), role: value('role'), genre: value('genre'), start: value('start'), end: value('end'), required: selectedPrepValues('required'), excluded: selectedPrepValues('excluded'), yearMin: value('year-min'), yearMax: value('year-max') };
}
/** The Spanish strategy name the picker shows, so the summary never prints an internal id. */
function prepStrategyLabel(name: string): string {
  const strategy = strategies.find((item) => item.name === name);
  return strategy ? localizeStrategy(strategy).label : strategyLabel(name);
}
/** S7–S9: what the form says about the opening track and the remembered name. */
function renderPrepGuidance(): void {
  const fields = prepFields();
  const opening = fields.start ? library.find((track) => track.id === fields.start) ?? null : null;
  const genreLine = element('prep-opening-genre');
  genreLine.hidden = !opening; genreLine.textContent = opening ? openingGenreLine(opening.genre) : '';
  const fit: GenreFit = opening && seededGenres?.seedId === opening.id ? genreFit(seededGenres.catalog, fields.genre) : null;
  const fitText = opening ? genreFitLine(opening.genre ?? '', fields.genre, fit) : '';
  const fitLine = element('prep-genre-fit'); fitLine.hidden = !fitText; fitLine.textContent = fitText;
  const prompt = opening && opening.id !== eraAnsweredFor ? eraPrompt(opening.year, fields.yearMin ?? '', fields.yearMax ?? '') : null;
  const era = element('prep-era-choice'); era.hidden = !prompt;
  element('prep-era-question').textContent = prompt?.question ?? '';
  element('prep-era-actions').replaceChildren(...(prompt?.choices ?? []).map((choice) => {
    const button = make('button', choice.label, 'button subtle'); button.type = 'button';
    // Like every form control, the answer waits while an operation runs or the core is gone.
    button.dataset.mutation = ''; button.disabled = gate.busy || !coreAvailable;
    button.addEventListener('click', () => {
      if (gate.busy || !coreAvailable) return;
      // Only this answer changes the period: the opening track never changes it on its own.
      eraAnsweredFor = opening?.id ?? '';
      element<HTMLInputElement>('prep-year-min').value = choice.yearMin;
      element<HTMLInputElement>('prep-year-max').value = choice.yearMax;
      element('prep-year-min').dispatchEvent(new Event('input'));
    });
    return button;
  }));
  // The question lives under «Afinar selección»: open it once so the question is seen.
  if (prompt && opening && eraOpenedFor !== opening.id) { eraOpenedFor = opening.id; (element('prep-advanced') as HTMLDetailsElement).open = true; }
  const remembered = Boolean(rememberedName) && fields.name.trim() === rememberedName;
  element('prep-name-remembered').hidden = !remembered;
  element('prep-name-remembered-text').textContent = remembered ? rememberedNameLine(rememberedName) : '';
  element('prep-name-clear').textContent = REMEMBERED_NAME_CLEAR;
}
function renderPrepProgress(): void {
  const line = element('prep-progress');
  line.hidden = !prepProgress;
  line.textContent = prepProgress ? generatingLine(PREP_VARIANT_COUNT, (Date.now() - prepProgress.started) / 1000, prepProgress.stage) : '';
}
function startPrepProgress(): void {
  stopPrepProgress();
  element('prep-generate-error').hidden = true;
  const timer = setInterval(renderPrepProgress, 1000);
  // A ticking line must never keep a headless test process alive.
  (timer as unknown as { unref?: () => void }).unref?.();
  prepProgress = { started: Date.now(), stage: null, timer };
  renderPrepProgress();
}
function stopPrepProgress(): void {
  if (prepProgress?.timer) clearInterval(prepProgress.timer);
  prepProgress = null; renderPrepProgress();
}
function showPrepFailure(error: unknown): void {
  element('prep-generate-error-text').textContent = generateFailedLine(userErrorMessage(error));
  element('prep-generate-retry').textContent = GENERATE_RETRY;
  element('prep-generate-error').hidden = false;
}
function renderPrepSummaries(): void {
  renderPrepGuidance();
  const fields=prepFields();const summaries=prepSummaries(fields, prepSettingsDirty, prepStrategyLabel);
  element('prep-count-unit').textContent=fields.minutes.trim()?'pistas como máximo':'pistas solicitadas';
  element('prep-sizing-summary').textContent=summaries.size;
  element('prep-options-summary').textContent=summaries.music;
  element('prep-tracks-summary').textContent=summaries.tracks;
  element('prep-saved-summary').textContent=summaries.saved;
}
/** A remembered choice that left the library stays visible and selected as unavailable. */
function keepMissingChoice(select: HTMLSelectElement, id: string): void {
  if (Array.from(select.options ?? []).some((item) => item.value === id)) return;
  const missing = option(id, `No disponible: ${id.slice(0, 8)}`);
  missing.disabled = true; missing.selected = true; select.append(missing);
}
/** Show the form the core accepted in the last generation, unless the user changed it. */
function restorePrepForm(form: PrepFormSnapshot): void {
  if (prepFormEdited) return;
  const scalar = (id: string, value: string | null): void => { if (value !== null) element<HTMLInputElement | HTMLSelectElement>(`prep-${id}`).value = value; };
  scalar('name', form.name);
  rememberedName = form.name?.trim() ?? '';
  scalar('count', form.targetTrackCount === null ? null : String(form.targetTrackCount));
  scalar('minutes', form.targetMinutes === null ? null : String(form.targetMinutes));
  scalar('role', form.slotRole);
  scalar('year-min', form.yearMin === undefined || form.yearMin === null ? null : String(form.yearMin));
  scalar('year-max', form.yearMax === undefined || form.yearMax === null ? null : String(form.yearMax));
  if (form.endTrackId !== null) endPicker.setSelected([form.endTrackId]);
  if (form.startTrackId !== null) trackSearch.setSelected(form.startTrackId);
  rememberedStrategy = form.strategy;
  applyRememberedStrategy();
  renderPrepSummaries(); syncAiContext();
}
/** The catalog owns the strategy options, so a remembered strategy waits for it. */
function applyRememberedStrategy(): void {
  if (rememberedStrategy === null || !catalogLoaded) return;
  element<HTMLSelectElement>('prep-strategy').value = rememberedStrategy;
  renderStrategyHint();
}
function renderSettingsSummaries(): void {
  const settings=preferences.snapshot;
  element('settings-playback-summary').textContent=settings ? `${Math.round(settings.previewVolume*100)} % · vigilancia ${settings.watchLibrary?'activada':'desactivada'}${preferencesDirty?' · cambios sin guardar':''}` : 'Volumen inicial y cambios de biblioteca';
  element('settings-cohesion-summary').textContent=profileSettings.snapshot ? `${Math.round(profileSettings.snapshot.spectralCohesion*100)} %${profileSettingsDirty?' · cambios sin guardar':''}` : 'Peso de la cohesión al seleccionar pistas';
  element('settings-ai-summary').textContent=aiDirty ? 'Cambios de IA sin guardar' : 'Proveedor, credenciales y prueba sintética';
}
// Every picker keeps the value in a hidden carrier, so its search box is the visible control.
const pickerControls: Record<string,string> = { 'prep-start': 'prep-start-search', 'prep-end': 'prep-end-search', 'prep-required': 'prep-required-search', 'prep-excluded': 'prep-excluded-search' };
function visiblePrepControl(input: HTMLElement): HTMLElement {
  for (const [carrier, search] of Object.entries(pickerControls)) if (input === element(carrier)) return element(search);
  return input;
}
function showPrepValidation(input: HTMLElement, message: string): void {
  const notice=element('prep-validation'); notice.textContent=message; notice.hidden=false;
  revealControl(visiblePrepControl(input)); showStatus('Revisa la configuración de la sesión', message, true);
}
function syncAiContext(): void {
  if (!ai) return;
  const panel = element<HTMLDetailsElement>('ai-panel');
  let surface: AiSurface | null = null; let context: AiContext = {}; let revision: unknown = libraryGeneration;
  if (route === 'library') { surface = 'library'; revision = [libraryGeneration, library.length, element<HTMLInputElement>('library-search').value, element<HTMLSelectElement>('metadata-filter').value, aiFilterRevision]; }
  else if (route === 'prep') { surface = 'prep'; revision = [libraryGeneration, prepFields()]; }
  else if (route === 'metadata') surface = 'metadata';
  else if (route === 'review' && review?.reviewId) { surface = 'review'; context = { reviewId: review.reviewId }; revision = [libraryGeneration, review.reviewId]; }
  else if (route === 'editor' && editor.draft) {
    const draftIds = editor.draft.tracks.map((track) => track.id);
    // The improvement selector is the only editor AI context the app publishes: it
    // carries the exact ordered draft and needs the bridge route that can persist a
    // bound proposal. Outside 2..80 tracks, or without that route, the surface stays
    // unavailable instead of falling back to the legacy editId-only request.
    if (editorImprovementAvailable() && draftIds.length >= 2 && draftIds.length <= 80) {
      surface = 'editor';
      context = { editId: editor.draft.editId, draftIds, includeReplacements: ai.includeReplacements === true };
      // The replacement toggle is carried by the context selector itself, which already
      // makes it part of the app-level identity. Repeating it in the local revision would
      // force a controller setContext on toggle and discard the typed instruction.
      revision = [libraryGeneration, editor.draft.editId, editor.draft.revision, editor.draft.name, draftIds];
    }
  }
  else if (route === 'live' && live?.valid && live.snapshot) { surface = 'live'; context = { sessionId: live.snapshot.sessionId, revision: live.snapshot.revision }; revision = [libraryGeneration, live.snapshot.sessionId, live.snapshot.revision]; }
  else if (route === 'playlists' && (aiSavedScope.size > 0 || playlists.length <= 200)) {
    surface = 'saved'; context = aiSavedScope.size ? { playlistIds: [...aiSavedScope] } : {};
    revision = [libraryGeneration, playlists.map((item) => [item.id, item.name, item.trackCount, item.createdAt]), [...aiSavedScope]];
  } else if (route === 'ai') { surface = 'connection'; revision = 'synthetic'; }
  panel.hidden = !aiAvailable() || !surface;
  // The chat belongs to the review screen only: it reads this generated list and speaks about
  // it from its own floating window, while every other AI function stays in this panel.
  const chatReview = Boolean(listChat) && route === 'review' && Boolean(review?.reviewId);
  botWindow.setAvailable(chatReview);
  // S6: a saved list gets the same assistant, and it never offers a plan alternative.
  listChat?.setReview(chatReview ? review?.reviewId ?? null : null, review?.variant === 'saved');
  if (chatReview) { renderListChat(); loadChatIfOpen(); }
  element('context-ai').hidden = panel.hidden || route === 'ai';
  element('ai-panel-summary').textContent = route === 'ai' ? 'Configuración y prueba de IA' : `Ayuda IA · ${titles[route]}${aiDirty ? ' · ajustes sin guardar' : ''}`;
  if (!coreAvailable) return;
  if (!surface) { if (aiContextKey) invalidateAiSource(); return; }
  const identity = JSON.stringify([surface, context, revision]);
  if (identity !== aiContextKey) { aiContextKey = identity; ai.setContext(surface, context, JSON.stringify(revision)); }
  // The editor improvement CTA mirrors the live AI settings, so load the local status once
  // when that surface is published; the CTA then explains a disabled action instead of
  // opening a panel where nothing is clickable.
  if (surface === 'editor' && !ai.snapshot && !ai.pending && !ai.dirty) void ai.load();
  renderAi();
}
function loadAiIfOpen(): boolean {
  if (!ai || !coreAvailable || gate.busy || !aiAvailable() || ai.snapshot || ai.pending || ai.dirty || element('ai-panel').hidden || !element<HTMLDetailsElement>('ai-panel').open) return false;
  void ai.load(); return true;
}
/** The bot window reads the stored conversation the first time it is opened on the review screen. */
function loadChatIfOpen(): boolean {
  if (!listChat || !coreAvailable || gate.busy || !listChat.reviewId || listChat.pending || listChat.loaded) return false;
  if (!botWindow.open) return false;
  void listChat.load(); return true;
}
function planAiApply(surface: AiSurface, data: Record<string, unknown>): () => void {
  const invalid = (): never => { throw Object.assign(new Error('Invalid local suggestion'), { code: 'invalid_ai_response' }); };
  if (surface === 'library') {
    const ids = data.trackIds; const known = new Set(library.map((track) => track.id));
    if (!Array.isArray(ids) || ids.length > 100000 || ids.some((id) => typeof id !== 'string' || !known.has(id)) || new Set(ids).size !== ids.length) return invalid();
    return () => { aiLibraryFilter = new Set(ids as string[]); aiFilterRevision++; renderLibrary(); };
  }
  if (surface === 'prep') {
    const fields = prepFields(); const scalar: Record<string, keyof PrepFields> = { name: 'name', targetTrackCount: 'count', strategy: 'strategy', targetMinutes: 'minutes', slotRole: 'role', genreFocus: 'genre', startTrackId: 'start', endTrackId: 'end' };
    for (const [key, value] of Object.entries(data)) {
      if (key === 'requiredTrackIds' || key === 'excludedTrackIds') {
        if (!Array.isArray(value) || value.some((id) => typeof id !== 'string')) return invalid();
        const field = key === 'requiredTrackIds' ? 'required' : 'excluded';
        fields[field] = [...new Set([...fields[field], ...value as string[]])];
      }
      else if (scalar[key]) {
        if (value !== null && typeof value !== 'string' && typeof value !== 'number') return invalid();
        const field = scalar[key];
        // Match the original confirmed_intent: local hard boundaries win over AI suggestions.
        if ((field === 'start' || field === 'end') && fields[field]) continue;
        (fields[field] as string) = value === null ? '' : String(value);
      }
      else return invalid();
    }
    buildPrepInput(fields, library, strategies);
    return () => {
      for (const key of ['name', 'count', 'strategy', 'minutes', 'role', 'genre', 'end'] as const) element<HTMLInputElement | HTMLSelectElement>(`prep-${key}`).value = fields[key];
      trackSearch.setSelected(fields.start);
      for (const key of ['required', 'excluded'] as const) for (const option of element<HTMLSelectElement>(`prep-${key}`).options) option.selected = fields[key].includes(option.value);
      syncTrackPickers();
      renderStrategyHint(); syncAiContext();
    };
  }
  if (surface === 'editor') {
    if (!editor.draft) return invalid();
    if (ai && ai.improvementEditor) {
      // Improvement data is local preview data, never a provider request. Verify the exact
      // draft snapshot/revision identity here, before the deferred apply, and again when
      // the app is idle. Nothing here mutates the draft or saves.
      if (data === null || typeof data !== 'object' || Array.isArray(data)) return invalid();
      if (data.editId !== undefined && data.editId !== editor.draft.editId) return invalid();
      if (data.sourceRevision !== editor.draft.revision) return invalid();
      const editId = editor.draft.editId; const revision = editor.draft.revision; const order = editor.draft.tracks.map((track) => track.id);
      return () => {
        const refuse = (): void => {
          if (ai) { ai.notice = ''; ai.error = 'La propuesta de mejora no cumple el contrato local del editor. No se aplicó ni guardó nada.'; }
          renderAi();
          showStatus('No se pudo revisar la mejora', 'La respuesta no cumple el contrato local del editor; no se aplicó ni guardó nada.', true);
        };
        try {
          const current = editor.draft;
          if (!current || current.editId !== editId || current.revision !== revision || current.tracks.length !== order.length || current.tracks.some((track, index) => track.id !== order[index])) { refuse(); return; }
          if (!editor.setImprovementPreview(data, editId)) refuse();
        } catch { refuse(); }
      };
    }
    // Legacy four-operation editor context, kept only for a legacy editId selector.
    if (typeof data.request !== 'string' || !data.request.trim() || data.request.length > 500) return invalid();
    const request = data.request; return () => editor.setRequest(request);
  }
  if (surface === 'saved') {
    const ids = data.playlistIds; const names = data.names;
    if (!['find', 'compare'].includes(String(data.action)) || !Array.isArray(ids) || ids.length > 200 || ids.some((id) => typeof id !== 'string' || !playlists.some((item) => item.id === id))
      || !Array.isArray(names) || names.length > 200 || names.some((name) => typeof name !== 'string' || name.length > 200) || typeof data.comparison !== 'string' || data.comparison.length > 8000) return invalid();
    const comparison = data.comparison;
    return () => { aiSavedSelection = { ids: [...ids] as string[], names: [...names] as string[], comparison }; renderPlaylists(); };
  }
  return invalid();
}
const renderLibraryStatus = createLibraryStatusView(element('library-status-container'), { canAct: () => coreAvailable && !gate.busy && Boolean(api?.rescanLibrary), rescan: () => scan(true) });
const renderLeftOutNotice = createLeftOutNotice(element('prep-left-out'), { canAct: () => coreAvailable && !gate.busy, openMetadata: () => navigate('metadata') });
if(['reviewDetails','reviewCompare','reviewRemove','reviewReorder'].every(key=>typeof api?.[key as keyof AppApi]==='function')){
  const generatedReview=new GeneratedReviewController(api,{
    current:()=>review,canAct:()=>coreAvailable&&!gate.busy,changed:()=>renderGeneratedReview(),
    // An edit mints a new reviewId and retires the Live/Serato context, but the plan stays: the
    // alternative cards describe the plan, and choosing one discards the edits after S4 asks.
    applied:value=>applyReview(value),
    perform:(label,task,apply,failure)=>perform('review-edit',label,task,value=>{apply(value);showStatus('Revisión local actualizada');},false,failure),
  });
  reviewEditor=generatedReview;
  renderGeneratedReview=createGeneratedReviewView(element('generated-review-container'),generatedReview,{canAct:()=>coreAvailable&&!gate.busy,isPlaying:id=>player.isPlaying(id),
    play:track=>{if(coreAvailable)void player.select(track).catch(()=>showStatus('No se puede abrir esta pista','Comprueba que siga disponible',true));}});
}
if(prepSettingsAvailable()){
  prepSettings=new PrepSettingsController(api,{
    canAct:()=>coreAvailable&&!gate.busy,
    read:()=>{const fields=prepFields();return {requiredTrackIds:fields.required,excludedTrackIds:fields.excluded,genreFocus:fields.genre};},
    restore:value=>{ensureTrackChoices();for(const [key,ids] of [['required',value.requiredTrackIds],['excluded',value.excludedTrackIds]] as const)for(const option of element<HTMLSelectElement>(`prep-${key}`).options??[])option.selected=ids.includes(option.value);syncTrackPickers();element<HTMLInputElement>('prep-genre').value=value.genreFocus;invalidatePrep();},
    remembered:form=>restorePrepForm(form),
    changed:()=>{prepSettingsDirty=prepSettings?.dirty??false;renderPrepSettings();syncDraftDirty();},saved:()=>{invalidateAiSource();invalidatePrep();},
    perform:(label,task,apply,failure)=>perform('prep-settings',label,task,value=>{apply(value);showStatus('Ajustes de preparación guardados', 'Se aplican a la próxima generación de listas.');},false,failure),
  });
  renderPrepSettings=createPrepSettingsView(element('prep-settings-container'),prepSettings,{canAct:()=>coreAvailable&&!gate.busy,genresLoaded:(catalog,seedId)=>{seededGenres={catalog,seedId};renderPrepGuidance();}});
}
const legacyCanAct=():boolean=>coreAvailable&&!gate.busy&&!editorDirty&&!preferencesDirty&&!profileSettingsDirty&&!prepSettingsDirty&&!loudnessDirty&&!aiDirty;
if(['previewLegacyImport','applyLegacyImport','discardLegacyImport'].every(key=>typeof api?.[key as keyof AppApi]==='function')){
  const legacyImport=new LegacyImportController(api,{canAct:legacyCanAct,changed:()=>renderLegacyImport(),applied:()=>freezeAfterLegacy(),
    perform:async(label,task,apply,failure)=>{const committing=label.startsWith('Importando');if(committing)player.stopIfMissing(new Set());await perform(committing?'legacy-import':'legacy-preview',label,task,value=>{apply(value);if(!restartRequired)showStatus(value.cancelled?'Importación cancelada':'Vista previa de datos actualizada','No se importa nada hasta la confirmación del sistema', false, value.cancelled ? 'cancelled' : 'done');},false,failure);},
  });
  renderLegacyImport=createLegacyImportView(element('legacy-import-container'),legacyImport,{canAct:legacyCanAct,draftBlockers,canResolveDrafts:()=>coreAvailable&&!gate.busy});renderLegacyImport();
}
if(typeof api?.queryLibrary==='function'&&typeof api?.searchPlaylists==='function')offline=new OfflineBrowseView(element('offline-library-container'),element('offline-saved-container'),api,{
  canAct:()=>coreAvailable&&!gate.busy,canDelete:()=>draftBlockers().length===0,draftBlockers,
  perform:(label,task,apply)=>perform('offline',label,task,apply),
  libraryChanged:tracks=>{offlineLibrary=tracks;visibleRevision++;renderLibrary();},savedChanged:()=>renderPlaylists(),
  deleted:id=>{playlists=playlists.filter(item=>item.id!==id);if(editor.draft?.id===id)editor.resetAfterScan();if(review?.savedPlaylistId===id){review=null;renderReview();}serato.invalidatePreview();invalidateAiSource();aiSavedSelection=null;renderPlaylists();},
  restored:playlist=>{playlists=[playlist,...playlists.filter(item=>item.id!==playlist.id)];invalidateAiSource();aiSavedSelection=null;renderPlaylists();},
});
const drawProfiles=createProfilesView(element('profiles-container'),{canAct:()=>coreAvailable&&!gate.busy&&profilesAvailable(),retry:()=>{void completeProfiles();},rescanAndComplete:()=>{rescanAndCompleteProfiles();}});
renderProfiles=()=>{drawProfiles(profilesSnapshot,profilesStale,activeKind==='profiles',profilesError,profilesProgressEta);renderContextStatus();};
renderPreferences(); renderProfileSettings(); renderLoudness(); renderProfiles(); renderLibraryStatus(libraryStatus);
function freezeAfterLegacy(reason='legacy_restart_required'):void{
  if(!restartRequired||reason==='legacy_recovery_required')coreFailure=reason==='legacy_recovery_required'?'Cierra XfinAudio y revisa el estado del perfil y sus copias antes de continuar. No se realizarán otras operaciones.':'Cierra y vuelve a abrir XfinAudio. Después, selecciona explícitamente tus carpetas musicales y vuelve a escanearlas.';
  restartRequired=true;coreAvailable=false;profileAutoPending=null;player.stopIfMissing(new Set());invalidateAiSource();editor.invalidatePreview();serato.invalidatePreview();loudness.invalidateContext();invalidatePrep();showStatus('Reinicio necesario',coreFailure,true);syncControls();
}
function draftBlockers(): DraftBlocker[] {
  const scopes: [boolean, string, string, Route, string][] = [
    [editorDirty, 'editor', 'Editor de playlist', 'editor', 'editor-name'],
    [preferencesDirty, 'preferences', 'Preferencias', 'preferences', 'preferences-volume'],
    [profileSettingsDirty, 'profile', 'Cohesión espectral', 'preferences', 'profile-settings-cohesion'],
    [prepSettingsDirty, 'prep', 'Controles de preparación', 'prep', 'prep-genre-search'],
    [loudnessDirty, 'loudness', 'Ajustes de sonoridad', 'loudness', 'loudness-target'],
    [aiDirty, 'ai', 'Ajustes de IA', 'ai', 'optional-ai-enabled'],
  ];
  return scopes.filter(([dirty]) => dirty).map(([, id, label, target, field]) => ({ id, label, resolve: () => {
    navigate(target, false);
    if (id === 'prep') element<HTMLDetailsElement>('prep-saved-controls').open = true;
    revealControl(element(field));
  } }));
}
function syncDraftDirty(): void {
  renderPrepSummaries(); renderSettingsSummaries();
  renderLegacyImport();
  renderLoudness(); offline?.sync();
  if (api?.setDraftDirty) void api.setDraftDirty(editorDirty || preferencesDirty || profileSettingsDirty || prepSettingsDirty || loudnessDirty || aiDirty).catch(() => showStatus('No se pudo proteger el cierre del borrador', 'Guarda tus cambios antes de cerrar XfinAudio', true));
}
function renderContextStatus(): void {
  const parts = [`${library.length} pistas`, `${library.filter(hasPrepMetadata).length} con metadatos completos`];
  if (libraryStatus?.changeState === 'changed') parts.push('Cambios detectados: vuelve a escanear');
  else if (libraryStatus?.changeState === 'restored') parts.push('Biblioteca cargada del perfil local · sin revalidar en esta sesión');
  if (libraryStatus?.watchState === 'unavailable') parts.push('Vigilancia no disponible: comprueba manualmente');
  else if (libraryStatus && libraryStatus.watchState !== 'active') parts.push(({starting:'Vigilancia iniciándose',disabled:'Vigilancia desactivada',paused:'Vigilancia en pausa'} as Record<string,string>)[libraryStatus.watchState]);
  if (activeKind === 'profiles') parts.push('Completando perfiles…');
  else if (profilesSnapshot?.pendingCount || profilesSnapshot?.edgeNotApplicableCount || profilesSnapshot?.unanalyzableCount) {
    const shortTracks=profileShortTracksLabel(profilesSnapshot.edgeNotApplicableCount);
    const unanalyzable=profileUnanalyzableLabel(profilesSnapshot.unanalyzableCount);
    parts.push(`Perfiles: ${profilesSnapshot.pendingCount} pendientes · ${profilesSnapshot.failedCount} fallidos${unanalyzable?` · ${unanalyzable}`:''}${shortTracks?` · ${shortTracks}`:''}`);
  }
  if (profilesError) parts.push(profilesError);
  element('context-status-copy').textContent=parts.filter(Boolean).join(' · ');
  element('context-status').hidden=!library.length&&!profilesError&&libraryStatus?.changeState!=='changed';
}
function acceptLibraryStatus(status: LibraryStatus): void {
  if (!Number.isSafeInteger(status.revision) || status.revision < 0 || (libraryStatus && status.revision <= libraryStatus.revision)) return;
  if(libraryStatus && libraryStatus.rootCount!==status.rootCount)preferenceLabelsPending=true;
  libraryStatus = status;
  if (status.changeState === 'changed' && coreAvailable) {
    profilesStale=true;profileAutoPending=null;offline?.invalidateLibrary();offline?.invalidateSaved();
    if(activeKind==='profiles'&&!gate.cancelled){gate.requestCancel();void api.cancelCurrent().catch(()=>{profilesError=userErrorMessage({code:'profiles_unavailable'});renderProfiles();});}
    libraryGeneration++;
    loudness.invalidateContext();
    invalidateAiSource();
    aiLibraryFilter = null; aiFilterRevision++; aiSavedSelection = null;
    metadataReport = null;
    editor.invalidatePreview();
    serato.invalidatePreview();
    invalidatePrep();
    renderLibrary();
    element('saved-ai-selection').hidden = true;
  }
  renderProfiles();
  renderLibraryStatus(libraryStatus);
  renderContextStatus(); refreshPreferenceLabelsIfNeeded();
}
/**
 * Ask the core once whether it recovered the list in progress. A dropped list is
 * reported with the exact notice; a plain absence says nothing at all.
 */
function loadReviewResume(): Promise<void> {
  reviewResumePending = false;
  if (!api?.reviewResume) return Promise.resolve();
  return perform('review-recovery', 'Comprobando la lista en curso…', () => api.reviewResume(), (result) => {
    recoveredReview = result.available ? result.review : null;
    if (result.dropped) showStatus('La lista en curso ya no se puede recuperar porque la biblioteca cambió', 'La biblioteca cambió desde que se guardó la lista; prepara una selección nueva.', false, 'notice');
    else operationStatus.hide();
  }, false, () => { recoveredReview = null; });
}
function loadLibraryStatus(): Promise<void> {
  return perform('library-status', 'Consultando estado de la biblioteca…', () => api.getLibraryStatus(), acceptLibraryStatus);
}
function bootstrapLibrary(): Promise<void> {
  return perform('library', 'Cargando biblioteca…', () => api.listLibrary(), (result) => {
    libraryBootError = null;
    applyLibrary(result);
    operationStatus.hide();
    renderLibraryRecovery();
  }, false, (error) => {
    libraryBootError = userErrorMessage(error);
    renderLibraryRecovery();
  });
}
function retryLibraryBootstrap(): void {
  if (!coreAvailable || gate.busy) return;
  void bootstrapLibrary();
}
function refreshPreferenceLabelsIfNeeded(): boolean {
  if(!preferenceLabelsPending||!coreAvailable||gate.busy||!preferencesAvailable()||!preferences.snapshot||preferences.pending)return false;
  preferenceLabelsPending=false;
  // The controller clears pending after perform has already attempted its idle drain.
  void preferences.refreshLibraryLabels().then(() => { refreshPreferenceLabelsIfNeeded(); });
  return true;
}
function continueIdleWork(kind: string): void {
  if (!coreAvailable || gate.busy) return;
  if (refreshPreferenceLabelsIfNeeded()) return;
  if(profileAutoPending!==null){const generation=profileAutoPending;profileAutoPending=null;if(generation===libraryGeneration&&!profilesStale){void completeProfiles();return;}}
  if (libraryBootstrapped && preferencesBootstrapPending) { preferencesBootstrapPending = false; void preferences.load(); return; }
  if (libraryBootstrapped && statusBootstrapPending) { statusBootstrapPending = false; void loadLibraryStatus(); return; }
  if(libraryBootstrapped&&profileBootstrapPending){profileBootstrapPending=false;void loadProfiles();return;}
  if(libraryBootstrapped&&prepSettingsBootstrapPending&&prepSettings&&!prepSettings.pending&&!prepSettings.dirty&&kind!=='prep-settings'){prepSettingsBootstrapPending=false;void prepSettings.load();return;}
  // The deferred Prep restore invalidates the Prep view. Ask for the stored list only after
  // every bootstrap read, so none of them can clear the offer before it is shown (S19).
  if (libraryBootstrapped && reviewResumePending) { reviewResumePending = false; void loadReviewResume(); return; }
  if(route==='preferences'&&kind!=='profile-settings'&&!profileSettingsAttempted&&profileSettingsAvailable()){profileSettingsAttempted=true;void profileSettings.load();return;}
  if (route === 'playlists' && !playlistsLoaded && kind !== 'playlists') { void loadPlaylists(); return; }
  if (route === 'metadata' && !metadataReport && kind !== 'metadata') { void loadMetadata(); return; }
  if (route === 'preferences' && kind !== 'preferences' && !preferences.snapshot && !preferences.pending && preferencesAvailable()) { void preferences.load(); return; }
  if (route === 'loudness' && kind !== 'loudness-settings' && kind !== 'loudness' && !loudness.statusFresh && !loudness.dirty && !loudness.pending && loudnessAvailable()) { void loudness.load(); return; }
  if (kind !== 'ai-settings' && kind !== 'ai' && kind !== 'ai-apply' && loadAiIfOpen()) return;
  // A chat load that lost the gate to another read starts as soon as the app is idle again.
  if (loadChatIfOpen()) return;
  if (kind.startsWith('ai')||kind==='offline') return;
  if (route === 'playlists' && kind !== 'playlists') void loadPlaylists();
}
function canStartLive(): boolean { return Boolean(review?.reviewId && review.variant !== 'saved' && review.readiness === 'ready' && !review.blockers.length); }

/**
 * A generated set has no crate name of its own: the core proposes «<style> <day>-<month>» with a
 * collision suffix, so nothing the renderer invents ever reaches Serato. A saved playlist and a
 * name the user typed keep travelling unchanged.
 */
function proposedCrateName(source: SeratoExportSource, name: string): string {
  return source.kind === 'review' ? '' : name;
}
function openSerato(source: SeratoExportSource, name: string): void {
  if (!coreAvailable || gate.busy) return;
  if (source.kind === 'saved' && editor.dirty && editor.draft?.id === source.playlistId) {
    showStatus('Tienes un borrador sin guardar', 'Guarda o descarta los cambios del editor antes de exportar esta playlist', true); navigate('editor', false); return;
  }
  serato.setSource(source, proposedCrateName(source, name)); navigate('serato', false);
}
/**
 * S2: the one source the review screen exports. An opened saved list keeps its decimal id and
 * name; a generated list keeps its review and lets the core propose the name. The one-click
 * export and the export options screen both start from this same request.
 */
function reviewSeratoRequest(): { source: SeratoExportSource; name: string } | null {
  const current = review;
  if (!current) return null;
  // The core sends the playlist id as a number; the shell only accepts the decimal string.
  if (current.savedPlaylistId) return { source: { kind: 'saved', playlistId: String(current.savedPlaylistId) }, name: current.name };
  if (current.reviewId) return { source: { kind: 'review', reviewId: current.reviewId }, name: current.name };
  return null;
}
/** The short path: one click exports from wherever the user is, or keeps the page flow on an older bridge. */
function quickExportToSerato(source: SeratoExportSource, name: string): void {
  if (!coreAvailable || gate.busy) return;
  if (source.kind === 'saved' && editor.dirty && editor.draft?.id === source.playlistId) {
    showStatus('Tienes un borrador sin guardar', 'Guarda o descarta los cambios del editor antes de exportar esta playlist', true); navigate('editor', false); return;
  }
  if (!quickExportAvailable(api)) { openSerato(source, name); return; }
  void seratoQuick.export(source, proposedCrateName(source, name));
}

function showStatus(label: string, detail = '', error = false, tone: 'done' | 'notice' | 'cancelled' = 'done'): void {
  if(restartRequired){label='Reinicio necesario';detail=coreFailure;error=true;}
  else if (!coreAvailable) {
    label = 'Servicio local desconectado';
    detail = coreFailure || 'Reinicia XfinAudio para volver a conectar con tu biblioteca';
    error = true;
  }
  if (error) { operationStatus.fail(label, detail); return; }
  // Cancellation is terminal even while the gate still drains the operation.
  if (tone === 'cancelled') { operationStatus.cancelled(label, detail); return; }
  // A message published while the job still owns the gate renames it; only the operation that
  // actually finished publishes a result, so nothing claims success before the work ends.
  if (operationStatus.phase === 'running' && !operationFinishing) { operationStatus.describe(label, detail); return; }
  if (tone === 'notice') operationStatus.notice(label, detail);
  else operationStatus.done(label, detail);
}
function canSave(): boolean {
  const current = review;
  if (!current) return false;
  // S6: a saved list is offered as a new playlist from the same form; a generated one keeps its own rule.
  return current.variant === 'saved' ? canSaveAsNew(current) : canSaveReview(current);
}
/**
 * S6: a saved list the core has edited but not stored — its `reviewId` differs from the one it
 * had when it was opened or last saved — is saved in place with «Guardar cambios en la playlist».
 */
function canSaveChanges(): boolean {
  const current = review;
  return current !== null && current.variant === 'saved' && Boolean(current.reviewId)
    && discardGuard.edited(current) && typeof api?.savePlaylistReview === 'function';
}
function syncControls(): void {
  document.querySelectorAll<HTMLButtonElement>('[data-library-sort]').forEach(button=>{button.disabled=!offline||gate.busy||!coreAvailable;});
  document.querySelectorAll<HTMLButtonElement>('[data-track-id]').forEach((button) => { button.disabled = !coreAvailable || (activeKind === 'loudness'||activeKind.startsWith('legacy')); });
  document.querySelectorAll<HTMLButtonElement>('[data-mutation]').forEach((button) => { button.disabled = gate.busy || !coreAvailable; });
  document.querySelectorAll<HTMLInputElement | HTMLSelectElement>('[data-prep-control]').forEach((control) => { control.disabled = gate.busy || !coreAvailable; });
  element<HTMLSelectElement>('prep-strategy').disabled = gate.busy || !coreAvailable || !catalogLoaded;
  element<HTMLButtonElement>('prep-name-clear').disabled = gate.busy || !coreAvailable;
  element<HTMLButtonElement>('export-library-worklist').disabled=gate.busy||!coreAvailable||!libraryWorklist||libraryStatus?.changeState==='changed';
  // Tracks the pool will skip are named before generating; two complete tracks are the hard floor.
  element<HTMLButtonElement>('generate-prep').disabled = gate.busy || !coreAvailable || !renderLeftOutNotice(library).canGenerate;
  const liveButton = element<HTMLButtonElement>('start-live');
  liveButton.disabled = gate.busy || !coreAvailable || !canStartLive();
  const liveHint = element<HTMLElement>('start-live-hint');
  if (liveHint) {
    const pendingChecks = review ? pendingReviewChecks(review) : [];
    liveHint.hidden = !liveButton.disabled;
    liveHint.textContent = !coreAvailable ? 'El motor local no está conectado.'
      : gate.busy ? 'Espera a que termine la operación actual.'
      : !review || !review.reviewId || review.variant === 'saved' ? 'Abre la guía desde una revisión activa.'
      : review.readiness === 'blocked' || review.blockers.length > 0 ? 'Resuelve los bloqueos de la selección.'
      // The gate itself is unchanged; only the hint names what is still pending.
      : pendingChecks.length ? `Resuelve estos avisos para abrir la guía: ${pendingChecks.map(check => check.label).join(', ')}.`
      : 'Resuelve los avisos de revisión para abrir la guía.';
  }
  // S2: opening the export options is a route, not an export, so it answers to the same gates.
  const reviewExportDisabled = gate.busy || !coreAvailable || !review || !(review.reviewId || review.savedPlaylistId);
  element<HTMLButtonElement>('export-review').disabled = reviewExportDisabled;
  element<HTMLButtonElement>('export-review-options').disabled = reviewExportDisabled;
  element<HTMLButtonElement>('save-playlist').disabled = gate.busy || !coreAvailable || !canSave();
  element<HTMLButtonElement>('save-review-changes').hidden = !canSaveChanges();
  element<HTMLButtonElement>('save-review-changes').disabled = gate.busy || !coreAvailable || !canSaveChanges();
  operationStatus.cancel.hidden = !gate.busy || !cancellable || !coreAvailable;
  operationStatus.cancel.disabled = gate.cancelled;
  operationStatus.cancel.textContent = gate.cancelled ? 'Cancelando…' : 'Cancelar';
  renderEditor();
  renderSerato();
  renderSeratoQuick();
  renderLive();
  renderLiveFollow();
  renderPreferences();
  renderProfileSettings();renderProfiles();renderGeneratedReview();renderPrepSettings();renderPrepGuidance();renderLegacyImport();offline?.sync();
  renderLoudness();
  syncAiContext(); renderAi();
  renderLibraryStatus(libraryStatus);
  renderPrepSummaries(); renderContextStatus(); renderSettingsSummaries();
  element('library-create').hidden = library.length === 0;
  element('resume-last-export').hidden = !serato.receipt;
  element('resume-editor').hidden = !editor.draft;
  element('resume-editor').textContent = coreAvailable ? 'Continuar edición' : 'Ver borrador';
  const offerList = recoveredReview !== null && review === null;
  resumeReview.hidden = !offerList;
  element('session-resume').hidden = !serato.receipt && !editor.draft && !offerList;
  element('prep-availability').textContent = library.length ? `${library.length} pistas en la biblioteca · ${library.filter(hasPrepMetadata).length} con metadatos completos` : 'Añade una carpeta de música para empezar';
}
function navigate(next: Route, load = true, rememberOrigin = true, preservePreviews = false): void {
  if (rememberOrigin && toolOrigins.enter(route, next)) {
    const trigger = document.activeElement as HTMLElement | null;
    if (trigger && typeof trigger.focus === 'function') toolTriggers.set(next, trigger);
  }
  route = next;
  routeRevision += 1;
  document.querySelectorAll<HTMLElement>('.page-panel').forEach((panel) => { panel.hidden = panel.id !== `page-${next}`; });
  document.querySelectorAll<HTMLButtonElement>('.nav-item').forEach((button) => {
    const selected = button.dataset.route === workflowStep(next);
    button.classList.toggle('active', selected);
    if (selected) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
  });
  const back = element<HTMLButtonElement>('tool-back');
  back.hidden = !['metadata','loudness','serato','editor','ai','preferences','live'].includes(next);
  back.textContent = `← Volver a ${titles[toolOrigins.back(next) as Route]}`;
  element('page-title').textContent = titles[next];
  document.title = `XfinAudio · ${titles[next]}`;
  // S5: the polling belongs to the Live screen, so entering starts it and any other route
  // stops it instead of leaving a request running behind another screen.
  if (next === 'live') liveFollow.start(); else liveFollow.stop();
  if (!preservePreviews) editor.invalidatePreview();
  if(next==='prep')ensureTrackChoices();
  // The core's single job worker cannot refresh a screen while an exclusive task owns
  // the gate; every deferred read is reported instead of silently doing nothing.
  const deferredReads: Route[] = [];
  const readyToRead = (): boolean => { if (gate.busy) { deferredReads.push(next); return false; } return true; };
  if(next==='prep'&&load&&prepSettings&&!prepSettings.snapshot&&!prepSettings.pending&&!prepSettings.dirty&&readyToRead()){prepSettingsBootstrapPending=false;void prepSettings.load();}
  if (next === 'ai') element<HTMLDetailsElement>('ai-panel').open = true;
  syncAiContext();
  if (next === 'preferences' && load && !preferences.snapshot && preferencesAvailable() && readyToRead()) void preferences.load();
  if(next==='preferences'&&load&&!profileSettings.snapshot&&profileSettingsAvailable()&&readyToRead()){profileSettingsAttempted=true;void profileSettings.load();}
  if (next === 'loudness' && load && !loudness.statusFresh && !loudness.dirty && loudnessAvailable() && readyToRead()) void loudness.load();
  if (next === 'metadata' && load && !metadataReport && readyToRead()) void loadMetadata();
  if (next === 'playlists' && load && readyToRead()) void loadPlaylists();
  if (load) loadAiIfOpen();
  if (load) loadChatIfOpen();
  if (deferredReads.length) explainDeferredRead(deferredReads[0]);
}
/** An exclusive task owns the core, so a read-only screen cannot refresh yet. Keep naming
 *  the running task and say why the navigation looked inert; nothing is retried later. */
function explainDeferredRead(next: Route): void {
  const label = element('operation-label').textContent.trim() || 'Operación en curso';
  showStatus(label, `La pantalla «${titles[next]}» se actualizará cuando termine la operación en curso. Los datos ya cargados siguen disponibles; los controles que modifican datos permanecen desactivados mientras tanto.`);
}
/** T5: the 0-based rows the core reported as repeats, each with the editor's «Reemplazar». */
interface RepeatedRows { rows: Set<number>; replace: ((track: Track) => void) | null; protectedIds: Set<string>; }
function repeatedRows(value: ReviewResult): RepeatedRows | null {
  const rows = new Set((value.duplicateGroups ?? []).flatMap(group => group.positions.map(position => position - 1)));
  if (!rows.size) return null;
  const editor = reviewEditor;
  const replace = editor?.canListCandidates && editor.editable ? (track: Track) => { if (coreAvailable && !gate.busy && !editor.pending) void editor.candidates(track.id); } : null;
  return { rows, replace, protectedIds: new Set((value as Partial<DetailedReview>).protectedTrackIds ?? []) };
}
/** `transitions` is the per-transition score of a review; without it (a core that sends none) the table is unchanged. */
function renderTable(target: string, tracks: Track[], transitions: number[] | null = null, repeated: RepeatedRows | null = null): void {
  const isLibrary=target==='library-table';
  const table = make('table','',isLibrary?'library-grid':'');
  table.setAttribute('aria-label', target === 'library-table' ? 'Pistas de la biblioteca' : 'Pistas de la selección');
  const head = make('thead');
  const headers = make('tr');
  const reviewTitles=['#','PISTA / ARTISTA','AÑO','BPM','TONALIDAD','ENERGÍA','DURACIÓN',...(transitions?['MEZCLA']:[]),'ESCUCHAR'];
  const columns:readonly (readonly string[])[]=isLibrary?[['','#'],...LIBRARY_COLUMNS,['','ESCUCHAR']]:reviewTitles.map(title=>['',title]);
  for(const [field,title] of columns){
    const th=make('th');th.scope='col';
    if(field){
      const state=offline?.librarySort;const active=state?.field===field;const descending=active&&state?.descending;
      th.setAttribute('aria-sort',active?(descending?'descending':'ascending'):'none');
      const button=make('button',title.toLocaleUpperCase('es')+(active?(descending?' ↓':' ↑'):''),'column-sort');button.type='button';button.id='library-sort-'+field;button.dataset.librarySort=field;
      button.disabled=!offline||!coreAvailable||gate.busy;button.setAttribute('aria-label',`Ordenar por ${title}, ${active&&!descending?'descendente':'ascendente'}`);
      button.addEventListener('click',()=>{if(coreAvailable&&!gate.busy)void offline?.sortLibrary(field);});th.append(button);
    }else th.textContent=title;
    headers.append(th);
  }
  head.append(headers);
  const body = make('tbody');
  tracks.forEach((track, index) => {
    const row = make('tr');
    row.append(make('td', String(index + 1).padStart(2, '0'), 'track-index'));
    const name = make('td', '', 'track-name');
    name.append(make('strong', track.title || 'Sin título'));
    if (repeated?.rows.has(index)) name.append(make('span', 'Repetida', 'track-badge repeated'));
    if(isLibrary)row.append(name,make('td',track.artist||'No disponible'),make('td',track.genre||'No disponible'));
    else {name.append(make('span',track.artist||'Artista desconocido'));row.append(name,make('td',formatYear(track.year),'numeric muted track-year'));}
    row.append(make('td', bpmText(track), 'numeric'));
    const key = make('td');
    key.append(make('span', track.key || '—', track.key ? 'key-pill' : 'muted'));
    const doubt = keyDoubtMarker(track);
    if (doubt) key.append(doubt);
    row.append(key);
    const energy = make('td');
    energy.append(make('span', track.energy === null ? '—' : String(track.energy), 'energy-value'));
    row.append(energy, make('td', formatDuration(track.duration), 'numeric muted'));
    if(isLibrary)row.append(make('td',formatAudioFormat(track)),make('td',formatBitrate(track),'numeric'));
    if(transitions){
      const next = index < tracks.length - 1 ? transitions[index] : undefined;
      const quality = typeof next === 'number' ? transitionQuality(next) : null;
      row.append(make('td', quality?.text ?? '—', quality ? `transition-quality ${quality.tone}` : 'transition-quality muted'));
    }
    const action = make('td');
    const button = make('button', player.isPlaying(track.id) ? 'Ⅱ' : '▶', 'track-play');
    button.type = 'button';
    button.dataset.trackId = track.id;
    button.dataset.trackTitle = track.title;
    button.setAttribute('aria-label', `Escuchar ${track.title}`);
    button.addEventListener('click', () => { if (coreAvailable && activeKind !== 'loudness'&&!activeKind.startsWith('legacy')) void player.select(track).catch(() => showStatus('No se puede abrir esta pista', 'Su identificador no es válido', true)); });
    action.append(button);
    if (repeated?.rows.has(index) && repeated.replace && !repeated.protectedIds.has(track.id)) {
      const replace = repeated.replace;
      const swap = make('button', 'Reemplazar', 'button subtle track-replace');
      swap.type = 'button'; swap.id = `review-replace-${index}`; swap.dataset.mutation = '';
      swap.disabled = !coreAvailable || gate.busy || Boolean(reviewEditor?.pending);
      swap.setAttribute('aria-label', `Reemplazar ${track.title}`);
      swap.addEventListener('click', () => replace(track));
      action.append(swap);
    }
    row.append(action);
    body.append(row);
  });
  table.append(head, body);
  element(target).replaceChildren(table);
}
function renderLibraryRecovery(): void {
  element('library-recovery').hidden = libraryBootError === null;
  element('library-recovery-message').textContent = libraryBootError ?? '';
}
function renderLibrary(): void {
  renderLibraryRecovery();
  const complete = library.filter(hasPrepMetadata).length;
  for (const id of ['library-total', 'nav-library-count']) element(id).textContent = String(library.length);
  element('library-ready').textContent = String(complete);
  element('library-incomplete').textContent = String(library.length - complete);
  const browsed=offlineLibrary??library;
  const visible = filterTracks(aiLibraryFilter ? browsed.filter((track) => aiLibraryFilter!.has(track.id)) : browsed, element<HTMLInputElement>('library-search').value, element<HTMLSelectElement>('metadata-filter').value as MetadataFilter);
  const windowKey = JSON.stringify([element<HTMLInputElement>('library-search').value, element<HTMLSelectElement>('metadata-filter').value, aiFilterRevision, libraryRevision, visibleRevision, offline?.librarySort.field ?? '', offline?.librarySort.descending ?? false]);
  if (windowKey !== libraryWindowKey) { libraryWindowKey = windowKey; libraryVisibleLimit = LIBRARY_WINDOW; }
  const displayed = visible.slice(0, libraryVisibleLimit);
  const windowed = visible.length > displayed.length;
  const metadataFilter=element<HTMLSelectElement>('metadata-filter').value;
  libraryWorklist=['ready','incomplete'].includes(metadataFilter)&&visible.length>0&&visible.length<=500?{kind:'metadata',status:metadataFilter==='ready'?'complete':'incomplete',missingField:null,trackIds:visible.map(track=>track.id)}:null;
  renderTable('library-table', displayed);
  element('library-table').hidden = library.length === 0;
  element('library-empty').hidden = library.length > 0;
  element('library-no-results').hidden = library.length === 0 || visible.length > 0;
  element('ai-library-filter').hidden = aiLibraryFilter === null;
  element('ai-library-filter-notice').textContent = aiLibraryFilter ? `Filtro local de IA: ${aiLibraryFilter.size} coincidencias. La biblioteca completa sigue disponible para preparar sesiones.` : '';
  element('library-visible-count').textContent = `${visible.length} ${visible.length === 1 ? 'pista' : 'pistas'}`;
  element('library-window').hidden = !windowed;
  element('library-show-more').hidden = !windowed;
  element<HTMLButtonElement>('library-show-more').disabled = false;
  element('library-window-note').hidden = !windowed;
  element('library-window-note').textContent = windowed ? `Mostrando ${displayed.length} de ${visible.length} pistas. La búsqueda y el orden siguen aplicando a toda la biblioteca.` : '';
  syncControls();
}
function applyLibrary(result: LibraryResult): void {
  const controlsDirty=prepSettings?.dirty??false;prepSettings?.libraryChanged();if(prepSettings&&!controlsDirty)prepSettingsBootstrapPending=true;
  library = result.tracks;
  trackSearch.setLibrary(library);
  for (const picker of trackPickers) picker.setLibrary(library);
  libraryRevision++; visibleRevision++;
  offline?.invalidateLibrary();offline?.invalidateSaved();
  aiLibraryFilter = null; aiFilterRevision++;
  metadataReport = null;
  player.stopIfMissing(new Set(library.map((track) => track.id)));
  if (route === 'prep') ensureTrackChoices();
  renderLibrary();
}
function option(value: string, label: string): HTMLOptionElement {
  const node = make('option', label); node.value = value; return node;
}
function renderTrackChoices(): void {
  for (const id of ['end', 'required', 'excluded']) {
    const select = element<HTMLSelectElement>(`prep-${id}`);
    const selected=new Set(selectedPrepValues(id));const scalar=id==='end';if(scalar&&select.value)selected.add(select.value);
    select.replaceChildren();
    if(scalar)select.append(option('', 'Sin preferencia'));
    for(const track of library){const item=option(track.id,`${track.title||'Sin título'} · ${track.artist||'Artista desconocido'}`);item.selected=selected.has(track.id);select.append(item);}
    const missing=[...selected].filter(value=>!library.some(track=>track.id===value));
    // The closing select keeps a remembered track that left the library, like the
    // locked lists keep their missing choices while their explicit controls are dirty.
    if(scalar)for(const value of missing)keepMissingChoice(select,value);
    else if(prepSettingsDirty)for(const value of missing)keepMissingChoice(select,value);
    if(scalar)select.value=[...selected].find(value=>library.some(track=>track.id===value))??[...selected][0]??'';
  }
}
/** Full Prep option lists are built lazily; a large library must not pay for them at boot. */
function ensureTrackChoices(): void {
  trackSearch.sync();
  syncTrackPickers();
  if (renderedTrackChoicesRevision === libraryRevision) return;
  renderTrackChoices();
  renderedTrackChoicesRevision = libraryRevision;
}
function renderStrategyHint(): void {
  const strategy = strategies.find((item) => item.name === element<HTMLSelectElement>('prep-strategy').value);
  element('strategy-hint').textContent = strategy ? `${localizeStrategy(strategy).description}${strategy.requiresVibeMetadata ? ' Requiere metadatos de ambiente existentes; los datos ausentes no se inventan.' : ''}` : 'Sin preferencia: se conserva la estrategia predeterminada del motor.';
}
async function loadCatalog(): Promise<void> {
  element('catalog-retry').hidden = true;
  element('strategy-hint').textContent = 'Cargando estrategias del motor local…';
  syncControls();
  try {
    if (!api.getPrepCatalog) throw new Error('Catálogo no disponible');
    const result = await api.getPrepCatalog();
    if (!coreAvailable) return;
    strategies = result.strategies;
    catalogLoaded = true;
    element<HTMLSelectElement>('prep-strategy').replaceChildren(option('', 'Predeterminada del motor'), ...strategies.map((strategy) => option(strategy.name, localizeStrategy(strategy).label)));
    renderStrategyHint();
  } catch {
    if (coreAvailable) {
      element('strategy-hint').textContent = 'No se pudo cargar el catálogo. Puedes usar la estrategia predeterminada o volver a intentar.';
      element('catalog-retry').hidden = false;
    }
  }
  applyRememberedStrategy();
  syncControls();
}
function invalidatePrep(options: { preserveLive?: boolean } = {}): void {
  if (!options.preserveLive) live.invalidate();
  if (serato.source?.kind === 'review') serato.setSource(null);
  prepPlan = null;
  review = null;
  recoveredReview = null;
  generationGenre = '';
  shortListResult = '';
  discardGuard.reset(null);
  renderVariants();
  renderReview();
}
/**
 * The one alternative choice of the screen: the comparison cards and the short-list notice both
 * come here, so the discard question and the plan check are never written twice.
 */
async function chooseAlternative(name: PrepVariant, from = ''): Promise<boolean> {
  const plan = prepPlan;
  // A card drawn for an older plan changes nothing: the author of the click says which plan it
  // spoke about, and the assistant passes none because it always speaks about the current one.
  if (!plan || (from !== '' && from !== plan.id)) return false;
  if (!plan.variants.some((item) => item.name === name)) return false;
  if (discardGuard.edited(review) && !(await discardPrompt.ask())) return false;
  if (gate.busy || !coreAvailable || prepPlan !== plan) return false;
  if (serato.source?.kind === 'review') serato.setSource(null);
  live.invalidate();
  review = null;
  discardGuard.reset(null);
  shortListResult = '';
  renderReview();
  await perform('select', 'Abriendo la alternativa para revisión…', () => api.selectPrepVariant({ planId: plan.id, variant: name }), (result, currentRoute) => {
    if (prepPlan !== plan) return;
    review = result;
    discardGuard.reset(result.reviewId);
    renderVariants();
    renderReview();
    showStatus('Alternativa preparada para revisar', 'Comprueba las pistas, los avisos y el estado antes de guardar');
    if (currentRoute) navigate('review', false);
  }, true);
  return review !== null;
}
/**
 * S3's notice: a list that came out shorter than requested says so with the fixes it has.
 * The copy is fixed in `short-list-notice.ts`; here the screen only runs those fixes.
 */
function renderShortListNotice(notices: HTMLElement, shortList: ShortListFact): void {
  const section = make('section', '', 'review-notice review-short-list');
  section.id = 'review-short-list';
  section.append(make('strong', shortListTitle(shortList)));
  if (generationGenre) section.append(make('p', shortListGenre(generationGenre)));
  const actions = make('div', '', 'editor-actions');
  const extend = make('button', extendLabel(shortList.requested), 'button primary');
  extend.type = 'button'; extend.id = 'short-list-extend'; extend.dataset.mutation = '';
  extend.disabled = gate.busy || !coreAvailable;
  extend.addEventListener('click', () => { if (!extend.disabled) void extendShortList(shortList.requested); });
  actions.append(extend);
  // Another alternative with more tracks than this list is one click away, through the same
  // choice the comparison panel offers; K is the largest of them.
  const planId = prepPlan?.id ?? '';
  const alternative = largerAlternative(prepPlan?.variants, review?.variant ?? '', review?.tracks.length ?? 0);
  if (alternative) {
    const pick = make('button', alternativeLabel(alternative.trackCount), 'button subtle');
    pick.type = 'button'; pick.id = 'short-list-alternative'; pick.dataset.mutation = '';
    pick.disabled = gate.busy || !coreAvailable;
    pick.addEventListener('click', () => { if (!pick.disabled) void chooseAlternative(alternative.variant, planId); });
    actions.append(pick);
  }
  if (generationGenre) {
    const withoutGenre = make('button', SHORT_LIST_WITHOUT_GENRE, 'button subtle');
    withoutGenre.type = 'button'; withoutGenre.id = 'short-list-without-genre'; withoutGenre.dataset.mutation = '';
    withoutGenre.disabled = gate.busy || !coreAvailable;
    withoutGenre.addEventListener('click', () => { if (!withoutGenre.disabled) generateWithoutGenre(); });
    actions.append(withoutGenre);
  }
  section.append(actions);
  notices.append(section);
}
/** S2's action, applied like any other review edit: the list it answers replaces the one on screen. */
async function extendShortList(target: number): Promise<void> {
  const current = review; const extend = api?.reviewExtend;
  if (!current?.reviewId || typeof extend !== 'function' || gate.busy || !coreAvailable) return;
  const reviewId = current.reviewId;
  shortListResult = ''; renderReview();
  await perform('review-extend', 'Ampliando la lista…', () => extend({ reviewId, targetTrackCount: target }), (value) => {
    applyReview(value);
    shortListResult = value.extended ? extendedLine(value.extended) : '';
    renderReview();
    showStatus('Lista ampliada', value.extended ? `${value.extended.added} pistas nuevas` : '');
  }, false, (error) => {
    // Nothing left to add is an answer the notice shows, not a failed operation.
    if (errorCode(error) === 'no_candidates') { shortListResult = SHORT_LIST_NO_CANDIDATES; renderReview(); }
  });
}
/** «Generar sin género» clears the prep genre and generates again through the same form submit. */
function generateWithoutGenre(): void {
  if (gate.busy || !coreAvailable) return;
  const genre = element<HTMLInputElement>('prep-genre');
  genre.value = '';
  // The picker mirrors this hidden carrier through the listeners the form already has, so its
  // label, the draft flag and the summaries follow without a second copy of that logic.
  genre.dispatchEvent(new Event('input'));
  genre.dispatchEvent(new Event('change'));
  element('prep-form').dispatchEvent(new Event('submit', { cancelable: true }));
}
function renderVariants(): void {
  const container = element('prep-variants');
  container.replaceChildren();
  element('variant-comparison').hidden = prepPlan === null;
  if (!prepPlan) return;
  const plan = prepPlan;
  for (const variant of plan.variants) {
    const card = make('article', '', 'surface prep-variant');
    const readiness = make('span', readinessNames[variant.readiness], `readiness-pill ${variant.readiness}`);
    const descriptions:Record<PrepVariant,string>={safe:'Prioriza la cercanía al género solicitado y los límites de preparación.',balanced:'Equilibra la intención de la sesión con conexiones entre géneros etiquetados.',adventurous:'Explora conexiones más amplias conservando las comprobaciones de preparación.'};
    card.append(make('h3', variantNames[variant.name]), make('p', descriptions[variant.name]), readiness);
    const original=make('details');original.append(make('summary','Descripción del motor'),make('p',localizeReviewNotice(variant.description)));card.append(original);
    // T10: «avisos» adds the readiness checks that need review. Each variant summary publishes its own
    // readinessReviewCount; an older core sends none, so the reviewed variant borrows its review's checks
    // together with its transitions, so «Avisos de transición» is counted the way the headline counts it.
    const ownChecks = (variant as { readinessChecks?: unknown }).readinessChecks;
    const borrowed = ownChecks === undefined && review?.variant === variant.name ? review as { readinessChecks?: unknown; transitions?: unknown } : undefined;
    const checks = ownChecks ?? borrowed?.readinessChecks;
    card.append(make('p', `${variant.trackCount} pistas · ${reviewNoticeCount({ warnings: variant.warnings, readinessChecks: checks, transitions: borrowed?.transitions, readinessReviewCount: variant.readinessReviewCount })} avisos · ${variant.blockers.length} bloqueos`));
    card.append(make('p', `Puntuación del motor: ${Number.isFinite(variant.qualityScore) ? variant.qualityScore.toLocaleString('es', { maximumFractionDigits: 2 }) : '—'}`, 'field-hint'));
    const button = make('button', review?.variant === variant.name ? 'Volver a revisar' : 'Revisar alternativa', 'button subtle full-width');
    button.type = 'button'; button.dataset.mutation = ''; button.dataset.variant = variant.name;
    button.setAttribute('aria-label', `Revisar alternativa ${variantNames[variant.name].toLocaleLowerCase('es')}`);
    button.setAttribute('aria-pressed', String(review?.variant === variant.name));
    button.addEventListener('click', () => { void chooseAlternative(variant.name, plan.id); });
    card.append(button);
    container.append(card);
  }
  syncControls();
}
function renderReview(): void {
  element('review-empty').hidden = review !== null;
  element('review-content').hidden = review === null;
  if (!review) { renderGeneratedReview();syncControls(); return; }
  element('review-name').textContent = review.name || 'Selección equilibrada';
  element('review-track-count').textContent = `${review.tracks.length} pistas · ${formatDuration(review.tracks.reduce((total, track) => total + (track.duration ?? 0), 0))}`;
  element('review-variant').textContent = review.variant === 'saved' ? 'PLAYLIST GUARDADA' : `SELECCIÓN ${variantNames[review.variant].toLocaleUpperCase('es')}`;
  const readiness = element('review-readiness');
  readiness.textContent = readinessNames[review.readiness];
  readiness.className = `readiness-pill ${review.readiness}`;
  const notices = element('review-alerts');
  notices.replaceChildren();
  // S3: the notice fixes the short list through the S2 action. Without that contract the review
  // keeps the translated warning it always showed instead of a button that cannot work, and a
  // saved list is never offered it: the list it came from is already what it is.
  const shortList = typeof api?.reviewExtend === 'function' && review.variant !== 'saved' ? shortListOf(review.warnings) : null;
  for (const [messages, category] of [[review.blockers, 'blocker'], [review.warnings, 'warning']] as const) {
    // The notice carries the shortfall, so its generic translated line is not shown twice.
    const lines = category === 'warning' && shortList ? messages.filter((message) => !isShortListWarning(message)) : messages;
    if (!lines.length) continue;
    const notice = make('section', '', `review-notice ${category}`);
    notice.append(make('strong', category === 'blocker' ? 'Antes de guardar' : 'Ten en cuenta'));
    const list = make('ul');
    for (const message of lines) {
      // S11: the spectral line reads as plain Spanish; its raw colour codes wait under «más detalle».
      const spectral = spectralNotice(message);
      if (!spectral) { list.append(make('li', localizeReviewNotice(message))); continue; }
      const item = make('li'); const detail = make('details');
      detail.append(make('summary', 'más detalle'), make('p', spectral.detail));
      item.append(make('span', spectral.plain), detail); list.append(item);
    }
    notice.append(list);
    notices.append(notice);
  }
  if (shortList) renderShortListNotice(notices, shortList);
  // The answer of the last extension stays visible even when the list is no longer short.
  if (shortListResult) {
    const result = make('p', shortListResult, 'review-notice');
    result.id = 'review-short-list-result';
    result.setAttribute('role', 'status');
    notices.append(result);
  }
  // One line per readiness check that is not ready, each with the fix the user can apply.
  const pending = pendingReviewChecks(review);
  if (pending.length) {
    const section = make('section', '', 'review-notice review-fixes');
    section.id = 'review-fixes';
    section.append(make('strong', 'Qué revisar'));
    const list = make('ul');
    for (const check of pending) {
      const item = make('li');
      item.append(make('span', localizeReviewNotice(check.detail)));
      if (check.fix) item.append(make('p', check.fix, 'field-hint'));
      if (check.action === 'duplicates' && reviewEditor?.canResolveDuplicates && reviewEditor.editable) {
        const editor = reviewEditor;
        const resolve = make('button', 'Resolver repetidos', 'button subtle');
        resolve.type = 'button'; resolve.id = 'review-fixes-duplicates'; resolve.dataset.mutation = '';
        resolve.addEventListener('click', () => { if (coreAvailable && !gate.busy && !editor.pending) void editor.resolveDuplicates(); });
        item.append(resolve);
      }
      if (check.action === 'metadata') {
        const open = make('button', 'Completar metadatos', 'button subtle');
        open.type = 'button'; open.id = 'review-fixes-metadata';
        open.addEventListener('click', () => { if (coreAvailable && !gate.busy) navigate('metadata', false); });
        item.append(open);
      }
      list.append(item);
    }
    section.append(list);
    notices.append(section);
  }
  renderTable('review-table', review.tracks, transitionScoresOf(review), repeatedRows(review));
  element<HTMLInputElement>('save-name').value = review.name || 'Mi sesión';
  // S6: the same form stores a saved list as a new playlist of its own.
  const saved = review.variant === 'saved';
  element('review-save-summary').textContent = saved ? 'Guardar como playlist nueva' : 'Guardar esta lista en el equipo';
  element<HTMLButtonElement>('save-playlist').textContent = saved ? 'Guardar como playlist nueva' : 'Guardar playlist';
  element('save-form').hidden = review.canSave === false || (saved && !canSave());
  element('save-hint').textContent = review.blockers.length ? 'Resuelve los bloqueos antes de guardar esta selección' : 'Escucha y revisa los avisos; después guarda tu selección';
  syncControls();
}

function renderPlaylistActions(card: HTMLElement, playlist: PlaylistSummary): void {
  const actions = make('div', '', 'playlist-actions');
  const renameForm = make('form', '', 'playlist-rename'); renameForm.id = `playlist-rename-${playlist.id}`; renameForm.hidden = true;
  const label = make('label', 'Nuevo nombre'); label.setAttribute('for', `playlist-name-${playlist.id}`);
  const input = make('input'); input.id = `playlist-name-${playlist.id}`; input.value = playlist.name; input.maxLength = 200; input.required = true;
  const save = make('button', 'Guardar nombre', 'button primary'); save.type = 'submit'; save.dataset.mutation = '';
  const cancel = make('button', 'Cancelar', 'button subtle'); cancel.type = 'button'; cancel.addEventListener('click', () => { renameForm.hidden = true; });
  renameForm.append(label, input, save, cancel);
  renameForm.addEventListener('submit', (event) => {
    event.preventDefault();
    if (gate.busy || !coreAvailable) return;
    const name = input.value.trim();
    if (!name || name.length > 200) { showStatus('Revisa el nombre', 'Usa entre 1 y 200 caracteres', true); return; }
    void perform('playlists', 'Renombrando playlist…', () => api.renamePlaylist({ playlistId: playlist.id, name }), (result) => {
      playlists = playlists.map((item) => item.id === result.id ? result : item);offline?.invalidateSaved();
      renderPlaylists(); showStatus('Playlist renombrada', result.name);
    });
  });
  for (const [caption, action] of [
    ['Exportar a Serato', () => { quickExportToSerato({ kind: 'saved', playlistId: playlist.id }, playlist.name); }],
    // S2: the options screen is one click away, with the same source the quick export would send.
    ['Opciones de exportación', () => { openSerato({ kind: 'saved', playlistId: String(playlist.id) }, playlist.name); }],
    ['Editar', () => { void editor.open(playlist.id); }],
    ['Renombrar', () => {
      if (editor.draft?.id === playlist.id) { void editor.open(playlist.id).then(() => element<HTMLInputElement>('editor-name').focus()); return; }
      renameForm.hidden = !renameForm.hidden; if (!renameForm.hidden) input.focus();
    }],
    ['Duplicar', () => { void perform('playlists', 'Duplicando playlist guardada…', () => api.duplicatePlaylist({ playlistId: playlist.id }), (result) => {
      playlists = [result, ...playlists.filter((item) => item.id !== result.id)]; offline?.invalidateSaved();renderPlaylists(); showStatus('Playlist duplicada', result.name);
    }); }],
  ] as const) {
    const control = make('button', caption, 'button subtle'); control.type = 'button'; control.dataset.mutation = '';
    control.setAttribute('aria-label', `${caption}: ${playlist.name}`);
    control.addEventListener('click', () => { if (!gate.busy && coreAvailable) action(); }); actions.append(control);
  }
  card.append(actions, renameForm);
}

function renderPlaylists(): void {
  for (const id of aiSavedScope) if (!playlists.some((item) => item.id === id)) aiSavedScope.delete(id);
  const suggestion = element('saved-ai-selection'); suggestion.replaceChildren(); suggestion.hidden = !aiSavedSelection;
  if (aiSavedSelection) { suggestion.append(make('h3', 'Selección local sugerida por IA'), make('p', aiSavedSelection.comparison)); const names = make('ul'); for (const name of aiSavedSelection.names) names.append(make('li', name)); suggestion.append(names); }
  offline?.beginPlaylistRender(playlists);
  const container = element('playlists-list');
  container.replaceChildren();
  element('playlists-empty').hidden = playlists.length > 0;
  for (const playlist of playlists) {
    if(offline&&!offline.matches(playlist.id))continue;
    const card = make('article', '', 'surface playlist-card');
    if (aiAvailable()) {
      const scope = make('input'); scope.type = 'checkbox'; scope.checked = aiSavedScope.has(playlist.id); scope.id = `ai-saved-scope-${playlist.id}`; scope.disabled = gate.busy || !coreAvailable;
      const label = make('label', 'Incluir en la consulta de IA'); label.setAttribute('for', scope.id);
      scope.addEventListener('change', () => { if (gate.busy || !coreAvailable) return; if (scope.checked && aiSavedScope.size >= 200) { scope.checked = false; showStatus('Consulta de IA demasiado grande', 'Selecciona como máximo 200 playlists', true); return; } if (scope.checked) aiSavedScope.add(playlist.id); else aiSavedScope.delete(playlist.id); syncAiContext(); });
      card.append(scope, label);
    }
    if (aiSavedSelection?.ids.includes(playlist.id)) card.append(make('p', 'Incluida en la propuesta local de IA', 'review-notice'));
    card.append(make('div', '♫', 'playlist-art'), make('span', 'PLAYLIST LOCAL', 'eyebrow'), make('h3', playlist.name));
    const date = new Date(playlist.createdAt);
    card.append(make('p', `${playlist.trackCount} pistas${Number.isNaN(date.getTime()) ? '' : ` · ${date.toLocaleDateString('es', { day: 'numeric', month: 'short' })}`}`));
    const button = make('button', 'Abrir playlist →', 'button subtle');
    button.dataset.mutation = '';
    button.addEventListener('click', () => {
      unlessEditsWouldBeLost(() => {
        if (gate.busy || !coreAvailable) return;
        invalidatePrep();
        void perform('open', 'Abriendo playlist…', () => api.openPlaylist({ playlistId: playlist.id }), (result, currentRoute) => {
          review = result;
          discardGuard.reset(result.reviewId);
          renderReview();
          showStatus('Playlist abierta', result.name);
          if (currentRoute) navigate('review', false);
        });
      });
    });
    card.append(button);
    renderPlaylistActions(card, playlist);offline?.addPlaylistActions(card,playlist);
    container.append(card);
  }
  syncControls();
}
async function perform<T>(kind: string, label: string, task: () => Promise<T>, apply: (value: T, currentRoute: boolean) => void, canCancel = false, failure?: (error: unknown) => void): Promise<void> {
  if (!coreAvailable) return;
  const token = gate.begin(routeRevision);
  if (!token) return;
  const sourceGeneration = libraryGeneration;
  activeKind = kind;
  activeJobId = '';
  cancellable = canCancel;
  operationStatus.start(label, operationTrigger, stepsOf(kind));
  operationTrigger = null;
  syncControls();
  try {
    const result = await task();
    // No new operation can start before this token finishes. Cancellation must not discard a write receipt.
    const terminalLegacy=kind==='legacy-import'&&activeKind==='legacy-import'&&gate.busy;
    const terminalProfiles=kind==='profiles'&&activeKind==='profiles'&&gate.busy;
    const terminalLoudness = kind === 'loudness' && activeKind === 'loudness' && gate.busy;
    if ((gate.isCurrent(token) || terminalLoudness || terminalProfiles || terminalLegacy) && (coreAvailable || kind === 'serato' || kind === 'serato-quick' || terminalLoudness || terminalLegacy)) {
      if (sourceGeneration !== libraryGeneration && ['prep', 'select', 'open', 'metadata','profiles'].includes(kind)) showStatus('La biblioteca cambió', 'Vuelve a escanear antes de preparar una nueva selección');
      else {
        // The operation ended: its own result replaces the running line instead of renaming it.
        operationFinishing = true;
        try { apply(result, token.routeRevision === routeRevision); } finally { operationFinishing = false; }
      }
    }
  } catch (error) {
    const code=errorCode(error);if(code==='legacy_restart_required'||code==='legacy_recovery_required')freezeAfterLegacy(code);
    if (kind === 'scan' || kind === 'profiles') jobSteps = null;
    if (!gate.cancelled || kind === 'loudness' || kind === 'profiles') {
      failure?.(error);
      console.error('Local operation failed', error);
      showStatus('No se pudo completar la operación', userErrorMessage(error), true);
    }
  } finally {
    if (gate.cancelled) {
      if (kind === 'scan' || kind === 'profiles') jobSteps = null;
      if (kind === 'scan') {
        try { applyLibrary(await api.listLibrary()); }
        catch { showStatus('Escaneo cancelado', 'No se pudo actualizar la biblioteca; vuelve a elegir la carpeta para sincronizarla', true); }
      }
      if (kind !== 'loudness' && kind !== 'profiles' && operationStatus.phase === 'running') showStatus(kind === 'ai-chat' ? 'Consulta cancelada' : 'Operación cancelada', kind === 'ai' ? 'Los datos ya enviados no se pueden recuperar.' : kind === 'ai-chat' ? 'La lista no cambió y la pregunta sigue en el campo para reintentarla.' : kind === 'scan' ? 'Se conservan las pistas leídas hasta la cancelación' : 'Puedes volver a intentarlo cuando quieras', false, 'cancelled');
    }
    gate.finish(token);
    const localApply = deferredAiApply; deferredAiApply = null;
    if (kind === 'ai-apply' && coreAvailable && localApply) localApply();
    activeKind = '';
    activeJobId = '';
    // A job that ended without publishing a result stops claiming to be working.
    operationStatus.stop();
    syncControls();
    if (kind === 'library') libraryBootstrapped = true;
    continueIdleWork(kind);
  }
}
function loadMetadata(): Promise<void> {
  return perform('metadata', 'Revisando metadatos…', () => api.getMetadataReport(), (result) => {
    metadataReport = result;const reportGeneration=libraryGeneration;
    renderMetadataPanel(element('metadata-report-container'), metadataReport, (id) => {
      const track = library.find((item) => item.id === id);
      if (track && coreAvailable && activeKind !== 'loudness'&&!activeKind.startsWith('legacy')) void player.select(track).catch(() => showStatus('No se puede abrir esta pista', 'Comprueba que siga disponible en tu biblioteca', true));
    },source=>{if(metadataReport===result&&reportGeneration===libraryGeneration)openSerato(source,'Revisión de metadatos');});
    showStatus('Metadatos actualizados', `${result.incompleteCount} pistas requieren revisión · no se han escrito etiquetas`);
  });
}
function loadPlaylists(): Promise<void> {
  return perform('playlists', 'Cargando playlists…', () => api.listPlaylists(), (result) => {
    playlistsLoaded = true;
    playlists = result;offline?.invalidateSaved();
    renderPlaylists();
    showStatus('Playlists actualizadas', `${result.length} guardadas en este equipo`);
  });
}
function loadProfiles():Promise<void>{
  return perform('profile-status','Consultando perfiles locales…',()=>api.getProfileStatus(),value=>{profilesSnapshot=profileStatus(value);profilesError='';renderProfiles();},false,error=>{profilesError=userErrorMessage(error);renderProfiles();});
}
async function completeProfiles():Promise<void>{
  if(!coreAvailable||gate.busy||!profilesAvailable()||profilesStale)return;
  if(editor.dirty){showStatus('Tienes un borrador sin guardar','Guarda o descarta los cambios del editor antes de completar perfiles',true);navigate('editor',false);return;}
  editor.resetAfterScan();libraryGeneration++;invalidateAiSource();metadataReport=null;loudness.invalidateContext();serato.invalidatePreview();invalidatePrep();
  profilesError='';profilesProgressEta=null;const ids=new Set(library.map(track=>track.id));
  // Profile completion that follows a scan is the second numbered step of the same job.
  if (jobSteps) jobSteps = { index: 2, total: 2, kind: 'profiles' };
  try {
    await perform('profiles','Completando perfiles locales…',()=>api.completeProfiles(),result=>{
      const summary=profileStatus(result.status);
      if(typeof result.cancelled!=='boolean'||!Array.isArray(result.tracks)||result.tracks.length!==ids.size||new Set(result.tracks.map(track=>track.id)).size!==ids.size||result.tracks.some(track=>!ids.has(track.id))||summary.totalTracks!==ids.size||result.completeCount!==result.tracks.filter(hasPrepMetadata).length||result.incompleteCount!==result.tracks.length-result.completeCount)throw Object.assign(new Error('Invalid profile result'),{code:'profiles_unavailable'});
      profilesSnapshot=summary;applyLibrary({tracks:result.tracks,count:result.tracks.length});
      showStatus(result.cancelled?'Perfiles cancelados':summary.state==='complete'?'Perfiles completados':'Perfiles pendientes',`${summary.readyCount} de ${summary.totalTracks} pistas completas; los metadatos siguen disponibles`, false, result.cancelled ? 'cancelled' : 'done');
    },true,error=>{profilesError=userErrorMessage(error);renderProfiles();});
  } finally { jobSteps = null; profilesProgressEta = null; if(profilesAvailable()) renderProfiles(); }
}
/**
 * S1: a stale library leaves profiles blocked. The one visible action is the existing rescan whose
 * completion already chains the profile step (2/2), so there is never a dead end.
 */
function rescanAndCompleteProfiles():void{
  if(!coreAvailable||gate.busy||!profilesAvailable()||!api?.rescanLibrary||!libraryStatus?.rootCount)return;
  scan(true);
}
function scan(registered = false): void {
  if (gate.busy || !coreAvailable || (registered && (!api.rescanLibrary || !libraryStatus?.rootCount))) return;
  if (editor.dirty) { showStatus('Tienes un borrador sin guardar', 'Guarda o descarta los cambios del editor antes de cambiar la biblioteca', true); navigate('editor', false); return; }
  profileAutoPending=null;profilesSnapshot=null;profilesStale=false;profilesError='';profilesProgressEta=null;
  renderProfiles();
  editor.resetAfterScan();
  libraryGeneration++; invalidateAiSource();
  aiLibraryFilter = null; aiFilterRevision++; aiSavedSelection = null;
  loudness.invalidateContext();
  serato.invalidatePreview();
  invalidatePrep();
  // The chain is announced from the first step, so the scan a user starts reads as one job.
  jobSteps = profilesAvailable() ? { index: 1, total: 2, kind: 'scan' } : null;
  void perform('scan', registered ? 'Volviendo a escanear bibliotecas…' : 'Elige tu carpeta de música', () => registered ? api.rescanLibrary() : api.chooseLibrary(), (result) => {
    if (!result) { jobSteps = null; showStatus('Selección de carpeta cancelada', '', false, 'cancelled'); return; }
    preferenceLabelsPending=true;
    applyLibrary(result);
    // A rescan that completes is what clears «Cambios detectados», so it also clears the
    // staleness its own paused status published: the chained completion cannot be stranded by it.
    // A cancelled rescan changed nothing, so it keeps whatever the watcher still reports.
    if(profilesAvailable()){profilesStale=result.cancelled?libraryStatus?.changeState==='changed':false;if(!result.cancelled)profileAutoPending=libraryGeneration;}
    // Only a scan that really hands over to automatic profile completion has a second step.
    jobSteps = !result.cancelled && profilesAvailable() && !profilesStale ? { index: 1, total: 2, kind: 'scan' } : null;
    renderProfiles();
    showStatus(result.cancelled?'Escaneo cancelado':'Biblioteca actualizada', `${library.length} pistas disponibles`, false, result.cancelled ? 'cancelled' : 'done');
  }, true);
}
element('resume-last-export').addEventListener('click', () => {
  if(!serato.receipt)return;
  navigate('serato',false,true,true);const receipt=element('serato-export-receipt');receipt.tabIndex=-1;revealControl(receipt);receipt.scrollIntoView?.({block:'start'});
});
element('resume-editor').addEventListener('click', () => {
  if(!editor.draft)return;
  navigate('editor',false,true,true);const draft=element('editor-container');draft.tabIndex=-1;revealControl(draft);draft.scrollIntoView?.({block:'start'});
});
resumeReview.addEventListener('click', () => openRecoveredReview());
function openRecoveredReview(): void {
  if (!recoveredReview || gate.busy || !coreAvailable) return;
  const recovered = recoveredReview;
  recoveredReview = null;
  review = recovered;
  discardGuard.reset(recovered.reviewId);
  prepPlan = recovered.planId && recovered.variants ? { id: recovered.planId, variants: recovered.variants } : null;
  renderVariants();
  renderReview();
  showStatus('Lista en curso abierta', 'Revisa las pistas y el orden antes de guardar o exportar');
  navigate('review', false);
  const content = element('review-content');
  content.tabIndex = -1;
  revealControl(content);
  content.scrollIntoView?.({ block: 'start' });
}
element('context-ai').addEventListener('click', () => { const panel=element<HTMLDetailsElement>('ai-panel'); if(panel.hidden)return;panel.open=true;loadAiIfOpen();loadChatIfOpen();const content=element('optional-ai-container');content.tabIndex=-1;revealControl(content);content.scrollIntoView?.({block:'start',behavior:'auto'}); });
element('context-status-open').addEventListener('click', () => {navigate('library',false);element<HTMLDetailsElement>('library-tools').open=true;revealControl(element('choose-library'));});
element('tool-back').addEventListener('click', () => {
  const trigger=toolTriggers.get(route); navigate(toolOrigins.back(route) as Route, false, false);
  if(trigger&&trigger.isConnected!==false&&!trigger.hidden&&!(trigger as HTMLButtonElement).disabled)revealControl(trigger);
  else element('main-content').focus?.();
});
for (const button of document.querySelectorAll<HTMLButtonElement>('[data-route]')) button.addEventListener('click', () => {
  navigate(button.dataset.route as Route);const main=element('main-content');main.focus?.({preventScroll:true});main.scrollIntoView?.({block:'start',behavior:'auto'});
});
element('export-library-worklist').addEventListener('click',()=>{if(libraryWorklist&&libraryStatus?.changeState!=='changed')openSerato(libraryWorklist,libraryWorklist.kind==='metadata'&&libraryWorklist.status==='complete'?'Metadatos completos':'Metadatos pendientes');});
element('choose-library').addEventListener('click', () => scan());
element('choose-library-empty').addEventListener('click', () => scan());
element('library-retry').addEventListener('click', retryLibraryBootstrap);
element('library-search').addEventListener('input', renderLibrary);
element('library-show-more').addEventListener('click', () => { libraryVisibleLimit += LIBRARY_WINDOW; renderLibrary(); });
element('clear-ai-library-filter').addEventListener('click', () => { aiLibraryFilter = null; aiFilterRevision++; renderLibrary(); });
element('ai-panel').addEventListener('toggle', () => { syncAiContext(); loadAiIfOpen(); });
for (const id of ['name', 'count', 'strategy', 'minutes', 'role', 'genre', 'end', 'year-min', 'year-max', 'required', 'excluded']) for (const event of ['input', 'change']) element(`prep-${id}`).addEventListener(event,()=>{prepFormEdited=true;if(['required','excluded','genre'].includes(id))prepSettings?.edited();renderPrepSummaries(); element('prep-validation').hidden=true; syncAiContext();});
for (const id of ['name','count','strategy','minutes','role','genre','end','year-min','year-max','required','excluded']) element(`prep-${id}`).addEventListener('invalid', event => {
  event.preventDefault(); const input=element<HTMLInputElement>(`prep-${id}`);
  showPrepValidation(input, input.validationMessage || 'Revisa este valor antes de generar.');
});
element('metadata-filter').addEventListener('change', renderLibrary);
element('prep-strategy').addEventListener('change', renderStrategyHint);
element('prep-name-clear').addEventListener('click', () => {
  if (gate.busy || !coreAvailable) return;
  rememberedName = '';
  element<HTMLInputElement>('prep-name').value = '';
  element('prep-name').dispatchEvent(new Event('input'));
});
// S10: «Reintentar» sends the same form again through the one generate path.
element('prep-generate-retry').addEventListener('click', () => {
  if (gate.busy || !coreAvailable) return;
  element('prep-generate-error').hidden = true;
  element('prep-form').dispatchEvent(new Event('submit', { cancelable: true }));
});
element('catalog-retry').addEventListener('click', () => { void loadCatalog(); });
element('refresh-metadata').addEventListener('click', () => { void loadMetadata(); });
element('refresh-playlists').addEventListener('click', () => { void loadPlaylists(); });
element('prep-form').addEventListener('submit', (event) => {
  event.preventDefault();
  if (gate.busy) return;
  ensureTrackChoices();
  const name = normalizePrepName(element<HTMLInputElement>('prep-name').value);
  const value = (id: string) => element<HTMLInputElement | HTMLSelectElement>(`prep-${id}`).value;
  let input;
  try {
    input = buildPrepInput({ count: value('count'), name, strategy: value('strategy'), minutes: value('minutes'), role: value('role'), genre: value('genre'), start: value('start'), end: value('end'), required: selectedPrepValues('required'), excluded: selectedPrepValues('excluded'), yearMin: value('year-min'), yearMax: value('year-max') }, library, strategies);
  } catch (error) {
    const message=error instanceof Error ? error.message : String(error);
    // The period owns its own refusal, so the notice focuses the first year field
    // instead of falling through to the required-track picker.
    let field = message === 'El año inicial no puede ser mayor que el final.' || /entre 1900 y 2100/.test(message) ? 'prep-year-min' : prepErrorField(message,prepFields());
    if(message.includes('biblioteca actual')) {const ids=new Set(library.map(track=>track.id));field=['start','end','required','excluded'].map(key=>[`prep-${key}`,['required','excluded'].includes(key)?selectedPrepValues(key):[value(key)]] as const).find(([,values])=>values.some(id=>id&&!ids.has(id)))?.[0]??field;}
    showPrepValidation(element(field), message); return;
  }
  element('prep-validation').hidden=true;
  unlessEditsWouldBeLost(() => {
    if (gate.busy || !coreAvailable) return;
    invalidatePrep();
    // Enter inside the form starts the same operation as the button, so mark that button.
    operationTrigger = element('generate-prep');
    startPrepProgress();
    void perform('prep', 'Preparando alternativas para tu sesión…', () => api.generatePrep(input), (result, currentRoute) => {
      review = result;
      discardGuard.reset(result.reviewId);
      // The genre the notice names is the one this generation ran with, not the field later.
      generationGenre = typeof input.genreFocus === 'string' ? input.genreFocus.trim() : '';
      shortListResult = '';
      prepPlan = result.planId && result.variants ? { id: result.planId, variants: result.variants } : null;
      renderVariants();
      renderReview();
      showStatus('Selección preparada', 'Compara las alternativas y revisa las pistas antes de guardar');
      if (currentRoute) navigate('review', false);
    }, true, showPrepFailure).finally(stopPrepProgress);
  });
});
element('start-live').addEventListener('click', () => {
  if (!coreAvailable || gate.busy || !canStartLive() || !review) return;
  void live.start(review.reviewId); navigate('live', false);
});
element('export-review').addEventListener('click', () => {
  const request = reviewSeratoRequest();
  if (request) quickExportToSerato(request.source, request.name);
});
// S2: the same request opens the export options screen without starting a quick export first.
element('export-review-options').addEventListener('click', () => {
  const request = reviewSeratoRequest();
  if (request) openSerato(request.source, request.name);
});
element('save-review-changes').addEventListener('click', () => {
  const saveChanges = api?.savePlaylistReview; const current = review;
  if (!saveChanges || !current || gate.busy || !coreAvailable || !canSaveChanges()) return;
  const reviewId = current.reviewId;
  void perform('save-changes', 'Guardando los cambios de la playlist…', () => saveChanges({ reviewId }).catch((error: unknown) => {
    // S6: the core reports a list that changed elsewhere with `stale_edit`. This flow saves a
    // saved list, not the editor's draft, so it words the refusal for the list in hand.
    if (errorCode(error) === 'stale_edit') throw Object.assign(new Error('stale_saved_list'), { code: 'stale_saved_list' });
    throw error;
  }), (result) => {
    review = { ...current, name: result.name, savedPlaylistId: String(result.id) };
    // The edits are stored now: this is the revision the next save compares itself with.
    discardGuard.reset(current.reviewId);
    playlists = playlists.map((playlist) => playlist.id === result.id ? { ...playlist, name: result.name, trackCount: result.trackCount } : playlist);
    offline?.invalidateSaved();
    renderReview();
    renderPlaylists();
    showStatus(`Playlist guardada: ${result.name}`);
  });
});
element('save-form').addEventListener('submit', (event) => {
  event.preventDefault();
  if (gate.busy || !canSave() || !review) return;
  const name = element<HTMLInputElement>('save-name').value.trim();
  if (!name) { showStatus('Ponle un nombre a la playlist', 'El nombre no puede quedar vacío', true); return; }
  const candidate = review;
  void perform('save', 'Guardando playlist…', () => api.savePlaylist({ name, reviewId: candidate.reviewId }), (result, currentRoute) => {
    // A saved list is stored as its own new playlist, so the one on screen keeps its identity.
    review = candidate.variant === 'saved' ? { ...candidate, name: result.name } : { ...candidate, name: result.name, savedPlaylistId: result.id, canSave: false };
    serato.invalidatePreview();
    playlists = [result, ...playlists.filter((playlist) => playlist.id !== result.id)];offline?.invalidateSaved();
    renderReview();
    renderPlaylists();
    showStatus('Playlist guardada', result.name);
    if (currentRoute) navigate('playlists', false);
  });
});
element('cancel-operation').addEventListener('click', () => {
  if (!gate.busy || !cancellable || gate.cancelled) return;
  if (activeKind === 'ai') ai?.cancelPending();
  gate.requestCancel();
  if (activeKind !== 'ai') invalidatePrep();
  syncControls();
  operationStatus.describe(null, activeKind === 'ai' ? 'Solicitud cancelada. Los datos ya enviados no se pueden recuperar.' : activeKind === 'loudness' ? 'Cancelando lo pendiente. Las etiquetas ya escritas se conservan con sus copias; espera a que termine cualquier escritura en curso…' : 'Esperando a que termine la operación en curso…');
  void api.cancelCurrent().catch(() => showStatus('No se pudo solicitar la cancelación', 'Espera a que termine la operación antes de intentarlo de nuevo', true));
});
/** The core method a host names when it announces the job it just started. */
const startedKinds: Record<string, string> = {
  'library.scan': 'scan', 'library.rescan': 'scan', 'prep.generate': 'prep', 'prep.select': 'select',
  'playlist.save': 'save', 'playlist.save_review': 'save-changes', 'playlist.open': 'open', 'metadata.report': 'metadata', 'profiles.complete': 'profiles',
  'loudness.run': 'loudness', 'ai.run': 'ai',
};
/**
 * Render one progress event: the operation keeps its name, the stage line says which step of
 * the job it is and how far it goes, and the bar is determinate only when the core reports
 * counts. Nothing here invents a stage or a count that the core did not send.
 */
function renderOperationProgress(event: { stage?: string; current?: number; total?: number; message?: string }): void {
  const kind = activeKind;
  const profileStage = profileStageNames[event.stage ?? ''] ?? 'perfiles locales';
  const label = kind === 'profiles' ? `Completando ${profileStage}…`
    : kind === 'scan' ? 'Leyendo metadatos…'
    : kind === 'loudness' ? 'Analizando sonoridad y escribiendo etiquetas…'
    : kind === 'ai' ? 'Consultando asistencia IA…'
    : kind === 'prep' ? event.stage ?? 'Preparando selección…'
    : 'Preparando selección…';
  const stageLabel = kind === 'profiles' ? `Completando ${profileStage}` : kind === 'scan' ? 'Escaneando la biblioteca' : kind === 'prep' ? event.stage : undefined;
  // The engine reports «0–3 de 3» checkpoints, so the current step is the next one it builds.
  const steps = stepsOf(kind) ?? (kind === 'prep' && event.total ? { index: Math.min(event.total, (event.current ?? 0) + 1), total: event.total } : null);
  operationStatus.describe(label, kind === 'profiles' ? 'Análisis local de solo lectura' : event.message ?? '');
  if (kind === 'prep' && prepProgress) { prepProgress.stage = { index: steps?.index, total: steps?.total, label: event.stage }; renderPrepProgress(); }
  operationStatus.stage({ ...steps, label: stageLabel, current: event.current, totalCount: event.total });
  operationStatus.progress(event.current ?? null, event.total);
}
if (api) {
  if (api.onLibraryStatus) {
    const unsubscribeStatus = api.onLibraryStatus(acceptLibraryStatus);
    window.addEventListener('beforeunload', unsubscribeStatus, { once: true });
  }
  const unsubscribe = api.onProgress((event) => {
    if (isCoreFailure(event)) {
      coreAvailable = false;profileAutoPending=null;profilesError=userErrorMessage({code:'profiles_unavailable'});
      jobSteps = null;
      invalidateAiSource();
      loudness.invalidateContext();
      editor.invalidatePreview();
      // Every Serato id lived in the process that just stopped: drop the destination and the
      // preview so the page detects the folder again, and forget a stale quick-export notice.
      serato.forgetCore();
      seratoQuick.forgetCore();
      live.invalidate({ preserveSnapshot: true });
      invalidatePrep({ preserveLive: true });
      console.error('Local core stopped', event.message);
      coreFailure = userErrorMessage({ code: 'core_stopped' });
      showStatus('Servicio local desconectado', coreFailure, true);
      syncControls();
      return;
    }
    if (isCoreRestored(event)) {
      // The supervisor replaced the dead process: the app is usable again and the user needs
      // no restart. A manual restart the app already requires stays required.
      if (!restartRequired) {
        coreAvailable = true; coreFailure = ''; profilesError = ''; libraryBootError = null;
        showStatus('Servicio local disponible', 'XfinAudio volvió a conectar con tu biblioteca después del reinicio automático.', false, 'notice');
        reviewResumePending = typeof api?.reviewResume === 'function';
        if (reviewResumePending && !gate.busy) void loadReviewResume();
        syncControls();
      }
      return;
    }
    if (!coreAvailable) return;
    // S1: a chat turn has its own phases. The host announces the provider job after the system
    // dialog is answered, and that announcement is what moves the panel to «esperando la IA».
    if (activeKind === 'ai-chat' && event.operation === 'ai.run') { listChat?.askStarted(); return; }
    if (event.phase === 'started') {
      // The host announces the job the moment it starts. The running state already exists, so
      // this only adopts the job identity and keeps the bar honest until counts arrive.
      if (!gate.busy || gate.cancelled || activeJobId || startedKinds[event.operation] !== activeKind) return;
      activeJobId = event.jobId;
      operationStatus.progress(null);
      return;
    }
    if (!gate.busy || gate.cancelled || !cancellable) return;
    if (event.phase !== activeKind && event.operation !== activeKind) return;
    if (activeJobId && event.jobId !== activeJobId) return;
    activeJobId = event.jobId;
    renderOperationProgress(event);
    if(activeKind==='profiles'){
      const remaining=(event as {estimatedRemainingSeconds?:unknown}).estimatedRemainingSeconds;
      profilesProgressEta=Number.isSafeInteger(remaining)?remaining as number:null;
      renderProfiles();
    }
  });
  window.addEventListener('beforeunload', unsubscribe, { once: true });
  void loadCatalog();
  void bootstrapLibrary();
} else {
  showStatus('El servicio local no está disponible', 'Abre XfinAudio desde su aplicación de escritorio', true);
  syncControls();
}
