import { INK, RAMP } from './palette.js';

// What makes a chudling look busy: its tool, its spot at the desk of its lead, papers, moods and saying goodbye.
// All of it follows from what the data says. Chudlings move in chudlings.js.

const { wood, gold, green, metal, paper, red, blue, violet } = RAMP;

const sheet = (w, h) => Object.assign(document.createElement('canvas'), { width: w, height: h });

// Tools ------------------------------------------------------------------------

const HUNTS_BUGS = /\b(bug|failure|failing)\b/i;

/** What fits its present step, or null if the step says nothing about that. */
export function toolOf(w) {
  if (w.state !== 'working' || w.stale !== undefined) return null;
  const now = w.activity ?? '', other = w.doing ? 'hammer' : 'wrench', hunter = w.id.startsWith('crew:') && HUNTS_BUGS.test(w.name);
  if (/^Writing its report/.test(now)) return 'pen';
  if (/^Reading\b/.test(now)) return 'book';
  if (/^(Searching|Browsing)\b/.test(now)) return hunter ? 'net' : 'glass';
  if (/\b(tests?|pytest|debug\w*|lint\w*)\b/i.test(now) || HUNTS_BUGS.test(now)) return w.doing ? other : 'net';
  if (w.doing || /^(Editing|Running)\b/.test(now)) return other;
  if (w.id.startsWith('crew:')) return hunter ? 'net' : 'glass';
  return null;
}

// One letter a pixel, held at the lower left corner.
const LOOK = {
  glass: [' ooo  ', 'obbbo ', 'obwbo ', 'obbbo ', ' oooh ', '    hh', '     h'],
  book: ['rrr rrr', 'rwwrwwr', 'rwwrwwr', 'rwwrwwr', 'rwwrwwr', ' rrrrr '],
  wrench: ['m  m ', 'm  m ', 'mmmm ', ' mm  ', ' mm  ', ' mm  ', ' nn  '],
  hammer: ['mmmmmm', 'mmmmnm', 'nnnnnn', '  hh  ', '  hh  ', '  hh  ', '  hh  ', '  hh  '],
  struck: ['     mmn', '     mmn', 'hhhhhmmn', 'hhhhhmmn', '     mmn', '     mnn'],
  crate: ['  ggggggg  ', ' ggggggwwg ', ' gwwggwwgg ', ' ggwwwwggg ', ' gggwwgggg ', 'yyyyyyyyyyy', 'ykyyykyyyky', 'hhhhhhhhhhh', 'yyyyyyyyyyy', 'ykyyykyyyky', 'hhhhhhhhhhh'],
  net: [' ooooo ', 'ow w wo', 'o w w o', 'ow w wo', ' o w o ', '  ohh  ', '   hh  ', '   hh  ', '   hh  '],
  pen: ['    kk', '   yyk', '  yyy ', ' yyy  ', 'yyy   ', 'ky    '],
  paper: ['wwwww ', 'wllwww', 'wwwwww', 'wlllww', 'wwwwww', 'wllwww', 'wwwwww'],
};
const INKS = { o: metal[4], b: blue[4], w: paper[4], h: wood[3], r: violet[2], m: metal[3], n: metal[2], y: gold[3], k: wood[1], l: paper[1], g: green[2] };
const drawn = new Map();

function toolPicture(name) {
  if (drawn.has(name)) return drawn.get(name);
  const rows = LOOK[name], w = Math.max(...rows.map((r) => r.length)), c = sheet(w + 2, rows.length + 2), g = c.getContext('2d');
  const at = (color, x, y) => { g.fillStyle = color; g.fillRect(x + 1, y + 1, 1, 1); };
  const each = (job) => rows.forEach((row, y) => [...row].forEach((key, x) => key !== ' ' && job(key, x, y)));
  each((_, x, y) => { for (const [i, j] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) at(INK, x + i, y + j); });
  each((key, x, y) => at(INKS[key], x, y));
  drawn.set(name, c);
  return c;
}

/** x is the hand that holds it, y the height of that hand. */
export function drawTool(g, name, x, y, flip) {
  const c = toolPicture(name);
  g.drawImage(c, Math.round(flip ? x - c.width + 2 : x - 2), Math.round(y) - c.height + 3);
}

const SWING_S = 0.75, STRIKE = 0.45;

/** One that does a job strikes, and chips fly from where it hits. t is null while it holds still. */
export function drawHammer(g, x, y, flip, t) {
  const k = t === null ? 0 : (t / SWING_S) % 1, out = (k - STRIKE) / (1 - STRIKE);
  drawTool(g, out > 0 ? 'struck' : 'hammer', x, out > 0 ? y + 2 : y - (k > 0.2 ? 3 : 1), flip);
  if (out <= 0) return;
  const side = flip ? -1 : 1;
  for (let i = 0; i < 5; i++) {
    const px = Math.round(x + side * (7 + (i - 1) * 4 * out * 1.6)), py = Math.round(y - 3 - Math.sin(out * Math.PI) * (7 + (i * 5) % 9) + out * 5);
    g.fillStyle = INK; g.fillRect(px - 1, py - 1, 4, 4);
    g.fillStyle = [gold[4], wood[4], paper[4]][i % 3]; g.fillRect(px, py, 2, 2);
  }
}

// A spot at the lead's desk ------------------------------------------------------

const FRONT = 11, BACK = -34;
const spotsOf = new WeakMap();

/** Ten places at a desk: right beside the lead, where the cord to it shows, on the corners, beside the screen, behind the lead's shoulders and in front of the name plate. */
export function spotsAt(seat) {
  if (spotsOf.has(seat)) return spotsOf.get(seat);
  const { itemX: x, itemY: y, label } = seat, low = label.y + label.h + 19, desk = seat.item === 'desk', out = [];
  const aside = (s) => ({ x: x + s * 45, y: y + FRONT });
  for (const s of desk ? [-1, 1] : []) out.push({ pose: 'stand', x: seat.x + s * 40, y: seat.y + 2, depth: seat.y + 2, flip: s > 0, way: [aside(s)] });
  for (const s of desk ? [1, -1] : []) out.push(
    { pose: 'sit', x: x + s * 29, y: y - 18, depth: y + 0.4, flip: s > 0, way: [aside(s)] },
    { pose: 'look', x: x - s * 31, y: y + 20, depth: y + 20, flip: s < 0, way: [aside(-s)] },
    { pose: 'peek', x: x - s * 26, y: y - 33, depth: y - 1, flip: s < 0, way: [aside(-s), { x: x - s * 45, y: y + BACK }] },
  );
  for (const s of desk ? [1, -1] : [1, -1, 2, -2]) out.push({ pose: 'stand', x: seat.x + s * 20, y: low, depth: low, flip: s > 0, way: [] });
  spotsOf.set(seat, out);
  return out;
}

/** Where a helper stands to hand its lead something. A few can stand there side by side, told apart by `n`. */
export const besideLead = (seat, n = 0) => ({ x: seat.x + 24 + (n % 3) * 9, y: seat.y + 3 - (n % 3) * 6 });

// Papers and the counter -----------------------------------------------------------

const FLIGHT_S = 0.6, ARC = 16, BUMP_S = 0.5;

export class Papers {
  constructor() { this.flying = []; this.landed = new Map(); }

  throwTo(lead, from, to, what = 'paper') { this.flying.push({ lead, from, to, what, t: 0 }); }

  step(dt) {
    for (const p of this.flying) if ((p.t += dt / FLIGHT_S) >= 1) this.landed.set(p.lead, BUMP_S);
    this.flying = this.flying.filter((p) => p.t < 1);
    for (const [lead, left] of this.landed) if (left > dt) this.landed.set(lead, left - dt); else this.landed.delete(lead);
  }

  draw(g) {
    for (const { from, to, t, what } of this.flying) drawTool(g, what, from.x + (to.x - from.x) * t, from.y + (to.y - from.y) * t - Math.sin(t * Math.PI) * ARC, false);
  }
}

// Three wide and five high, one bit a pixel from the top left.
const FONT = {
  0: '75557', 1: '26227', 2: '71747', 3: '71717', 4: '55711', 5: '74717', 6: '74757', 7: '71111', 8: '75757', 9: '75717', '+': '02720',
  b: '44757', y: '55717', e: '75747',
};

function write(g, words, x, y, color) {
  g.fillStyle = color;
  [...words].forEach((letter, n) => [...FONT[letter]].forEach((bits, j) => {
    for (let i = 0; i < 3; i++) if (Number(bits) & (4 >> i)) g.fillRect(x + n * 4 + i, y + j, 1, 1);
  }));
}

export const noteText = (n) => (n > 99 ? '99+' : String(n));

/** Where the note with the count is stuck: on the right drawers. */
export function noteAt(seat, n) {
  const w = noteText(n).length * 4 + 9;
  return { x: seat.itemX + 34 - w, y: seat.itemY - 15, w, h: 12 };
}

/** How many findings this lead's helpers have handed in. `bump` is how lately one landed, 1 to 0. */
export function drawNote(g, seat, n, bump) {
  const { x, y, w, h } = noteAt(seat, n), top = y - Math.round(Math.sin(Math.min(1, bump) * Math.PI) * 3);
  const r = (c, a, b, wide, high) => { g.fillStyle = c; g.fillRect(x + a, top + b, wide, high); };
  r(INK, -1, -1, w + 2, h + 2);
  r(paper[2], 0, 0, w, h); r(paper[4], 0, 0, w, h - 1);
  r(red[2], 0, 0, 2, h);
  r(paper[1], 3, 3, 2, 1); r(paper[1], 3, 5, 2, 1); r(paper[1], 3, 7, 2, 1);
  write(g, noteText(n), x + 7, top + 3, INK);
}

/** Where the crate with finished jobs stands: on the left drawers. */
export const crateAt = (seat, n) => ({ x: seat.itemX - 34, y: seat.itemY - 18, w: n > 1 ? 13 + noteText(n).length * 4 : 13, h: 15 });

/** How many jobs its helpers have done that it was not given yet. */
export function drawCrate(g, seat, n, bump) {
  const { x, y, h } = crateAt(seat, n), up = Math.round(Math.sin(Math.min(1, bump) * Math.PI) * 3);
  g.drawImage(toolPicture('crate'), x, y + h - 13 - up);
  if (n < 2) return;
  const words = noteText(n), wide = words.length * 4 + 3;
  g.fillStyle = INK; g.fillRect(x + 11, y + h - 9 - up, wide + 2, 9);
  g.fillStyle = green[2]; g.fillRect(x + 12, y + h - 8 - up, wide, 7);
  write(g, words, x + 14, y + h - 7 - up, paper[4]);
}

// Moods ----------------------------------------------------------------------------

/** Seconds that each lasts. */
export const MOOD_S = { cheer: 1.7, slump: 2.6 };

/** Sparks that fly off as a cord snaps tight. x and y are where, k runs 0 to 1. */
export function drawSnap(g, x, y, k) {
  const far = 14 + Math.round((1 - (1 - k) ** 2) * 9), arm = k < 0.6 ? 2 : 1;
  for (let i = 0; i < 8; i++) {
    const turn = (i / 8) * Math.PI * 2 + 0.2, px = Math.round(x + Math.cos(turn) * far), py = Math.round(y + Math.sin(turn) * far * 0.8);
    g.fillStyle = INK; g.fillRect(px - arm - 1, py - 1, arm * 2 + 3, 3); g.fillRect(px - 1, py - arm - 1, 3, arm * 2 + 3);
    g.fillStyle = i % 2 ? gold[4] : paper[4]; g.fillRect(px - arm, py, arm * 2 + 1, 1); g.fillRect(px, py - arm, 1, arm * 2 + 1);
  }
}

/** The marks over the head of one that cheers, slumps or says goodbye. x is its middle, y the top of its head. */
export function drawMood(g, kind, x, y, t) {
  if (kind === 'cheer') {
    for (let i = 0; i < 6; i++) {
      const turn = (i / 6) * Math.PI * 2 + 0.3, far = 13 + (Math.floor(t * 9 + i) % 3) * 2;
      const px = Math.round(x + Math.cos(turn) * far), py = Math.round(y + 7 + Math.sin(turn) * far * 0.8);
      g.fillStyle = INK; g.fillRect(px - 1, py - 1, 4, 4);
      g.fillStyle = [gold[3], green[4], paper[4]][i % 3]; g.fillRect(px, py, 2, 2);
    }
  } else if (kind === 'slump') {
    const drip = Math.floor(t * 5) % 6;
    g.fillStyle = INK; g.fillRect(x + 8, y + 2 + drip, 4, 5);
    g.fillStyle = blue[4]; g.fillRect(x + 9, y + 3 + drip, 2, 3);
  } else if (kind === 'bye') {
    const up = Math.floor(t * 3) % 2, left = x + 8, top = y - 13 - up;
    g.fillStyle = INK; g.fillRect(left, top - 1, 17, 12); g.fillRect(left + 1, top - 2, 15, 14); g.fillRect(left, top + 11, 4, 3);
    g.fillStyle = paper[4]; g.fillRect(left + 1, top, 15, 10); g.fillRect(left + 2, top - 1, 13, 12); g.fillRect(left + 1, top + 10, 2, 2);
    write(g, 'bye', left + 3, top + 2, INK);
  }
}
