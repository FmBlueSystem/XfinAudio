// T13 «Noche violeta»: every colour is a :root token, and the key text/control pairs meet WCAG AA.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const css = readFileSync(new URL('../renderer/styles.css', import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const rootMatch = /(^|\})\s*:root\s*\{([^}]*)\}/.exec(css);
const rootBody = rootMatch?.[2] ?? '';
const outsideRoot = rootMatch ? css.slice(0, rootMatch.index) + css.slice(rootMatch.index + rootMatch[0].length) : css;
const tokens = Object.fromEntries([...rootBody.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map(([, name, value]) => [name, value.trim()]));

const HEX = /#[0-9a-fA-F]{3,8}\b/;
const FUNCTION_COLOUR = /\b(rgba?|hsla?)\(/;

function rgb(name) {
  const value = tokens[name];
  assert.ok(value, `token ${name} is declared in :root`);
  const hex = /^#([0-9a-fA-F]{6})$/.exec(value);
  assert.ok(hex, `token ${name} is a 6-digit hex colour (got ${value})`);
  return [0, 2, 4].map((i) => parseInt(hex[1].slice(i, i + 2), 16));
}
function luminance([r, g, b]) {
  const channel = (c) => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}
export function contrast(fg, bg) {
  const [a, b] = [luminance(rgb(fg)), luminance(rgb(bg))].sort((x, y) => y - x);
  return (a + 0.05) / (b + 0.05);
}
function hue([r, g, b]) {
  const max = Math.max(r, g, b); const min = Math.min(r, g, b); const d = max - min;
  if (d === 0) return 0;
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (h * 60 + 360) % 360;
}

const REQUIRED = ['--bg', '--bg-sidebar', '--surface', '--surface-raised', '--surface-sunken', '--border', '--border-control',
  '--text', '--text-secondary', '--text-muted', '--accent', '--accent-hover', '--accent-soft', '--accent-on',
  '--warning', '--warning-soft', '--danger', '--danger-soft', '--success', '--success-soft', '--brand-blue'];

const TEXT_BACKGROUNDS = ['--bg', '--bg-sidebar', '--surface', '--surface-raised', '--surface-sunken'];
// [foreground, background, minimum, what it is]
export const PAIRS = [
  ...['--text', '--text-secondary', '--text-muted'].flatMap((fg) => TEXT_BACKGROUNDS.map((bg) => [fg, bg, 4.5, 'text'])),
  ['--text-muted', '--surface-hover', 4.5, 'muted text on a hovered row'],
  ['--text-muted', '--surface-sunken', 4.5, 'input placeholder'],
  ['--accent-on', '--accent', 4.5, 'primary button label'],
  ['--accent-on', '--accent-hover', 4.5, 'primary button label, hovered'],
  ['--accent', '--accent-soft', 4.5, 'active nav item'],
  ['--accent', '--bg-sidebar', 4.5, 'accent text in the sidebar'],
  ['--accent', '--surface', 4.5, 'text button on a card'],
  ['--accent', '--surface-raised', 4.5, 'accent text on a raised element'],
  ['--accent', '--bg', 3, 'focus ring and primary button edge'],
  ['--border-control', '--surface-sunken', 3, 'input and button edge'],
  ['--border-control', '--surface', 3, 'input edge against its card'],
  ['--text', '--accent-wash', 4.5, 'text on a highlighted card or playing row'],
  ['--text-muted', '--accent-wash', 4.5, 'muted text on a highlighted card'],
  ['--accent-text', '--accent-soft', 4.5, 'key pill and nav count'],
  ['--accent-text', '--accent-border', 4.5, 'nav count on the active item'],
  ['--accent-text', '--surface', 4.5, 'disclosure summary'],
  ['--accent-text', '--accent-wash', 4.5, 'selected variant and status line'],
  ['--warning-text', '--warning-soft', 4.5, 'warning notice body'],
  ['--danger-text', '--danger-soft', 4.5, 'error notice body'],
  ['--warning', '--warning-soft', 4.5, 'warning notice'],
  ['--warning', '--surface', 4.5, 'doubtful key mark in a table'],
  ['--danger', '--danger-soft', 4.5, 'error notice'],
  ['--danger', '--surface', 4.5, 'weak transition label'],
  ['--success', '--success-soft', 4.5, 'ready pill'],
  ['--success', '--surface', 4.5, 'good transition label'],
  ['--danger-on', '--danger-strong', 4.5, 'notification badge'],
  ['--play-ink', '--play-bg', 4.5, 'play button'],
  ['--brand-blue', '--bg-sidebar', 4.5, 'BlueSystem brand blue'],
];

test('the :root block declares every palette token', () => {
  assert.ok(rootMatch, 'styles.css has a top-level :root block');
  for (const name of REQUIRED) assert.ok(tokens[name], `missing token ${name}`);
});

test('no colour literal remains outside :root', () => {
  const offenders = [...outsideRoot.matchAll(/\{([^{}]*)\}/g)].map((m) => m[1]).filter((body) => HEX.test(body) || FUNCTION_COLOUR.test(body));
  assert.deepEqual(offenders, [], 'every colour outside :root must come from a var(--token)');
});

test('every var() used names a declared token, without fallback colours', () => {
  const used = [...outsideRoot.matchAll(/var\((--[\w-]+)([^)]*)\)/g)];
  for (const [whole, name, rest] of used) {
    assert.ok(tokens[name], `${whole} names an undeclared token`);
    assert.equal(rest.trim(), '', `${whole} must not carry a fallback`);
  }
});

test('the accent is an electric violet, distinct from the semantic colours', () => {
  const accent = hue(rgb('--accent'));
  assert.ok(accent >= 235 && accent <= 275, `accent hue ${accent.toFixed(0)} is violet`);
  for (const name of ['--warning', '--danger', '--success']) {
    const distance = Math.abs(hue(rgb(name)) - accent);
    assert.ok(Math.min(distance, 360 - distance) >= 60, `${name} stays clearly apart from the accent`);
  }
  assert.equal(tokens['--brand-blue'], '#3b8cff', 'the BlueSystem brand blue is kept');
});

test('key foreground/background pairs meet WCAG AA', () => {
  const failures = PAIRS.map(([fg, bg, min, what]) => ({ fg, bg, min, what, ratio: contrast(fg, bg) }))
    .filter(({ ratio, min }) => ratio < min)
    .map(({ fg, bg, min, what, ratio }) => `${what}: ${fg} on ${bg} = ${ratio.toFixed(2)} < ${min}`);
  assert.deepEqual(failures, []);
});

test('focus rings stay 2px in the accent colour', () => {
  assert.match(outsideRoot, /button:focus-visible, input:focus-visible, select:focus-visible, a:focus-visible \{ outline: 2px solid var\(--accent\);/);
  assert.match(outsideRoot, /summary:focus-visible \{ outline: 2px solid var\(--accent\);/);
});
