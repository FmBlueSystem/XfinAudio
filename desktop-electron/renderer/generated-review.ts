import type { Readiness, ReviewResult, Track } from './model.js';
import type { ExtendedList } from './short-list-notice.js';
import { errorCode, userErrorMessage } from './errors.js';
export interface ReviewCheck { label: string; status: Readiness; detail: string; }
export interface ReviewTransition { index: number; leftTrackId: string; rightTrackId: string; totalScore: number; compatibilityScore: number | null; mixabilityScore: number | null; components: Record<string, number>; explanations: string[]; warnings: string[]; }
export interface ReviewEvidence { transitions: ReviewTransition[]; readinessChecks: ReviewCheck[]; readinessSummary: string; engineFacts: string; protectedTrackIds?: string[]; }
export interface ReviewHistory { canUndo: boolean; canRedo: boolean; }
export interface DetailedReview extends ReviewResult, ReviewEvidence, Partial<ReviewHistory> {}
export interface ReviewComparison { reviewId: string; available: boolean; replacement: Track | null; original: ReviewEvidence & { qualityScore: number }; proposed: ReviewEvidence & { qualityScore: number }; message: string; }
/** One ranked replacement `review.candidates` offers: the track and the two seams it changes. */
export interface CandidateTransition { from: number; to: number; before: number; after: number; }
export interface ReplacementCandidate { track: Track; transitions: CandidateTransition[]; removesDuplicate: boolean; duplicatesRemoved: number; }
export interface ReviewCandidates { reviewId: string; trackId: string; position: number; candidates: ReplacementCandidate[]; message: string; }
/** The repeated rows of a review, 1-based, as `review.details` answers them. */
export interface DuplicateGroup { positions: number[]; trackIds: string[]; }
export type ResolvedReviewResult = DetailedReview & { duplicates?: { replaced: number; kept: { position: number; title: string; reason: string }[] } };
/** S1's extend answer: the usual review payload plus the counts of what it added. */
export type ExtendedReviewResult = DetailedReview & { extended?: ExtendedList };
export interface GeneratedReviewApi {
  reviewDetails(input: { reviewId: string }): Promise<DetailedReview>;
  reviewCompare(input: { reviewId: string; trackId: string }): Promise<ReviewComparison>;
  reviewRemove(input: { reviewId: string; trackId: string }): Promise<DetailedReview>;
  reviewReplace?(input: { reviewId: string; trackId: string; replacementId: string }): Promise<DetailedReview>;
  /** Optional until the host ships S2; the short-list notice is only offered when it exists. */
  reviewExtend?(input: { reviewId: string; targetTrackCount: number }): Promise<ExtendedReviewResult>;
  reviewReorder(input: { reviewId: string; trackIds: string[] }): Promise<DetailedReview>;
  /** T5: optional until the host ships them; without them the old single comparison stays. */
  reviewCandidates?(input: { reviewId: string; trackId: string }): Promise<ReviewCandidates>;
  reviewSwap?(input: { reviewId: string; trackId: string; replacementTrackId: string }): Promise<DetailedReview>;
  reviewResolveDuplicates?(input: { reviewId: string }): Promise<ResolvedReviewResult>;
  // Optional so a renderer built against older bridge types still compiles; undo needs both.
  reviewUndo?(input: { reviewId: string }): Promise<DetailedReview>;
  reviewRedo?(input: { reviewId: string }): Promise<DetailedReview>;
}
interface Host { current(): ReviewResult | null; canAct(): boolean; changed(): void; applied(value: DetailedReview): void; perform<T>(label: string, task: () => Promise<T>, apply: (value: T) => void, failure: (error: unknown) => void): Promise<void>; }
export class GeneratedReviewController {
  pending = false;
  error = '';
  status = '';
  /** The label of the request in flight, shown as the loading line; empty when idle. */
  loading = '';
  private offer: ReviewCandidates | null = null;
  private preview: ReviewComparison | null = null;
  private previewTrackId = '';
  constructor(private api: GeneratedReviewApi, private host: Host) {}
  get snapshot(): ReviewResult | null { return this.host.current(); }
  get comparison(): ReviewComparison | null { return this.preview?.reviewId === this.snapshot?.reviewId ? this.preview : null; }
  get canUndo(): boolean { return Boolean((this.snapshot as Partial<ReviewHistory> | null)?.canUndo); }
  get canRedo(): boolean { return Boolean((this.snapshot as Partial<ReviewHistory> | null)?.canRedo); }
  get canListCandidates(): boolean { return typeof this.api.reviewCandidates === 'function' && typeof this.api.reviewSwap === 'function'; }
  get canResolveDuplicates(): boolean { return typeof this.api.reviewResolveDuplicates === 'function'; }
  /** The candidates of the current revision only: an edit retires every older offer. */
  get candidateList(): ReviewCandidates | null { return this.offer?.reviewId === this.snapshot?.reviewId ? this.offer : null; }
  get canReplace(): boolean { return Boolean(this.comparison?.replacement); }
  get details(): ReviewEvidence | null { const value = this.snapshot as Partial<DetailedReview> | null; return value && Array.isArray(value.transitions) && Array.isArray(value.readinessChecks) && typeof value.engineFacts === 'string' ? value as DetailedReview : null; }
  // S6: a saved list the core answers with a reviewId is edited like a generated one; the
  // read-only fallback carries no reviewId, so it keeps every control away.
  get editable(): boolean { return Boolean(this.snapshot && this.snapshot.reviewId); }
  private async run<T>(label: string, task: (review: ReviewResult) => Promise<T>, apply: (value: T) => void): Promise<void> {
    const current = this.snapshot;
    if (!current || !this.editable || this.pending || !this.host.canAct()) return;
    this.pending = true; this.loading = label; this.error = ''; this.status = ''; this.host.changed();
    const fail = (error: unknown): void => { if (this.snapshot?.reviewId === current.reviewId) this.error = errorCode(error) === 'protected_track' ? 'Esta pista está protegida por los controles de la sesión. Conserva la apertura, el cierre y el orden obligatorio.' : userErrorMessage(error); };
    try { await this.host.perform(label, () => task(current), (value) => { if (this.snapshot?.reviewId === current.reviewId) apply(value); }, fail); }
    catch (error) { fail(error); }
    finally { this.pending = false; this.loading = ''; this.host.changed(); }
  }
  async load(): Promise<void> { await this.run('Leyendo evidencia local…', review => this.api.reviewDetails({ reviewId: review.reviewId }), value => this.host.applied(value)); }
  async compare(trackId: string): Promise<void> { await this.run('Comparando reemplazo local…', review => this.api.reviewCompare({ reviewId: review.reviewId, trackId }), value => { this.preview = value; this.previewTrackId = trackId; }); }
  async candidates(trackId: string): Promise<void> {
    const list = this.api.reviewCandidates;
    if (!list || !this.canListCandidates) return;
    await this.run('Buscando reemplazos…', review => list({ reviewId: review.reviewId, trackId }), value => { this.offer = value; this.preview = null; });
  }
  closeCandidates(): void { this.offer = null; this.host.changed(); }
  async useCandidate(candidate: ReplacementCandidate): Promise<void> {
    const swap = this.api.reviewSwap; const offer = this.candidateList;
    if (!swap || !offer || !offer.candidates.includes(candidate)) return;
    await this.run('Aplicando el reemplazo elegido…', review => swap({ reviewId: review.reviewId, trackId: offer.trackId, replacementTrackId: candidate.track.id }), value => { this.offer = null; this.preview = null; this.host.applied(value); });
  }
  async resolveDuplicates(): Promise<void> {
    const resolve = this.api.reviewResolveDuplicates;
    if (!resolve) return;
    await this.run('Reemplazando pistas repetidas…', review => resolve({ reviewId: review.reviewId }), value => {
      this.offer = null; this.preview = null; this.host.applied(value);
      const replaced = value.duplicates?.replaced ?? 0; const kept = value.duplicates?.kept.length ?? 0;
      this.status = `${replaced} ${replaced === 1 ? 'pista repetida reemplazada' : 'pistas repetidas reemplazadas'}.${kept ? ` ${kept} sin reemplazo posible.` : ''} Deshacer restaura la lista anterior.`;
    });
  }
  async remove(trackId: string): Promise<void> { await this.run('Retirando pista y buscando reemplazo…', review => this.api.reviewRemove({ reviewId: review.reviewId, trackId }), value => { this.preview = null; this.host.applied(value); }); }
  // A repeated track shares one id, so `at` names the row the user chose; without it the first copy moves.
  private row(trackId: string, at?: number): number {
    const tracks = this.snapshot?.tracks ?? [];
    return at !== undefined && Number.isInteger(at) && tracks[at]?.id === trackId ? at : tracks.findIndex(track => track.id === trackId);
  }
  async move(trackId: string, direction: -1 | 1, at?: number): Promise<void> {
    const tracks = this.snapshot?.tracks ?? []; const index = this.row(trackId, at);
    if (index < 0 || index + direction < 0 || index + direction >= tracks.length) return;
    const ids = tracks.map(track => track.id); [ids[index], ids[index + direction]] = [ids[index + direction], ids[index]];
    await this.run('Reordenando y recalculando transiciones…', review => this.api.reviewReorder({ reviewId: review.reviewId, trackIds: ids }), value => { this.preview = null; this.host.applied(value); });
  }
  // Position is 1..N: a jump of several places is one order, never a loop of ±1 moves.
  async moveTo(trackId: string, position: number, at?: number): Promise<void> {
    const tracks = this.snapshot?.tracks ?? []; const index = this.row(trackId, at);
    if (index < 0 || !Number.isInteger(position) || position < 1 || position > tracks.length || position === index + 1) return;
    const ids = tracks.map(track => track.id); const [moved] = ids.splice(index, 1); ids.splice(position - 1, 0, moved);
    await this.run('Moviendo la pista y recalculando transiciones…', review => this.api.reviewReorder({ reviewId: review.reviewId, trackIds: ids }), value => { this.preview = null; this.host.applied(value); });
  }
  private async history(label: string, status: string, task: (review: ReviewResult) => Promise<DetailedReview>): Promise<void> {
    await this.run(label, task, value => { this.preview = null; this.status = status; this.host.applied(value); });
  }
  async undo(): Promise<void> {
    const undo = this.api.reviewUndo;
    if (!undo) { this.error = 'Actualiza la aplicación para deshacer cambios.'; this.host.changed(); return; }
    if (!this.canUndo) return;
    await this.history('Deshaciendo el último cambio…', 'Cambio deshecho', review => undo({ reviewId: review.reviewId }));
  }
  async redo(): Promise<void> {
    const redo = this.api.reviewRedo;
    if (!redo) { this.error = 'Actualiza la aplicación para rehacer cambios.'; this.host.changed(); return; }
    if (!this.canRedo) return;
    await this.history('Rehaciendo el último cambio…', 'Cambio rehecho', review => redo({ reviewId: review.reviewId }));
  }
  async replace(): Promise<void> {
    const replace = this.api.reviewReplace;
    if (!replace) { this.error = 'Actualiza la aplicación para usar el reemplazo comparado.'; this.host.changed(); return; }
    const comparison = this.comparison; const replacement = comparison?.replacement; const trackId = this.previewTrackId;
    if (!comparison || !replacement) return;
    await this.run('Aplicando el reemplazo comparado…', review => replace({ reviewId: review.reviewId, trackId, replacementId: replacement.id }), value => { this.preview = null; this.host.applied(value); });
  }
}
