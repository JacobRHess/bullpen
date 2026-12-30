// The table where agents meet, and what they say over it. Art pixels unless it says otherwise: x, y is the
// middle of the table's foot. Speech is written at screen resolution, so that it can be read.
import { INK, RAMP, SHADOW } from './palette.js';

const { wood, blue, paper, gold, red } = RAMP;
export const SPOT = { w: 116, h: 60 };
// Where they stand for two to five, and which way they face: the others.
const SIDES = [[-33, 5, 'e'], [33, 5, 'w']];
const PLACES = { 1: SIDES.slice(0, 1), 2: SIDES, 3: [...SIDES, [0, -13, 's']], 4: [[-38, 5, 'e'], [38, 5, 'w'], [-15, -14, 's'], [15, -14, 's']], 5: [[-41, 5, 'e'], [41, 5, 'w'], [-22, -13, 's'], [22, -13, 's'], [0, -16, 's']] };
const DOTS_HZ = 3, LINES = 3, ADVANCE = 0.92;

export function placeAt(spot, i, many) {
  const [dx, dy, dir] = PLACES[many][i];
  return { x: spot.x + dx, y: spot.y + dy, dir };
}

const brush = (g, x, y) => (color, a, b, w, h) => { g.fillStyle = color; g.fillRect(Math.round(x) + a, Math.round(y) + b, w, h); };

// An oval of whole pixel rows, `rx` and `ry` from the middle to the edge.
function oval(r, color, cx, cy, rx, ry) {
  for (let y = -ry; y < ry; y++) {
    const half = Math.round(rx * Math.sqrt(1 - ((y + 0.5) / ry) ** 2));
    r(color, cx - half, cy + y, half * 2, 1);
  }
}

export function drawRug(g, { x, y }, lit) {
  const r = brush(g, x, y);
  oval(r, lit ? gold[3] : INK, 0, 2, 57, 27);
  oval(r, blue[1], 0, 2, 56, 26);
  oval(r, blue[2], 0, 2, 53, 24);
  oval(r, blue[1], 0, 2, 51, 22);
  oval(r, blue[0], 0, 2, 44, 18);
  oval(r, blue[1], 0, 2, 42, 17);
}

export function drawTable(g, { x, y }) {
  const r = brush(g, x, y);
  oval(r, SHADOW, 0, 4, 21, 5);
  r(INK, -5, -3, 10, 9); r(wood[1], -4, -3, 8, 8); r(wood[2], -4, -3, 2, 8); r(INK, -9, 4, 18, 3); r(wood[1], -8, 4, 16, 2);
  oval(r, INK, 0, -7, 23, 10); oval(r, wood[1], 0, -7, 22, 9);
  oval(r, INK, 0, -10, 23, 9); oval(r, wood[3], 0, -10, 22, 8);
  r(wood[4], -10, -17, 18, 1); r(wood[2], -12, -8, 9, 1); r(wood[2], 4, -11, 12, 1);
  r(INK, -11, -14, 12, 8); r(paper[4], -10, -13, 10, 6); r(paper[1], -8, -12, 6, 1); r(paper[1], -8, -10, 5, 1);
  r(INK, 6, -15, 7, 7); r(red[2], 7, -14, 5, 5); r(red[3], 7, -14, 5, 1); r(INK, 13, -13, 2, 4);
}

// Three dots over somebody who was asked and has not answered yet. x is the middle, y the lowest row.
export function drawThinking(g, x, y, t) {
  const r = brush(g, x, y), on = Math.floor(t * DOTS_HZ) % 4;
  r(INK, -10, -13, 20, 10); r(INK, -9, -14, 18, 12); r(paper[4], -9, -13, 18, 10); r(paper[2], -9, -4, 18, 1);
  r(INK, -2, -3, 5, 2); r(paper[4], -1, -4, 3, 2); r(INK, -1, -1, 3, 1);
  for (let i = 0; i < 3; i++) r(on === 0 || i < on ? INK : paper[1], -6 + i * 5, -9, 2, 2);
}

// The start of what was said: its first sentence, or as many words as fit.
export function gist(text, most = 110) {
  const plain = text.replace(/[*_`#>|]+/g, '').replace(/\s+/g, ' ').trim();
  const first = plain.match(/^.{25,}?[.!?](?=\s)/)?.[0] ?? plain;
  if (first.length <= most) return first;
  const cut = first.slice(0, most), space = cut.lastIndexOf(' ');
  return `${cut.slice(0, space > most / 2 ? space : most).replace(/[\s,;:.]+$/, '')}…`;
}

export function wrap(text, width, measure, most = LINES) {
  const lines = [''];
  for (let word of text.split(' ')) {
    const now = lines.at(-1), longer = now ? `${now} ${word}` : word;
    if (measure(longer) <= width) { lines[lines.length - 1] = longer; continue; }
    if (now) lines.push('');
    while (measure(word) > width && word.length > 1) {
      let n = word.length - 1;
      while (n > 1 && measure(word.slice(0, n)) > width) n--;
      lines[lines.length - 1] = word.slice(0, n);
      lines.push('');
      word = word.slice(n);
    }
    lines[lines.length - 1] = word;
  }
  if (lines.length <= most) return lines;
  let last = lines[most - 1];
  while (last && measure(`${last}…`) > width) last = last.slice(0, -1).trimEnd();
  return [...lines.slice(0, most - 1), `${last}…`];
}

// x, y is the tip of the tail in screen pixels, `size` the height of the letters and `edge` one art pixel.
// It hangs to the side that the speaker stands on, -1, 0 or 1, so that it does not cover the others.
/** Returns the box it takes. */
export function drawSpeech(out, words, { x, y, side, size, edge, width, measure, bounds }) {
  const pad = Math.max(edge * 3, Math.round(size * 0.4)), lines = wrap(words, width, measure), line = Math.round(size * ADVANCE);
  const w = Math.ceil(Math.max(...lines.map(measure))) + pad * 2, h = lines.length * line + pad * 2;
  const left = Math.round(Math.min(bounds.w - w - edge * 2, Math.max(edge * 2, x - w / 2 + side * (w / 2 - edge * 11)))), top = Math.round(Math.max(edge * 2, y - h - edge * 5));
  const box = (color, grow) => {
    out.fillStyle = color;
    out.fillRect(left - grow, top + edge - grow, w + grow * 2, h - edge * 2 + grow * 2);
    out.fillRect(left + edge - grow, top - grow, w - edge * 2 + grow * 2, h + grow * 2);
  };
  box(INK, edge);
  box(paper[4], 0);
  const tip = Math.round(Math.min(left + w - edge * 6, Math.max(left + edge * 6, x))), foot = top + h;
  for (const [i, half] of [[0, 4], [1, 3], [2, 2], [3, 1]]) { out.fillStyle = INK; out.fillRect(tip - half * edge, foot + i * edge, half * 2 * edge, edge * 2); }
  for (const [i, half] of [[0, 3], [1, 2], [2, 1]]) { out.fillStyle = paper[4]; out.fillRect(tip - half * edge, foot + i * edge, half * 2 * edge, edge); }
  out.fillStyle = paper[2];
  out.fillRect(left + edge, foot - edge, w - edge * 2, edge);
  out.fillStyle = paper[4];
  out.fillRect(tip - 3 * edge, foot - edge, 6 * edge, edge);
  out.fillStyle = INK;
  lines.forEach((l, i) => out.fillText(l, left + pad, Math.round(top + pad + line * (i + 0.5))));
  return { x: left - edge, y: top - edge, w: w + edge * 2, h: h + edge * 6 };
}
