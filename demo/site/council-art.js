// The council chamber: a round table with high seats on a stone dais. Drawing only, no page and no data of its own.
import { drawCharacter } from './characters.js';
import { INK, RAMP, SHADOW } from './palette.js';

const { wood, darkwood, metal, plastic, paper, red, gold, blue } = RAMP;
/** At most this many sit at the table. The panel lists everyone. */
export const MOST_SEATS = 7;
const CROWN_UP = 13;
const TABLE = { y: 38, rx: 45, ry: 12, rim: 6 };
const VELVET = ['#2b1420', '#4a1c2f', '#6d2a40', '#8e3a52'];

const px = (g, c, x, y, w, h) => { g.fillStyle = c; g.fillRect(x, y, w, h); };

/**
 * The seats, of which there are at least five, and which of them `n` members take, in the order of the members.
 * `dx` is from the middle of the table, `foot` below the top of the chamber, `dir` where the seat looks.
 */
export function seating(n) {
  const people = Math.min(n, MOST_SEATS), back = Math.max(3, people - 2), gap = [34, 30, 25][back - 3];
  const row = Array.from({ length: back }, (_, i) => (i - (back - 1) / 2) * gap).map((dx) => ({ dx, foot: 28 + Math.round((dx / 45) ** 2 * 3), dir: 's' }));
  const seats = [...row, { dx: -65, foot: 48, dir: 'e' }, { dx: 65, foot: 48, dir: 'w' }];
  return { seats, taken: { 1: [1], 2: [0, 2], 4: [0, 2, 3, 4] }[people] ?? seats.map((_, i) => i).slice(0, people) };
}

function oval(g, c, cx, cy, rx, ry) {
  g.fillStyle = c;
  for (let j = -ry; j <= ry; j++) { const half = Math.round(rx * Math.sqrt(1 - (j / (ry + 0.5)) ** 2)); g.fillRect(cx - half, cy + j, half * 2, 1); }
}

/** The dais with its carpet. Part of the building, so it is painted once. */
export function paintChamber(g, { x, y, w, h }) {
  const cx = x + w / 2, top = y + 4, tall = h - 10;
  px(g, SHADOW, x + 3, y + h - 3, w - 4, 3);
  // Cut corners, a lit edge at the back and the riser of the step in front.
  for (const [inset, color] of [[0, INK], [1, plastic[3]], [2, plastic[2]]]) {
    px(g, color, x + 4 + inset, top + inset, w - 8 - inset * 2, tall - inset * 2);
    px(g, color, x + inset, top + 4 + inset, w - inset * 2, tall - 8 - inset * 2);
  }
  for (let j = 0; j < tall - 8; j += 8) for (let i = (j / 8) % 2 ? 4 : 12; i < w - 12; i += 16) px(g, '#5e596d', x + i, top + 4 + j, 8, 8);
  px(g, INK, x + 4, top + tall - 1, w - 8, 7);
  px(g, plastic[1], x + 5, top + tall, w - 10, 5);
  px(g, plastic[2], x + 5, top + tall, w - 10, 1);
  for (let i = 18; i < w - 10; i += 18) px(g, plastic[0], x + i, top + tall + 1, 1, 4);
  const mid = y + 40;
  for (const [grow, color] of [[1, INK], [0, gold[1]], [-2, VELVET[1]], [-5, gold[0]], [-6, VELVET[1]]]) oval(g, color, cx, mid, 80 + grow, 25 + grow);
  for (let j = -18; j <= 18; j += 4) for (let i = -70 + (j & 4 ? 0 : 5); i < 70; i += 10) if ((i / 72) ** 2 + (j / 18) ** 2 < 0.9) px(g, VELVET[2], cx + i, mid + j, 3, 1);
}

function throne(g, x, foot, dir, robe) {
  const r = (c, a, b, w, h) => px(g, c, x + a, foot + b, w, h);
  if (dir === 's') {
    r(INK, -16, -43, 32, 42); r(INK, -12, -46, 24, 4); r(INK, -5, -49, 10, 4);
    r(darkwood[2], -15, -42, 30, 40); r(darkwood[3], -15, -42, 30, 1); r(darkwood[2], -11, -45, 22, 4); r(darkwood[4], -11, -45, 22, 1);
    r(darkwood[1], 13, -41, 2, 39); r(darkwood[3], -15, -41, 1, 39);
    r(INK, -12, -40, 24, 34); r(robe[1], -11, -39, 22, 32); r(robe[2], -11, -39, 22, 2); r(robe[2], -11, -39, 2, 32);
    for (const [a, b] of [[-5, -34], [4, -34], [-5, -24], [4, -24]]) r(gold[2], a, b, 2, 2);
    r(gold[2], -4, -48, 8, 3); r(gold[4], -3, -48, 3, 1); r(gold[0], -4, -46, 8, 1);
    for (const a of [-17, 13]) { r(INK, a, -47, 5, 6); r(gold[3], a + 1, -46, 3, 4); r(gold[4], a + 1, -46, 1, 1); }
    r(darkwood[0], -14, -2, 4, 3); r(darkwood[0], 10, -2, 4, 3);
    return;
  }
  // From the side: a tall back, an arm and the seat.
  const s = dir === 'e' ? 1 : -1, f = (c, a, b, w, h) => r(c, s > 0 ? a : -a - w, b, w, h);
  f(INK, -20, -47, 9, 48); f(darkwood[2], -19, -46, 7, 46); f(darkwood[3], -19, -46, 7, 1); f(robe[1], -14, -42, 3, 30); f(robe[2], -14, -42, 3, 1);
  f(INK, -21, -50, 8, 5); f(gold[3], -20, -49, 6, 3); f(gold[4], -20, -49, 2, 1);
  f(INK, -14, -10, 27, 9); f(robe[1], -13, -9, 25, 4); f(robe[2], -13, -9, 25, 1); f(darkwood[2], -13, -5, 25, 3);
  f(INK, 7, -3, 5, 5); f(darkwood[1], 8, -3, 3, 4); f(INK, -19, 0, 7, 2);
}

function table(g, cx, y) {
  const { rx, ry, rim } = TABLE, cy = y + TABLE.y;
  oval(g, SHADOW, cx + 2, cy + rim + 7, rx - 2, 9);
  px(g, INK, cx - 13, cy + 6, 26, 19); px(g, darkwood[1], cx - 12, cy + 6, 24, 18); px(g, darkwood[2], cx - 12, cy + 6, 6, 18); px(g, INK, cx - 17, cy + 21, 34, 5); px(g, darkwood[2], cx - 16, cy + 22, 32, 3);
  for (let j = rim; j >= 0; j--) oval(g, INK, cx, cy + j, rx + 1, ry + 1);
  for (let j = rim; j > 0; j--) oval(g, j > rim - 2 ? wood[0] : wood[1], cx, cy + j, rx, ry);
  oval(g, wood[3], cx, cy, rx, ry); oval(g, wood[2], cx, cy + 1, rx - 1, ry - 1); oval(g, gold[1], cx, cy, rx - 7, ry - 3); oval(g, wood[2], cx, cy, rx - 8, ry - 4);
  for (const [a, b, w] of [[-26, -4, 14], [6, -6, 18], [-12, 5, 20], [16, 3, 12], [-32, 1, 8]]) px(g, wood[1], cx + a, cy + b, w, 1);
}

function flame(g, x, y, t, n) {
  const f = Math.floor(t * 7 + n * 2.3) % 4, lean = [0, 1, 0, -1][f], up = [0, 1, 0, 0][f];
  px(g, gold[1], x - 1, y - 3, 3, 3); px(g, gold[3], x - 1 + (lean > 0 ? 1 : 0), y - 4 - up, 2, 3 + up); px(g, gold[4], x, y - 2, 1, 2); px(g, gold[3], x + lean, y - 6 - up, 1, 2);
}

// A standing candelabra with three arms.
function candelabra(g, x, foot, t, n) {
  const r = (c, a, b, w, h) => px(g, c, x + a, foot + b, w, h);
  r(SHADOW, -5, -1, 12, 3); r(INK, -5, -3, 11, 4); r(gold[1], -4, -2, 9, 2); r(INK, -1, -24, 3, 22); r(gold[2], 0, -24, 1, 22);
  r(INK, -7, -22, 15, 3); r(gold[2], -6, -21, 13, 1);
  for (const [a, b] of [[-6, -22], [0, -26], [6, -22]]) { r(INK, a - 1, b - 6, 3, 7); r(paper[4], a, b - 5, 1, 5); flame(g, x + a, foot + b - 6, t, n + a); }
}

function candle(g, x, y, lit, t, n) {
  px(g, INK, x - 3, y - 1, 7, 3); px(g, gold[2], x - 2, y - 1, 5, 1); px(g, INK, x - 2, y - 8, 5, 7); px(g, paper[4], x - 1, y - 7, 3, 6); px(g, paper[2], x + 1, y - 7, 1, 6);
  if (lit) flame(g, x, y - 8, t, n); else px(g, INK, x, y - 9, 1, 1);
}

/** `bang` runs from 0 to 1 while it strikes three times. */
function gavel(g, x, y, bang) {
  const up = bang > 0 && bang < 1 ? Math.max(0, Math.round(Math.sin(bang * Math.PI * 6) * 6)) : 0, r = (c, a, b, w, h) => px(g, c, x + a, y + b, w, h);
  r(INK, -7, -2, 13, 5); r(darkwood[3], -6, -1, 11, 2); r(darkwood[1], -6, 1, 11, 1);
  r(INK, -6, -10 - up, 11, 8); r(wood[3], -5, -9 - up, 9, 6); r(wood[4], -5, -9 - up, 9, 1); r(gold[3], -3, -9 - up, 1, 6); r(gold[3], 1, -9 - up, 1, 6); r(wood[1], -5, -4 - up, 9, 1);
  r(INK, 4, -8 - up + (up ? 1 : 0), 13, 4); r(wood[2], 5, -7 - up + (up ? 1 : 0), 11, 2); r(wood[4], 5, -7 - up + (up ? 1 : 0), 11, 1);
  if (bang > 0 && bang < 1 && !up) for (const [a, b] of [[-11, -4], [9, -1], [-10, 1]]) r(paper[4], a, b, 3, 1);
}

function ballot(g, x, y, turn) {
  const w = [7, 5, 3, 5][turn % 4], at = Math.round(x - w / 2);
  px(g, INK, at - 1, y - 1, w + 2, 7); px(g, paper[4], at, y, w, 5); if (w > 3) px(g, red[2], at + 1, y + 1, w - 3, 1); if (w > 3) px(g, plastic[3], at + 1, y + 3, w - 2, 1);
}

// Papers lie in front of whoever they are for, one for each first place.
function pile(g, x, y, n) {
  for (let i = 0; i < Math.min(n, 6); i++) { const a = x - 4 + ((i * 5) % 3) - 1, b = y - i * 2; px(g, INK, a - 1, b - 1, 9, 5); px(g, paper[4], a, b, 7, 3); px(g, paper[1], a, b + 2, 7, 1); px(g, red[2], a + 1, b, 3, 1); }
}

function quill(g, x, y, t) {
  const sway = Math.floor(t * 6) % 4, dx = [0, 1, 2, 1][sway];
  px(g, INK, x - 9, y - 1, 17, 7); px(g, paper[4], x - 8, y, 15, 5); for (let i = 0; i < 2; i++) px(g, plastic[2], x - 6, y + 1 + i * 2, 5 + (i ? dx * 2 : 5), 1);
  for (let i = 0; i < 10; i++) { px(g, INK, x + dx + i - 1, y + 1 - i, 4, 1); px(g, i < 3 ? metal[4] : blue[4], x + dx + i, y + 1 - i, 2, 1); }
}

export function crown(g, x, y) {
  const r = (c, a, b, w, h) => px(g, c, x + a, y + b, w, h);
  r(INK, -9, -5, 18, 6); for (const a of [-9, -3, 4]) r(INK, a, -10, 5, 6);
  r(gold[3], -8, -4, 16, 4); for (const [a, b] of [[-8, -7], [-1, -9], [6, -7]]) r(gold[3], a, b, 2, 5);
  r(gold[4], -8, -4, 16, 1); r(gold[1], -8, -1, 16, 1); r(gold[2], -5, -5, 3, 1); r(gold[2], 2, -5, 3, 1);
  r(red[2], -1, -3, 2, 2); r(blue[3], -6, -3, 2, 1); r(blue[3], 4, -3, 2, 1);
}

// How high each kind sits in its picture, so that a crown rests on the head and not on the face.
const HEAD = { claude: 28 }, HEAD_USUAL = 34;
export const headOf = (kind) => HEAD[kind] ?? HEAD_USUAL;
const TUCK = 4;

/**
 * `scene` is what council.js makes of the data: `members` ({kind, look, robe, mood, votes, crown, slump}), `lit`, `writing`, `bang`,
 * and `flights` ({from, to, k}) with members by number and k from 0 to 1. A crown falls while `crown` goes from 0 to 1.
 */
export function drawChamber(g, { x, y, w }, scene, t) {
  const cx = x + w / 2, { members } = scene, { seats, taken } = seating(members.length), at = new Map(taken.map((s, i) => [s, members[i]]));
  const spot = (i) => { const s = seats[taken[i]]; return s && { x: cx + s.dx, y: y + s.foot, s }; };
  candelabra(g, x + 9, y + 24, t, 1); candelabra(g, x + w - 10, y + 24, t, 4);
  seats.forEach((s, i) => { if (s.dir === 's') sit(g, cx, y, s, at.get(i), t); });
  table(g, cx, y);
  const lit = scene.lit, ty = y + TABLE.y;
  candle(g, cx - 24, ty + 1, lit, t, 2); candle(g, cx + 24, ty + 1, lit, t, 5);
  if (scene.writing) quill(g, cx - 2, ty + 3, t); else gavel(g, cx - 1, ty + 7, scene.bang);
  members.forEach((m, i) => {
    const p = spot(i);
    if (!p || !m.votes) return;
    const e = p.s.dir === 's' ? { x: Math.max(cx - 34, Math.min(cx + 34, p.x)) + (Math.abs(p.s.dx) < 5 ? 12 : 0), y: ty - 6 } : { x: p.x + (p.s.dir === 'e' ? 29 : -29), y: ty + 5 };
    pile(g, e.x, e.y, m.votes);
  });
  seats.forEach((s, i) => { if (s.dir !== 's') sit(g, cx, y, s, at.get(i), t); });
  members.forEach((m, i) => {
    const p = spot(i);
    if (p && m.crown > 0) crown(g, p.x, p.y - TUCK - headOf(m.kind) - Math.round((1 - m.crown) * 40) - (m.crown < 1 ? 0 : Math.floor(t * 1.5) % 2));
  });
  for (const f of scene.flights) {
    const a = spot(f.from), b = spot(f.to);
    if (a && b) ballot(g, Math.round(a.x + (b.x - a.x) * f.k), Math.round(a.y - 22 + (b.y + 4 - a.y) * f.k - Math.sin(f.k * Math.PI) * 34), Math.floor(f.k * 14));
  }
}

const POSES = { thinking: ['sit', 0.8], ready: ['raise', 3], judging: ['type', 5], sitting: ['sit', 0.5], out: ['lean', 0.4] };
function sit(g, cx, y, s, m, t) {
  const x = cx + s.dx, foot = y + s.foot;
  throne(g, x, foot, s.dir, m?.robe ?? VELVET);
  if (!m) return;
  const [pose, beat] = POSES[m.mood], frame = Math.floor(t * beat + (m.look.seed % 16) / 8) % 2;
  g.globalAlpha = m.mood === 'out' ? 0.55 : 1;
  drawCharacter(g, { kind: m.kind, look: m.look, dir: s.dir, pose, frame }, x, foot - TUCK);
  g.globalAlpha = 1;
}

/** Light of the candles, drawn on top of the dark. Flat rings, one step each. */
let halo = null;
export function glowChamber(g, { x, y, w }, lit, dark) {
  if (!dark) return;
  if (!halo) {
    halo = Object.assign(document.createElement('canvas'), { width: 80, height: 60 });
    const c = halo.getContext('2d');
    for (const [k, color] of [[1, '#1a0e04'], [0.7, '#2c1908'], [0.4, '#44280c']]) oval(c, color, 40, 30, Math.round(39 * k), Math.round(28 * k));
  }
  g.save();
  g.globalCompositeOperation = 'lighter';
  g.globalAlpha = dark;
  const cx = x + w / 2, spots = [[x + 9, y - 2], [x + w - 10, y - 2], ...(lit ? [[cx - 24, y + 28], [cx + 24, y + 28]] : [])];
  for (const [a, b] of spots) g.drawImage(halo, a - 40, b - 30);
  g.restore();
}

/** Which member is drawn at this point, or -1. */
export function memberAt({ x, y, w }, n, p) {
  const { seats, taken } = seating(n);
  return taken.findLastIndex((s) => Math.abs(p.x - x - w / 2 - seats[s].dx) < 15 && p.y > y + seats[s].foot - 46 && p.y < y + seats[s].foot);
}

/** The tip of a speech bubble's tail, above the head of member number `i`. */
export function mouthOf({ x, y, w }, members, i, crowned) {
  const { seats, taken } = seating(members.length), s = seats[taken[i]];
  return s && { x: x + w / 2 + s.dx, y: y + s.foot - TUCK - headOf(members[i].kind) - 6 - (crowned ? CROWN_UP : 0) };
}
