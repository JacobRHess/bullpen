import { INK, RAMP, SHADOW } from './palette.js';
import { CAST_OTHER as OTHER, TEAM_WEAR } from './cast-other.js';
import { W, H, FOOT, block, makeCtx, mug, over, speckle, stamp, stampNap } from './cast-kit.js';

export const CHAR_W = W, CHAR_H = H, CHAR_FOOT = FOOT;

const CREAM = ['#5c5348', '#a39a8b', '#ded5c4', '#f3ecdf', '#fffaf0'];
const ACCENTS = [
  RAMP.red, RAMP.teal, RAMP.violet, RAMP.green,
  ['#1f2d4a', '#2c5c9c', '#3a86cc', '#6fb2e6', '#a3d0f0'],
  ['#6e4315', '#b0691c', '#e09a2c', '#f0b95a', '#f8d99a'],
  ['#571f48', '#94397a', '#d05fa4', '#ea92c4', '#f8c6e0'],
  CREAM,
];
const FELT = ['#1c1a24', '#33303f', '#4c4859', '#6d687c', '#948fa3'];
const STRAW = ['#7a5426', '#a87a3a', '#d3a75c', '#e6c684', '#f4e0b0'];
const GOLD = ['#6e4315', '#a86c22', '#d99a2b', '#ecbb58', '#f8dc98'];
const NAVY = ['#141d33', '#22304f', '#32466f', '#4a6291', '#6f88b4'];

const lit = (r, x, y, w, h, ramp) => {
  r(x, y, w, h, ramp[2]); r(x, y, w, 1, ramp[3]); r(x, y, 1, h, ramp[3]); r(x + w - 1, y, 1, h, ramp[1]);
};
// Paints centred rows, widest-first friendly: each entry is [width, step].
const stack = (r, cx, y, rows, ramp) => rows.forEach(([w, step], i) => {
  const x = cx - Math.floor(w / 2);
  r(x, y + i, w, 1, ramp[step]);
  if (w > 3) { r(x, y + i, 1, 1, ramp[Math.min(4, step + 1)]); r(x + w - 1, y + i, 1, 1, ramp[Math.max(0, step - 1)]); }
});

// Each hat gets the skull box: l and e are its first and last+1 columns, t its top row, c its centre, w its width.
const HATS = {
  none() {},
  headphones(r, { l, e, t, w, c, ears, dir, a }) {
    if (dir === 'e') {
      const x = c - 9;
      r(x + 1, t - 2, 6, 2, FELT[3]); r(x + 1, t - 2, 6, 1, FELT[4]); r(x + 2, t, 3, ears - t, FELT[2]); r(x + 4, t, 1, ears - t, FELT[1]);
      lit(r, x, ears - 1, 7, 8, a); r(x + 2, ears + 1, 3, 4, a[0]); r(x + 2, ears + 1, 1, 1, a[4]);
      return;
    }
    r(l + 1, t - 2, w - 2, 2, FELT[2]); r(l + 1, t - 2, w - 2, 1, FELT[4]);
    r(l - 1, t - 1, 2, ears - t, FELT[2]); r(e - 1, t - 1, 2, ears - t, FELT[1]);
    lit(r, l - 3, ears - 1, 4, 8, a); lit(r, e - 1, ears - 1, 4, 8, a);
    r(l + 1, ears, 1, 6, FELT[0]); r(e - 2, ears, 1, 6, FELT[0]);
  },
  cap(r, { l, e, t, w, c, dir, a }) {
    stack(r, c, t - 5, [[w - 10, 3], [w - 6, 3], [w - 4, 2], [w - 2, 2], [w - 2, 2], [w, 1]], a);
    r(c - 1, t - 6, 2, 1, a[4]);
    if (dir === 'n') { r(c - 4, t - 1, 8, 2, a[0]); r(c - 3, t - 1, 6, 1, INK); return; }
    const x = dir === 'e' ? e - 5 : l + 1, bw = dir === 'e' ? 9 : w - 2;
    r(x, t, bw, 2, a[1]); r(x, t, bw, 1, a[2]); r(x + 1, t + 2, bw - 2, 1, a[0]);
    if (dir === 's') { r(c - 2, t - 4, 4, 3, a[4]); r(c - 1, t - 3, 2, 1, a[1]); }
  },
  beanie(r, { t, w, c, a }) {
    stack(r, c, t - 6, [[w - 10, 3], [w - 6, 3], [w - 4, 2], [w - 2, 2], [w - 2, 1]], a);
    for (let x = c - w / 2 + 3; x < c + w / 2 - 2; x += 3) r(x, t - 4, 1, 3, a[1]);
    r(c - 2, t - 8, 4, 3, RAMP.paper[3]); r(c - 2, t - 8, 2, 1, RAMP.paper[4]); r(c + 1, t - 6, 1, 1, RAMP.paper[2]);
    r(c - w / 2, t - 1, w, 3, a[3]); r(c - w / 2, t + 1, w, 1, a[1]);
    for (let x = c - w / 2 + 1; x < c + w / 2; x += 2) r(x, t - 1, 1, 2, a[4]);
  },
  party(r, { t, c, a }) {
    const other = a === CREAM ? RAMP.red : RAMP.paper;
    [2, 4, 4, 6, 8, 8, 10, 12].forEach((w, i) => stack(r, c, t - 6 + i, [[w, i > 6 ? 1 : 2]], i % 4 < 2 ? a : other));
    r(c - 1, t - 8, 2, 2, GOLD[4]); r(c - 2, t - 7, 4, 1, GOLD[3]);
  },
  bow(r, { t, c, a }) {
    const x = c + 3;
    [[x - 6, 0], [x + 2, 1]].forEach(([bx, side]) => {
      r(bx, t - 5, 4, 6, a[2]); r(bx, t - 5, 4, 1, a[3]); r(bx, t, 4, 1, a[1]);
      r(side ? bx + 4 : bx - 1, t - 4, 1, 4, a[side ? 1 : 3]); r(side ? bx : bx + 2, t - 3, 2, 2, a[1]);
    });
    r(x - 2, t - 4, 4, 4, a[3]); r(x - 2, t - 4, 1, 1, a[4]); r(x - 2, t - 1, 4, 1, a[0]);
  },
  bucket(r, { t, w, c, a }) {
    stack(r, c, t - 5, [[w - 8, 3], [w - 6, 2], [w - 6, 2], [w - 5, 2], [w - 4, 0], [w, 2], [w + 4, 2], [w + 4, 1]], a);
    r(c - w / 2 + 5, t - 3, 1, 1, a[4]); r(c + 3, t - 3, 1, 1, a[4]); r(c - 2, t + 1, 1, 1, a[4]);
  },
  fedora(r, { t, w, c, a }) {
    stack(r, c, t - 6, [[w - 12, 3], [w - 8, 3], [w - 8, 2], [w - 8, 2]], FELT);
    r(c - 1, t - 6, 3, 1, FELT[1]);
    r(c - (w - 8) / 2, t - 2, w - 8, 2, a[2]); r(c - (w - 8) / 2, t - 2, w - 8, 1, a[3]);
    stack(r, c, t, [[w + 4, 3], [w + 2, 1]], FELT);
  },
  cowboy(r, { l, e, t, w, c, a }) {
    const L = RAMP.wood;
    stack(r, c, t - 7, [[w - 14, 3], [w - 9, 3], [w - 8, 2], [w - 8, 2], [w - 8, 2]], L);
    r(c - 1, t - 7, 2, 2, L[1]);
    r(c - (w - 8) / 2, t - 2, w - 8, 1, a[2]); r(c - 1, t - 2, 2, 1, GOLD[3]);
    r(l - 1, t - 1, w + 2, 2, L[2]); r(l - 1, t - 1, w + 2, 1, L[3]); r(l + 2, t + 1, w - 4, 1, L[1]);
    r(l - 3, t - 3, 2, 3, L[3]); r(e + 1, t - 3, 2, 3, L[1]);
  },
  beret(r, { l, t, w, c, a }) {
    stack(r, c, t - 5, [[w - 10, 3], [w - 4, 2], [w, 2], [w + 2, 2], [w + 2, 1], [w - 2, 0]], a);
    r(c, t - 7, 2, 2, a[1]); r(l + 3, t - 4, 5, 1, a[4]); r(l + 2, t - 3, 2, 1, a[3]);
  },
  crown(r, { t, c, a }) {
    const x = c - 8;
    [0, 6, 12].forEach((d, i) => { r(x + d + 1, t - 7 + (i % 2 ? 0 : 1), 2, 2, GOLD[4]); r(x + d, t - 5, 4, 3, GOLD[3]); r(x + d + 3, t - 5, 1, 3, GOLD[1]); });
    r(x, t - 3, 16, 4, GOLD[2]); r(x, t - 3, 16, 1, GOLD[4]); r(x, t, 16, 1, GOLD[1]);
    r(x + 2, t - 2, 2, 2, a[1]); r(x + 7, t - 2, 2, 2, RAMP.red[2]); r(x + 12, t - 2, 2, 2, a[1]);
    r(x + 2, t - 2, 1, 1, a[3]); r(x + 7, t - 2, 1, 1, RAMP.red[4]); r(x + 12, t - 2, 1, 1, a[3]);
  },
  propeller(r, { t, w, c, a, ctx }) {
    stack(r, c, t - 4, [[w - 10, 3], [w - 6, 2], [w - 4, 2], [w - 2, 1], [w, 0]], a);
    r(c - 3, t - 4, 6, 4, RAMP.paper[3]); r(c + 2, t - 3, 1, 3, RAMP.paper[1]);
    r(c - 1, t - 6, 2, 2, FELT[3]);
    if (ctx.pose === 'walk' && ctx.frame % 2) r(c - 3, t - 7, 6, 2, GOLD[2]);
    else { r(c - 7, t - 7, 6, 2, RAMP.red[3]); r(c + 1, t - 7, 6, 2, a[3]); r(c - 1, t - 7, 2, 2, GOLD[3]); }
  },
  wizard(r, { l, t, w, c, a: tone }) {
    const a = tone === CREAM ? NAVY : tone;
    stack(r, c + 1, t - 8, [[3, 2], [5, 3]], a);
    stack(r, c, t - 6, [[6, 2], [8, 2], [10, 2], [12, 2], [14, 2]], a);
    r(c - 7, t - 1, 14, 1, GOLD[2]); r(l - 1, t, w + 2, 2, a[2]); r(l - 1, t, w + 2, 1, a[3]); r(l + 1, t + 1, w, 1, a[0]);
    r(c - 1, t - 5, 1, 3, GOLD[4]); r(c - 2, t - 4, 3, 1, GOLD[4]); r(c + 3, t - 3, 1, 1, GOLD[4]);
  },
  straw(r, { t, w, c, a }) {
    stack(r, c, t - 5, [[w - 10, 4], [w - 8, 3], [w - 8, 2]], STRAW);
    r(c - (w - 8) / 2, t - 2, w - 8, 2, a[2]); r(c - (w - 8) / 2, t - 1, w - 8, 1, a[1]);
    stack(r, c, t, [[w + 4, 3], [w + 4, 2], [w, 1]], STRAW);
    for (let x = c - w / 2; x < c + w / 2; x += 3) r(x, t + 1, 1, 1, STRAW[1]);
  },
  sprout(r, { t, c }) {
    const G = RAMP.green;
    r(c - 1, t - 4, 2, 5, G[2]); r(c - 1, t - 4, 1, 5, G[3]);
    r(c - 6, t - 7, 5, 3, G[3]); r(c - 5, t - 8, 3, 1, G[4]); r(c - 4, t - 5, 3, 1, G[1]);
    r(c + 1, t - 6, 5, 3, G[2]); r(c + 2, t - 7, 3, 1, G[4]); r(c + 1, t - 4, 3, 1, G[1]);
  },
  sweatband(r, { l, e, t, w, dir, a }) {
    r(l, t + 1, w, 3, a[2]); r(l, t + 1, w, 1, a[3]); r(l, t + 3, w, 1, a[1]);
    if (dir === 'n') { const x = Math.floor((l + e) / 2); r(x - 2, t, 4, 5, a[3]); r(x - 3, t + 5, 2, 4, a[2]); r(x + 1, t + 5, 2, 5, a[1]); }
    if (dir === 'e') { r(l - 2, t + 1, 2, 3, a[3]); r(l - 3, t + 4, 2, 3, a[1]); }
  },
};

const FACES = {
  none() {},
  round(r, { eyes, y, h }) { frames(r, eyes, y, h, RAMP.wood[0], true); },
  square(r, { eyes, y, h }) { frames(r, eyes, y, h, INK, false); },
  shades(r, { eyes, y, h, l, e, dir }) {
    const [[x0], [x1, w]] = eyes;
    r(dir === 'e' ? Math.floor((l + e) / 2) - 4 : l, y, (dir === 'e' ? x1 + w : e) - (dir === 'e' ? Math.floor((l + e) / 2) - 4 : l), 1, INK);
    r(x0 - 1, y, x1 + w - x0 + 2, 1, INK);
    eyes.forEach(([x, ew]) => { r(x - 2, y, ew + 4, h, INK); r(x - 1, y + h, ew + 2, 1, INK); r(x - 1, y + 1, 2, 1, FELT[4]); r(x + 1, y + 2, 1, 1, FELT[3]); });
  },
  tinted(r, { eyes, y, h, a }) {
    eyes.forEach(([x, w]) => { r(x - 1, y - 1, w + 2, 1, a[3]); r(x - 1, y + h, w + 2, 1, a[3]); });
    frames(r, eyes, y, h, a[1], false);
  },
};
function frames(r, eyes, y, h, color, rounded) {
  const k = rounded ? 1 : 0;
  eyes.forEach(([x, w]) => {
    r(x - 2 + k, y - 2, w + 4 - k * 2, 1, color); r(x - 2 + k, y + h + 1, w + 4 - k * 2, 1, color);
    r(x - 2, y - 2 + k, 1, h + 4 - k * 2, color); r(x + w + 1, y - 2 + k, 1, h + 4 - k * 2, color);
    r(x - 1, y - 1, 1, 1, RAMP.paper[4]);
  });
  const [x0, w0] = eyes[0], x1 = eyes[1][0];
  if (x1 - x0 - w0 > 4) r(x0 + w0 + 2, y, x1 - x0 - w0 - 4, 1, color);
}

const NECKS = {
  none() {},
  scarf(r, { l, e, w, n, dir, a }) {
    r(l - 1, n, w + 2, 4, a[2]); r(l - 1, n, w + 2, 1, a[3]); r(l - 1, n + 3, w + 2, 1, a[1]);
    for (let x = l + 2; x < e; x += 5) r(x, n, 2, 4, a[4]);
    const x = dir === 'n' ? l + 4 : dir === 'e' ? l : e - 8;
    const len = Math.min(4, 43 - n - 4);
    if (len < 1) return;
    lit(r, x, n + 4, 5, len, a);
    if (len > 2) r(x, n + 6, 5, 1, a[4]);
    [0, 2, 4].forEach((d) => r(x + d, n + 4 + len, 1, 1, a[1]));
  },
  bandana(r, { l, w, c, n, dir, a }) {
    r(l, n, w, 2, a[2]); r(l, n, w, 1, a[3]);
    if (dir === 'n') { r(c - 2, n, 4, 3, a[1]); r(c - 4, n + 3, 2, 3, a[2]); r(c + 2, n + 3, 2, 3, a[1]); return; }
    const x = dir === 'e' ? c + 4 : c;
    stack(r, x, n + 2, [[12, 2], [10, 2], [6, 2], [2, 1]], a); r(x - 3, n + 2, 1, 1, a[4]); r(x + 2, n + 2, 1, 1, a[4]); r(x, n + 4, 1, 1, a[4]);
  },
  bowtie(r, { l, w, c, n, dir, a }) {
    r(l, n, w, 1, a[1]);
    if (dir === 'n') return;
    const x = dir === 'e' ? c + 5 : c;
    r(x - 5, n - 1, 4, 5, a[2]); r(x + 1, n - 1, 4, 5, a[2]); r(x - 5, n - 1, 4, 1, a[3]); r(x + 1, n - 1, 4, 1, a[3]); r(x - 1, n, 2, 3, a[4]); r(x - 5, n + 3, 4, 1, a[1]); r(x + 1, n + 3, 4, 1, a[1]);
  },
  lanyard(r, { l, w, c, n, dir, a }) {
    r(l, n, w, 1, a[2]);
    if (dir === 'n') return;
    const x = dir === 'e' ? c + 5 : c;
    r(x - 3, n + 1, 1, 2, a[2]); r(x + 2, n + 1, 1, 2, a[2]); r(x - 3, n + 3, 6, 5, RAMP.paper[4]); r(x - 3, n + 7, 6, 1, RAMP.paper[1]); r(x - 2, n + 4, 2, 2, a[1]); r(x + 1, n + 4, 1, 1, RAMP.paper[0]); r(x - 3, n + 3, 6, 1, a[3]);
  },
};

function mix(id) {
  let h = 2166136261;
  for (const c of String(id)) h = Math.imul(h ^ c.codePointAt(0), 16777619);
  h ^= h >>> 16; h = Math.imul(h, 0x85ebca6b); h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35);
  return (h ^ (h >>> 16)) >>> 0;
}

const HAT_NAMES = Object.keys(HATS), FACE_NAMES = Object.keys(FACES), NECK_NAMES = Object.keys(NECKS);

export function lookFor(id) {
  const pick = (part, n) => mix(`${part}:${id}`) % n;
  const face = pick('face', 10), neck = pick('neck', 9);
  return {
    accent: ACCENTS[pick('accent', ACCENTS.length)],
    hat: HAT_NAMES[pick('hat', HAT_NAMES.length)],
    face: FACE_NAMES[face] ?? 'none',
    neck: NECK_NAMES[neck] ?? 'none',
    seed: mix(id),
  };
}

function wear(paint, spot, ctx) {
  const r = (x, y, w, h, color) => paint(x, y, w, Math.min(h, FOOT - y), color);
  const { look, dir } = ctx, { left: l, right: e } = spot, t = Math.max(9, spot.top);
  const box = { l, e, t, w: e - l, c: Math.floor((l + e) / 2), n: spot.neck, ears: spot.ears, dir, a: look.team ? [...look.team.slice(1), CREAM[4]] : look.accent, ctx, eyes: spot.eyes, y: spot.eyeY, h: spot.eyeH ?? 4 };
  if (spot.neck !== null) NECKS[look.neck](r, box);
  if (spot.eyes.length === 2) FACES[look.face](r, box);
  HATS[look.hat](r, box);
}

const CLAY = RAMP.clay;

// The Claude critter: one block for head and body, two tall eyes, nub arms, four stubby legs.
function critter(r, ctx, dressed) {
  const { dir, pose, frame, m, seated } = ctx;
  const S = { bw: 26, bh: 20, leg: 8, ew: 3, eh: 7, gap: 6 };
  const breath = pose === 'sit' && frame ? 1 : 0;
  const nap = ctx.shut && !ctx.act, back = pose === 'lean', { act } = ctx;
  let w = S.bw - (dir === 'e' ? 4 : 0), h = S.bh + breath;
  if (pose === 'asleep') { w += 2; h -= 6 - frame; }
  if (back) h -= 1;
  const base = 45 - S.leg + (seated ? 4 : 0) + (pose === 'walk' ? m.body : 0);
  const top = base - h, l = 20 - w / 2, e = l + w, c = 20;

  const lw = 4, y0 = base - 1;
  if (dir === 's' && back) {
    [c - lw - 3, c + 2].forEach((x) => { r(x, base - 1, lw + 1, 46 - base, CLAY[1]); r(x, 41, lw + 1, 4, CLAY[3]); r(x + 1, 42, lw - 1, 2, CLAY[4]); });
  } else {
    const gap = dir === 'e' ? 1 : 2, pair = lw * 2 + gap;
    const xs = [l + 1, l + 1 + lw + gap, e - 1 - pair, e - 1 - lw];
    xs.forEach((x, i) => {
      const phase = i % 2, up = m.lift[phase];
      const dx = dir === 'e' ? Math.round((phase ? 1 : -1) * m.stride * 0.5) : 0;
      const tone = dir === 'e' && !phase ? 1 : 2;
      r(x + dx, y0, lw, 45 - y0 - up, CLAY[tone]); r(x + dx, y0, 1, 45 - y0 - up, CLAY[tone + 1]); r(x + dx + lw - 1, y0, 1, 45 - y0 - up, CLAY[tone - 1]);
      r(x + dx, y0, lw, 2, CLAY[0]); r(x + dx, 44 - up, lw, 1, CLAY[tone - 1]);
    });
  }

  const cloth = dressed ? NAVY : CLAY, aw = 4, mid = top + Math.round(h * 0.5);
  const nub = (x, y, len, hand) => {
    lit(r, x, y, aw, len, cloth); r(x, y + len - 1, aw, 1, cloth[1]);
    if (hand === 'up') { r(x - 1, y - 1, aw + 1, 4, CLAY[3]); r(x - 1, y - 1, aw + 1, 1, CLAY[4]); r(x, y + 3, aw, 1, cloth[0]); }
    if (hand === 'down') { r(x, y + len - 2, aw, 3, CLAY[3]); r(x, y + len, aw, 1, CLAY[1]); }
  };
  const L = l - aw + 1, R = e - 1, al = 7;
  if (dir !== 'e') {
    if (pose === 'stand' || pose === 'walk') { nub(L, mid + m.arm[0], al, 'down'); nub(R, mid + m.arm[1], al, 'down'); }
    else if (pose === 'raise') { nub(L, mid + 1, al, 'down'); nub(R, top + 2, mid - top + 4); nub(R + m.wave * 2, top - 7 + m.wave, 11, 'up'); }
    else if (act === 'stretch') { nub(L, top - 6 + frame, 16, 'up'); nub(R, top - 6 + frame, 16, 'up'); }
    else if (pose === 'lean') {
      [[L, 0], [R, 1]].forEach(([x, i]) => { lit(r, x, top + 1, aw, 9, cloth); r(i ? x + aw : x - 1, top + 3, 1, 5, cloth[i ? 1 : 3]); });
    } else if (dir === 'n') { const k = nap ? [0, 0] : act === 'think' ? [0, frame ? -2 : -3] : m.arm; nub(L - (nap ? 1 : 0), top + (nap ? 1 : 3) + k[0] * 2, al + 2, 'up'); nub(R + (nap ? 1 : 0), top + (nap ? 1 : 3) + k[1] * 2, al + 2, 'up'); }
    else { nub(L, mid + 1, al, null); nub(R, mid + 1, act === 'sip' ? 4 : al, null); }
  }

  block(r, l, top, w, h, CLAY, { cut: 1, lip: 3 });
  const roof = back && dir === 'n' ? 6 : 3;
  r(l + 1, top, w - 2, 1, CLAY[4]); r(l + 1, top + 1, w - 2, roof - 1, CLAY[3]);
  r(e - 3, top + roof, 2, h - roof - 3, CLAY[1]); r(e - 4, top + roof, 1, h - roof - 3, CLAY[2]);
  r(l + 1, top + h - 1, w - 2, 1, CLAY[0]);
  speckle(r, l + 3, top + roof + 1, w - 8, h - roof - 5, CLAY[3], 7, ctx.look.seed | 1);
  if (dir === 'e') { r(l, top + 1, 3, h - 3, CLAY[1]); r(l, top + 1, 3, 2, CLAY[2]); r(e - 3, top + roof, 2, h - roof - 3, CLAY[2]); r(e - 1, top + 2, 1, h - 5, CLAY[3]); }

  const eyeY = top + roof + 3 - (back ? 1 : 0);
  const ex = dir === 'e' ? [c - 0, e - 2 - S.ew] : [c - S.gap - S.ew + 1, c + S.gap - 1];
  if (dir !== 'n') {
    ex.forEach((at, i) => {
      const x = at + ctx.glance;
      if (i === ctx.pressed) return;
      if (nap) { r(x - 1, eyeY + 2, S.ew + 2, 1, INK); r(x - 1, eyeY + 1, 1, 1, INK); r(x + S.ew, eyeY + 1, 1, 1, INK); }
      else if (ctx.shut) r(x - 1, eyeY + 4, S.ew + 2, 1, INK);
      else if (back) { r(x, eyeY + 1, S.ew, 1, INK); r(x - 1, eyeY + 2, 1, 2, INK); r(x + S.ew, eyeY + 2, 1, 2, INK); }
      else { r(x, eyeY, S.ew, S.eh, INK); r(x, eyeY + 1, 1, 2, RAMP.paper[4]); }
    });
    const cheek = eyeY + (nap ? 3 : back ? 5 : S.eh);
    if (cheek < top + h - 2) { r(ex[0] - 3, cheek, 3, 1, CLAY[3]); r(ex[1] + S.ew, cheek, Math.min(3, e - ex[1] - S.ew), 1, CLAY[3]); }
    const mx = Math.floor((ex[0] + ex[1] + S.ew) / 2) - 1;
    const drop = dir === 'e' ? 2 : 0;
    if (pose === 'raise') { const my = eyeY + S.eh - 2 + drop; r(mx - 1, my, 4, 3, CLAY[0]); r(mx, my + 1, 2, 1, RAMP.red[3]); }
    if (act === 'stretch') r(mx - 1, eyeY + 6, 4, 3, CLAY[0]);
    else if (back) { const my = eyeY + 4 + drop / 2; r(mx - 1, my, 1, 1, CLAY[0]); r(mx, my + 1, 2, 1, CLAY[0]); r(mx + 2, my, 1, 1, CLAY[0]); }
  } else if (!dressed) {
    const sy = top + roof + Math.floor((h - roof - 3) / 2), n = nap ? 2 : 3;
    r(c - n, sy, n * 2 + 1, 1, CLAY[4]); r(c, sy - n, 1, n * 2 + 1, CLAY[4]);
    for (let i = 1; i < n; i++) [[-i, -i], [i, -i], [-i, i], [i, i]].forEach(([dx, dy]) => r(c + dx, sy + dy, 1, 1, CLAY[3]));
  }

  const neck = Math.min(eyeY + S.eh + 2, top + h - 4);
  if (dressed) suit(r, { l, e, w, c, top, h, neck, dir });

  if (dir === 'e') {
    const ay = mid + 1, x = c - 4;
    if (pose === 'raise') nub(e - 2 + m.wave * 2, top - 5, mid - top + 9, 'up');
    else if (pose === 'stand' || pose === 'walk') nub(x + Math.sign(-m.stride) * 2, ay, al, 'down');
    else if (pose === 'lean') { lit(r, l - 3, top + 2, 6, aw, cloth); r(l + 2, top + 2, 3, aw, CLAY[3]); }
    else { const d = nap ? 1 : m.arm[1] / 2; lit(r, x, ay + d, e - x + 3, aw, cloth); r(x, ay + d + aw - 1, e - x + 3, 1, cloth[0]); r(e + 2, ay + d, 3, aw, CLAY[3]); r(e + 2, ay + d + aw - 1, 3, 1, CLAY[1]); }
  } else if (dir === 's' && (pose === 'type' || pose === 'sit' || nap)) {
    const ay = Math.min(top + h - 4, mid + 6), k = pose === 'type' ? m.arm : [0, 0];
    const cup = act === 'mug' || act === 'sip';
    [[l + 1, 0], [e - 1 - aw * 2, 1]].forEach(([x, i]) => {
      if (i && cup) return;
      const y = ay + k[i];
      r(x, y - 1, aw * 2, 1, cloth[0]); r(x, y, aw * 2, 3, cloth[2]); r(x, y, aw * 2, 1, cloth[3]); r(x, y + 3, aw * 2, 1, cloth[0]);
      r(i ? x : x + aw + 1, y, aw - 1, 3, CLAY[3]);
    });
    if (cup) {
      const y = act === 'sip' ? eyeY + 6 : ay - 2;
      r(23, y + 2, e - 23, 1, over(cloth[0])); r(23, y + 3, e - 23, 3, cloth[2]); r(23, y + 3, e - 23, 1, cloth[3]); r(23, y + 6, e - 23, 1, over(cloth[0]));
      mug(r, 17, y, ctx.look.accent); r(22, y + 2, 3, 4, CLAY[3]); r(22, y + 5, 3, 1, CLAY[1]);
    }
  }
  return {
    chin: eyeY + S.eh - 1, top, left: l, right: e, neck: dressed || nap ? null : neck, eyeY, eyeH: S.eh, ears: top + Math.round(h * 0.35),
    eyes: dir === 'n' || nap ? [] : ex.map((x) => [x, S.ew]),
  };
}

function suit(r, { l, e, w, c, top, h, neck, dir }) {
  const y = neck - (dir === 'n' ? 5 : 1), d = top + h - y;
  block(r, l, y, w, d, NAVY, { cut: 0, lip: 1 });
  r(l, y, w, 1, NAVY[4]); r(e - 3, y + 1, 2, d - 2, NAVY[1]);
  if (dir === 'n') { r(c, y + 2, 1, d - 2, NAVY[0]); r(c - 5, y, 10, 1, RAMP.paper[4]); return; }
  const x = dir === 'e' ? c + 5 : c, k = 4;
  for (let i = 0; i < Math.min(d, k); i++) { r(x - k + i, y + i, (k - i) * 2, 1, RAMP.paper[4]); r(x - k + i - 1, y + i, 1, 1, NAVY[4]); r(x + k - i, y + i, 1, 1, NAVY[4]); }
  r(x - 1, y, 2, d, RAMP.red[2]); r(x, y + 1, 1, d - 1, RAMP.red[1]); r(x - 1, y, 1, 1, RAMP.red[3]);
  if (dir === 's') r(l + 4, y + 3, 3, 1, RAMP.paper[4]);
}

const CLAUDES = { claude: (r, ctx) => critter(r, ctx, false), 'claude-desktop': (r, ctx) => critter(r, ctx, true) };
const NAP_ARMS = { claude: { sleeve: [CLAY[3], CLAY[2], CLAY[1]], hand: CLAY[3] }, 'claude-desktop': { sleeve: [NAVY[3], NAVY[2], NAVY[1]], hand: CLAY[3] } };
const drawerFor = (kind) => (Object.hasOwn(CLAUDES, kind) ? CLAUDES[kind] : Object.hasOwn(OTHER, kind) ? OTHER[kind] : OTHER.generic);

// Someone with a team wears its colour from head to toe, with a lighter hat.
function teamDye(kind, team) {
  const own = team && (kind === 'claude' ? CLAY : TEAM_WEAR[kind]), swap = new Map(own ? own.map((c, i) => [c, team[i]]) : []);
  return (c) => swap.get(c) ?? c;
}

export function characterPixels(char) {
  const ctx = makeCtx(char), napping = ctx.pose === 'asleep' && ctx.dir === 'n';
  const dye = teamDye(char.kind, char.look.team), base = drawerFor(char.kind), bent = NAP_ARMS[char.kind];
  const drawer = (r, c) => base((x, y, w, h, color) => r(x, y, w, h, dye(color)), c);
  return napping ? stampNap(drawer, ctx, wear, bent && { sleeve: bent.sleeve.map(dye), hand: dye(bent.hand) }) : stamp(drawer, ctx, wear);
}

const CACHE_LIMIT = 4000;
const cache = new Map();

function render(char) {
  const px = characterPixels(char), art = px.canvas(char.dir === 'w');
  if (char.pose !== 'stand' && char.pose !== 'walk') return art;
  const feet = [];
  for (let x = 0; x < W; x++) if (px.get(x, 40) || px.get(x, 43)) feet.push(x);
  const c = document.createElement('canvas');
  c.width = W; c.height = H;
  const g = c.getContext('2d');
  const x0 = Math.max(0, feet[0] - 1), x1 = Math.min(W, feet[feet.length - 1] + 2), flip = char.dir === 'w';
  g.fillStyle = SHADOW;
  [[2, 43], [0, 44], [0, 45], [2, 46]].forEach(([inset, y]) => g.fillRect(flip ? W - x1 + inset : x0 + inset, y, x1 - x0 - inset * 2, 1));
  g.drawImage(art, 0, 0);
  return c;
}

// What someone does within a pose follows from the clock here, because the office only tells one frame from the other.
const calm = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)'), lives = new Map();
const PORTRAIT_MS = 600, STOPPED_MS = 3200, HEARD_MS = 2200, LIVES = 500;

/** The act for this moment, or null. Whoever is stale, drawn once or in a picture that stands still, has none. */
export function actOf({ look, dir, pose, frame }, now) {
  const key = `${dir}|${pose}`, old = lives.get(look.seed), life = old?.key === key ? old : { key, frame, since: now, seen: -Infinity, beat: -Infinity };
  if (old !== life) { if (lives.size >= LIVES) lives.clear(); lives.set(look.seed, life); }
  const shown = now - life.seen < PORTRAIT_MS;
  if (life.frame !== frame) Object.assign(life, { frame, beat: now });
  life.seen = now;
  const t = now - life.since, own = look.seed % 5000, within = (every, from, to) => { const at = (t + own) % every; return at >= from && at < to; };
  const blink = () => (within(3700 + own / 4, 0, 230) ? 'blink' : null);
  if (pose === 'stand') return !shown ? null : dir === 's' || t < HEARD_MS ? blink() : `paint${Math.floor(now / 350) % 2}`;
  if (now - life.beat > STOPPED_MS) return null;
  if (pose === 'type') return within(9000, 0, 1300) ? 'think' : null;
  if (pose === 'lean') return within(17000, 0, 2200) ? 'stretch' : null;
  if (pose !== 'sit') return pose === 'raise' ? blink() : null;
  if (dir === 'n') return within(8000, 0, 1800) ? 'think' : null;
  if (within(13000, 6000, 6500) || within(13000, 7700, 8200)) return 'mug';
  if (within(13000, 6500, 7700)) return 'sip';
  return within(13000, 2000, 3000) ? 'look0' : within(13000, 3000, 3900) ? 'look1' : blink();
}

export function drawCharacter(g, { kind, look, dir = 's', pose = 'stand', frame = 0 }, x, footY) {
  const f = Math.floor(frame) % 4, act = calm?.matches || g.globalAlpha < 1 ? null : actOf({ look, dir, pose, frame: f }, performance.now());
  const key = `${kind}|${dir}|${pose}|${f}|${act}|${look.seed}|${look.accent[2]}|${Boolean(look.team)}|${look.hat}|${look.face}|${look.neck}`;
  let c = cache.get(key);
  if (!c) {
    if (cache.size >= CACHE_LIMIT) cache.clear();
    cache.set(key, c = render({ kind, look, dir, pose, frame: f, act }));
  }
  g.drawImage(c, Math.round(x) - W / 2, Math.round(footY) - FOOT);
}
