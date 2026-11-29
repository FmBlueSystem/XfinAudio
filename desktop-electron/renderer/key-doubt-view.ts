import { keyDoubtMark, keyDoubtText } from './model.js';
import type { Track } from './model.js';

type DoubtTrack = Pick<Track, 'keyDoubtful' | 'keyEstimate'>;

const spoken = (sentence: string): HTMLSpanElement => {
  const node = document.createElement('span'); node.className = 'sr-only'; node.textContent = sentence; return node;
};

/**
 * One inline, non-wrapping marker for a doubtful key: the short «⚠ 9A?» is visible, the full
 * Spanish sentence is the hover title and what screen readers read. Null when the key is not doubtful.
 */
export function keyDoubtMarker(track: DoubtTrack): HTMLSpanElement | null {
  const sentence = keyDoubtText(track);
  if (!sentence) return null;
  const marker = document.createElement('span'); marker.className = 'key-doubt';
  marker.setAttribute('title', sentence);
  const visible = document.createElement('span'); visible.textContent = keyDoubtMark(track);
  visible.setAttribute('aria-hidden', 'true');
  marker.append(visible, spoken(sentence));
  return marker;
}

/** For text that already carries the short mark (picker results): adds the full sentence as title and for screen readers. */
export function describeKeyDoubt(node: HTMLElement, track: DoubtTrack): void {
  const sentence = keyDoubtText(track);
  if (!sentence) { node.removeAttribute('title'); return; }
  node.setAttribute('title', sentence);
  node.append(spoken(sentence));
}
