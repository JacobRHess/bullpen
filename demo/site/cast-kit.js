/*
Drawing toolkit for characters.js and cast-other.js. Nothing here touches the DOM except Pixels.canvas().

SPRITE SPACE is 40 x 48. x mirrors around the line between 19 and 20 (the mirror of x is 39 - x).
Feet end on row 44, row 45 is the ground line. Keep columns 1..38 and rows 1..44 for art so the
outline fits, and keep the head top at row 10 or lower so hats fit above it.

DRAWER SIGNATURE   kind: (r, ctx) => spot | null
  r(x, y, w, h, color)   filled rectangle, whole pixels, later calls paint over earlier ones; color null erases.
                         A color from over() lands only where something is painted already: for lines inside the figure.
  shift(r, dx, dy)       the same r moved. Use it for head and body motion.
  Do not draw outlines around the figure or a ground shadow: stamp() adds both. Interior lines are yours.
  ctx = {
    dir     'n' | 's' | 'e'. West is drawn as east and mirrored, so 'w' never arrives (ctx.mirror is then true).
    pose    stand | walk | type | sit | lean | raise | asleep
    frame   0-based, already wrapped to FRAMES[pose]
    seated  true for all but stand and walk
    shut    eyes closed (asleep, or for a moment in some acts)
    act     null, or a moment within the pose: blink | look0 | look1 | mug | sip | stretch | think | paint0 | paint1
    glance  -1, 0 or 1: where the eyes go
    look    lookFor(id): {accent: 5-step ramp, hat, face, neck, seed}
    m       motion: {body, head, lift: [l, r], stride, arm: [l, r], wave}
              body  add to y for torso and arms    head  add to y for the head
              seated poses are already lowered in both
  }
  spot tells characters.js where to put hats, glasses and scarves, in final (moved) coordinates:
    {top, left, right, neck, eyeY, eyes: [[x, w], ...], ears}
    top    first row of the skull    left, right   first and last+1 column of the skull
    neck   first row under the chin  eyeY, eyes    row and columns of the eyes, [] when facing north
    ears   row where headphone cups go
    eyeH   optional eye height for glasses, default 4      neck: null means no scarf or tie
    accessories need room: 8 rows above top, 3 columns either side of left and right
  Return null when the character already wears its own hat and should get no accessories.

STANDARD FRAME for two-legged characters, before motion
  head x 10..29, y 10..25     torso x 12..27, y 26..36     arms x 8..11 and 28..31     legs y 36..44

EXAMPLE
  robot(r, ctx) {
    const { m, dir } = ctx, b = shift(r, 0, m.body), h = shift(r, 0, m.head);
    legs(r, ctx, { ramp: RAMP.metal, shoe: RAMP.plastic });
    if (armsBehind(ctx)) arms(b, ctx, { ramp: RAMP.metal, hand: RAMP.plastic });
    const torso = () => block(b, 12, 26, 16, 11, RAMP.metal);
    const head = () => { block(h, 10, 10, 20, 16, RAMP.plastic); eyes(h, ctx, { left: 13, right: 25, y: 16 }); };
    if (headBehind(ctx)) { head(); torso(); } else { torso(); head(); }
    if (!armsBehind(ctx)) arms(b, ctx, { ramp: RAMP.metal, hand: RAMP.plastic });
    return standardSpot(ctx);
  }
PREVIEW   stamp(drawer, makeCtx({dir, pose, frame, look}), wear) returns finished Pixels; .canvas(flip) paints them.
*/
import { INK, RAMP } from './palette.js';

export const W = 40, H = 48, FOOT = 45;
export const FRAMES = { stand: 1, walk: 4, type: 2, sit: 2, lean: 2, raise: 2, asleep: 2 };

const mixed = new Map();
/** The outline beside `color` on the side of the light: ink with some of that colour in it. */
export function litEdge(color) {
  if (!mixed.has(color)) {
    const part = (hex, i) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16);
    mixed.set(color, `#${[0, 1, 2].map((i) => Math.round(part(INK, i) + (part(color, i) - part(INK, i)) * 0.3).toString(16).padStart(2, '0')).join('')}`);
  }
  return mixed.get(color);
}
export const over = (color) => `+${color}`;

export class Pixels {
  constructor(w = W, h = H) { this.w = w; this.h = h; this.data = new Array(w * h).fill(null); }

  get(x, y) { return x >= 0 && y >= 0 && x < this.w && y < this.h ? this.data[y * this.w + x] : null; }

  rect(x, y, w, h, color) {
    if (![x, y, w, h].every(Number.isInteger)) throw new Error(`rect needs whole pixels, got ${[x, y, w, h]}`);
    if (color !== null && typeof color !== 'string') throw new Error(`rect needs a colour, got ${color}`);
    const inside = color?.[0] === '+', paint = inside ? color.slice(1) : color;
    for (let j = Math.max(0, y); j < Math.min(this.h, y + h); j++)
      for (let i = Math.max(0, x); i < Math.min(this.w, x + w); i++) if (!inside || this.data[j * this.w + i]) this.data[j * this.w + i] = paint;
  }

  outline() {
    const src = this.data.slice();
    const at = (x, y) => x >= 0 && y >= 0 && x < this.w && y < this.h && src[y * this.w + x];
    for (let y = 0; y < this.h; y++) for (let x = 0; x < this.w; x++) {
      if (at(x, y)) continue;
      const shaded = at(x - 1, y) || at(x, y - 1), lit = at(x, y + 1) || at(x + 1, y);
      if (shaded || lit) this.data[y * this.w + x] = shaded || lit === INK ? INK : litEdge(lit);
    }
    return this;
  }

  canvas(flip = false) {
    const c = document.createElement('canvas');
    c.width = this.w; c.height = this.h;
    const g = c.getContext('2d');
    this.data.forEach((color, i) => {
      if (!color) return;
      const x = i % this.w;
      g.fillStyle = color;
      g.fillRect(flip ? this.w - 1 - x : x, Math.floor(i / this.w), 1, 1);
    });
    return c;
  }
}

export const brush = (px) => (x, y, w, h, color) => px.rect(x, y, w, h, color);
export const shift = (r, dx, dy) => (x, y, w, h, color) => r(x + dx, y + dy, w, h, color);

function motion(dir, pose, f, act) {
  const m = { body: 0, head: 0, lift: [0, 0], stride: 0, arm: [0, 0], wave: 0 };
  if (pose === 'walk') {
    m.body = m.head = f % 2 ? -1 : 0;
    m.lift = [[3, 0], [0, 0], [0, 3], [0, 0]][f];
    m.stride = [4, 0, -4, 0][f];
    m.arm = [[1, -2], [0, 0], [-2, 1], [0, 0]][f];
  } else if (pose !== 'stand') {
    m.body = m.head = 4;
    if (pose === 'type') { m.arm = f ? [0, -2] : [-2, 0]; m.head += f; }
    if (pose === 'sit') { m.head += f; }
    if (pose === 'lean') { m.body += 1; m.head += dir === 'n' ? 3 + f : 1 + f; }
    if (pose === 'raise') { m.wave = f; m.head -= f; }
    if (pose === 'asleep') { m.head += (dir === 'n' ? 4 : 6) - f; m.body += 1 - (dir === 'n' ? f : 0); }
    if (act === 'think') { m.arm = [0, f ? -4 : -6]; m.head = 3; }
    if (act === 'stretch') { m.body -= 2; m.head -= 3 - f; }
    if (act === 'sip') m.head = 3;
  }
  return m;
}

const SHUT = new Set(['blink', 'sip', 'stretch']);
export function makeCtx({ dir = 's', pose = 'stand', frame = 0, look, act = null }) {
  if (!(pose in FRAMES)) throw new Error(`Unknown pose: ${pose}`);
  if (!'nsew'.includes(dir) || dir.length !== 1) throw new Error(`Unknown direction: ${dir}`);
  const mirror = dir === 'w', side = mirror ? 'e' : dir;
  const f = ((Math.floor(frame) % FRAMES[pose]) + FRAMES[pose]) % FRAMES[pose];
  const seated = pose !== 'stand' && pose !== 'walk';
  return { dir: side, mirror, pose, frame: f, look, seated, act, glance: act === 'look0' ? -1 : act === 'look1' ? 1 : 0, shut: pose === 'asleep' || SHUT.has(act), m: motion(side, pose, f, act) };
}

function figure(drawer, ctx, wear) {
  const px = new Pixels();
  const spot = drawer(brush(px), ctx);
  if (spot && wear) {
    const bare = px.data.slice();
    wear(brush(px), spot, ctx);
    if (ctx.pose === 'raise') keepHandClear(px, bare, spot);
  }
  return { px, spot };
}

export function stamp(drawer, ctx, wear) { return figure(drawer, ctx, wear).px.outline(); }

// Asleep at a desk, seen from behind: the head lies on its cheek on folded arms, so one closed eye shows, and the
// desk is in front of the shoulders. The head is the one that faces south, turned by a quarter. A figure that is all
// head passes `wide`, its arm colours {sleeve: [light, face, dark], hand}: it only tips to one side, and its drawer
// leaves out the eye on side ctx.pressed (0 or 1).
export function stampNap(drawer, { look, frame }, wear, wide = null) {
  const front = figure(drawer, { ...makeCtx({ look }), shut: true, pressed: look.seed & 1 }, wear), back = figure(drawer, makeCtx({ dir: 'n', pose: 'sit', look }), null);
  const whole = front.px;
  const skull = front.spot ?? standardSpot({ m: { head: 0, body: 0 } });
  const left = look.seed & 1, neck = 30, rest = neck - 3, out = new Pixels();
  for (let y = neck - frame; y < H; y++) for (let x = 0; x < W; x++) out.rect(x, y, 1, 1, back.px.get(x, y + frame));

  const head = new Pixels(), chin = skull.chin ?? 26, gone = [14, 18, 21, 25];
  const kept = [];
  for (let x = skull.left - 3; x < skull.right + 3; x++) if (!gone.includes(x)) kept.push(x);
  const across = Math.round((chin - skull.top) / 2);
  if (wide) for (let x = 0; x < W; x++) for (let y = 0; y < chin; y++) {
    const color = front.px.get(x, y), tip = Math.floor((left ? W - 1 - x : x) / 8);
    if (color) head.rect(x, rest - 1 - chin + y + tip, 1, 1, color);
  }
  else kept.forEach((x, i) => {
    for (let y = 0; y < chin; y++) {
      const far = chin - across - y, at = left ? 20 - far : 19 + far;
      const color = front.px.get(left ? 39 - x : x, y);
      if (color) head.rect(at, rest + 4 - kept.length + i, 1, 1, color);
    }
  });
  const bare = head.data.slice();
  head.outline();
  const layHead = () => { for (let y = 0; y < rest + 4; y++) for (let x = 0; x < W; x++) if (head.get(x, y)) out.rect(x, y, 1, 1, bare[y * W + x] ?? over(head.get(x, y))); };
  // A figure that is all head is too big to lie behind its arms, so it lies on them.
  if (!wide) layHead();
  const tone = (x, y0, y1) => { for (let y = y0; y <= y1; y++) if (whole.get(x, y)) return whole.get(x, y); return null; };
  const [sleeve, hand] = wide ? [wide.sleeve, wide.hand] : [[tone(8, 29, 35), tone(9, 29, 35), tone(11, 29, 35)], tone(9, 35, 39)],
     long = wide ? 17 : 13, thick = 4;
  for (const x of [20 - long, 20]) {
    out.rect(x - 1, rest - 1, long + 2, thick + 2, over(INK));
    out.rect(x, rest, long, thick, sleeve[1]);
    out.rect(x, rest, long, 1, sleeve[0]);
    out.rect(x, rest + thick - 1, long, 1, sleeve[2]);
    out.rect(x < 20 ? x + long - 3 : x, rest, 3, thick, hand);
  }
  if (wide) layHead();
  return out.outline();
}

// The raised hand means "needs you", so a hat brim must never cover it.
function keepHandClear(px, bare, { top, right }) {
  const isHand = (x, y) => y >= 0 && x < px.w && x >= (y < top ? right - 3 : right) && bare[y * px.w + x];
  for (let y = 0; y < top + 16; y++) for (let x = right - 3; x < px.w; x++) {
    if (!isHand(x, y)) continue;
    px.rect(x, y, 1, 1, bare[y * px.w + x]);
    if (y < top && !isHand(x - 1, y) && px.get(x - 1, y)) px.rect(x - 1, y, 1, 1, INK);
  }
}

// Box lit from the top left: ramp[2] face, light top and left edge, dark bottom and right edge.
// at: base step (default 2). cut: corner pixels removed so the box reads as rounded. lip: rows of bottom shade.
export function block(r, x, y, w, h, ramp, { at = 2, cut = 1, lip = 2 } = {}) {
  const c = (d) => ramp[Math.max(0, Math.min(ramp.length - 1, at + d))];
  for (let i = 0; i < h; i++) {
    const inset = Math.max(0, cut - Math.min(i, h - 1 - i));
    const x0 = x + inset, n = w - inset * 2;
    r(x0, y + i, n, 1, i >= h - lip ? c(-1) : c(0));
    if (i < h - lip) { r(x0, y + i, 1, 1, c(1)); r(x0 + n - 1, y + i, 1, 1, c(-1)); }
  }
  if (h > lip + 1) r(x + cut + (cut ? 0 : 1), y, w - cut * 2 - (cut ? 0 : 1), 1, c(1));
}

// Repeatable texture: n single pixels scattered in a box.
export function speckle(r, x, y, w, h, color, n, seed = 1) {
  let s = seed >>> 0 || 1;
  const next = () => { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; return (s >>> 0); };
  for (let i = 0; i < n; i++) r(x + next() % w, y + next() % h, 1, 1, color);
}

// Checkerboard blend between two shades, for wool, cloth and worn metal.
export function dither(r, x, y, w, h, color, phase = 0) {
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) if ((x + i + y + j + phase) % 2 === 0) r(x + i, y + j, 1, 1, color);
}

// Legs belong to the ground, so pass the unshifted r. ramp and shoe are 5-step ramps.
export function legs(r, ctx, { ramp, shoe, top = 36, w = 5, gap = 4 }) {
  const { dir, m, pose, seated } = ctx;
  if (dir === 'e') {
    if (seated) {
      r(17, 37, 11, 4, ramp[2]); r(17, 37, 11, 1, ramp[3]); r(17, 40, 7, 1, ramp[1]);
      r(24, 41, 4, 2, ramp[1]); r(24, 42, 6, 3, shoe[2]); r(24, 44, 6, 1, shoe[0]);
      return;
    }
    const pass = pose === 'walk' && m.stride === 0;
    const leg = (dx, up, tone) => {
      const x = 17 + dx, knee = Math.round(dx / 2);
      r(17 + knee, top, w, 4, ramp[tone]);
      r(x, top + 3, w, 6 - up, ramp[tone]); r(x, top + 3, 1, 5 - up, ramp[tone + 1]);
      r(x, 42 - up, w + 2, 3, shoe[tone]); r(x, 44 - up, w + 2, 1, shoe[0]);
    };
    leg(pass ? 1 : -m.stride, pass ? 3 : m.stride > 0 ? 1 : 0, 1);
    leg(m.stride, m.stride < 0 ? 1 : 0, 2);
    return;
  }
  [20 - gap / 2 - w, 20 + gap / 2].forEach((x, i) => {
    const up = m.lift[i];
    if (seated && dir === 's') {
      r(x, 38, w, 4, ramp[3]); r(x, 38, w, 1, ramp[4]); r(x, 41, w, 1, ramp[1]);
      r(x - 1 + i, 42, w + 1, 3, shoe[2]); r(x - 1 + i, 42, w + 1, 1, shoe[3]); r(x - 1 + i, 44, w + 1, 1, shoe[0]);
      return;
    }
    r(x, top, w, 7 - up, ramp[2]); r(x, top, 1, 7 - up, ramp[3]); r(x + w - 1, top, 1, 7 - up, ramp[1]);
    r(x, top, w, 1, ramp[1]);
    r(x - 1 + i, 42 - up, w + 1, 3, shoe[2]); r(x - 1 + i, 44 - up, w + 1, 1, shoe[0]);
    if (dir === 's') r(x - 1 + i, 42 - up, w + 1, 1, shoe[3]);
  });
}

// Paint arms before the torso and head when this is true, after them when it is false.
export const armsBehind = (ctx) => ctx.dir === 'n' && ctx.pose !== 'lean' && ctx.pose !== 'stand' && ctx.pose !== 'walk';
// Facing north, a slumped head is further away than the shoulders, so paint it before the torso.
export const headBehind = (ctx) => ctx.dir === 'n' && ctx.pose === 'asleep';

/** A mug of six by six, seen from the front. */
export function mug(r, x, y, ramp) {
  r(x - 1, y - 1, 7, 8, over(INK));
  r(x, y, 5, 6, RAMP.paper[3]); r(x, y, 1, 6, RAMP.paper[4]); r(x + 4, y + 1, 1, 5, RAMP.paper[1]); r(x, y, 5, 1, RAMP.wood[0]); r(x, y + 2, 5, 2, ramp[2]); r(x + 4, y + 2, 1, 2, ramp[1]);
}

// Pass r shifted by m.body. left and right are the first and last+1 torso columns, top the shoulder row,
// headLeft and headRight the skull columns (hands go behind it when leaning). hand is a 5-step ramp.
export function arms(r, ctx, { ramp, hand, left = 12, right = 28, top = 27, w = 4, headLeft = 10, headRight = 30 }) {
  const { dir, pose, m, act } = ctx;
  const limb = (x, y, h, tone = 2) => { r(x, y, w, h, ramp[tone]); r(x, y, 1, h, ramp[tone + 1]); r(x + w - 1, y, 1, h, ramp[tone - 1]); };
  const fist = (x, y, fw = w, fh = 3) => { r(x, y, fw, fh, hand[3]); r(x, y + fh - 1, fw, 1, hand[2]); };
  const hang = (x, d) => { limb(x, top, 8 + d); fist(x, top + 8 + d); };
  if (dir === 'e') {
    const mid = 17;
    if (pose === 'type' || pose === 'sit' || pose === 'asleep') {
      const d = pose === 'type' ? m.arm[1] / 2 : pose === 'asleep' ? 1 : 0;
      limb(mid, top, 5); r(mid, top + 4 + d, 12, 4, ramp[2]); r(mid, top + 4 + d, 12, 1, ramp[3]); r(mid, top + 7 + d, 12, 1, ramp[1]);
      fist(mid + 12, top + 4 + d, 4, 4);
    } else if (pose === 'raise') {
      limb(mid + 2, top - 1, 5); limb(headRight, top - 9, 12); r(mid + 3, top + 1, headRight - mid, 3, ramp[2]);
      fist(headRight - 1 + m.wave * 2, top - 13, w, 4);
    } else if (pose === 'lean') {
      r(headLeft - 3, top - 9, 6, 5, ramp[2]); r(headLeft - 3, top - 9, 6, 1, ramp[3]); r(headLeft - 3, top - 5, 5, 7, ramp[1]);
      fist(headLeft + 2, top - 9, 3, 4);
    } else {
      const s = pose === 'walk' ? -m.stride : 0;
      r(mid - 1, top + 1, 1, 7, over(ramp[1])); limb(mid, top, 5); limb(mid + Math.sign(s), top + 4, 4); fist(mid + s, top + 8);
    }
    return;
  }
  const L = left - w, R = right;
  if (pose === 'stand' || pose === 'walk') { hang(L, m.arm[0]); hang(R, m.arm[1]); return; }
  if (act === 'stretch') {
    [headLeft - 4, headRight].forEach((x, i) => {
      r(i ? R : headLeft - 4, top, i ? headRight + w - R : L + w - headLeft + 4, 4, ramp[2]); limb(x, top - 15, 17); fist(x, top - 18, w, 4);
    });
    return;
  }
  if (pose === 'lean') {
    [[headLeft - 2, headLeft - 4], [headRight, headRight + 2]].forEach(([inner, outer], i) => {
      r(inner, top - 12, 2, 10, ramp[2 - i]); r(outer, top - 9, 2, 5, ramp[3 - i * 2]); r(inner, top - 3, 2, 3, ramp[1]);
    });
    if (dir === 'n') { fist(15, top - 9, 5, 4); fist(20, top - 9, 5, 4); r(19, top - 9, 1, 3, hand[1]); }
    return;
  }
  if (pose === 'raise') {
    const x = Math.max(R, headRight), hx = Math.min(33, x - 1 + m.wave * 4), hy = top - 17 + m.wave;
    r(R, top, x - R + w, 5, ramp[2]); r(R, top + 4, x - R + w, 1, ramp[1]);
    limb(x, top - 6, 8); limb(x + m.wave, top - 12, 7);
    r(hx - 1, hy - 1, 1, 7, over(INK)); r(hx, hy - 2, 5, 1, over(INK));
    fist(hx, hy, 5, 5); r(hx, hy + 5, 4, 1, ramp[1]); [0, 2, 4].forEach((d) => r(hx + d, hy - 1, 1, 1, hand[3]));
    if (dir === 's') { limb(L, top, 6); fist(L + 2, top + 6, w); } else limb(L, top, 7);
    return;
  }
  if (dir === 'n') {
    const reach = pose === 'asleep' ? [1, 1] : m.arm;
    [L, R].forEach((x, i) => {
      const out = i ? x + 1 : x - 1;
      limb(x, top, 6, 2); limb(out, top - 4 + reach[i], 7 - reach[i]);
      fist(out, top - 7 + reach[i]);
    });
    return;
  }
  if (pose === 'asleep') {
    r(L, top + 1, right - left + w * 2, 5, ramp[2]); r(L, top + 1, right - left + w * 2, 1, ramp[3]); r(L, top + 5, right - left + w * 2, 1, ramp[1]);
    fist(left + 1, top + 2, 4); fist(right - 5, top + 2, 4);
    return;
  }
  if (act === 'mug' || act === 'sip') {
    const up = act === 'sip', y = top + (up ? -4 : 2);
    limb(L, top, 7); r(L + 1, top + 5, 6, 3, ramp[2]); fist(L + 6, top + 5);
    limb(R, top, up ? 5 : 7); r(23, y + 3, R - 21, 3, ramp[1]); r(23, y + 3, R - 21, 1, ramp[2]);
    mug(r, 18, y, ctx.look.accent); fist(23, y + 2, 3, 4);
    return;
  }
  const d = pose === 'type' ? m.arm : [0, 0];
  limb(L, top, 7); limb(R, top, 7);
  r(L + 1, top + 5 + d[0], 6, 3, ramp[2]); fist(L + 6, top + 5 + d[0]);
  r(R - 3, top + 5 + d[1], 6, 3, ramp[1]); fist(R - 6, top + 5 + d[1]);
}

// Handles every direction and closed eyes. left and right are the first columns of the two eyes facing south.
// east: how far both slide when facing east. Returns the columns for spot.eyes.
export function eyes(r, ctx, { left, right, y, w = 2, h = 4, color = INK, glint = null, lid = color, east = 3 }) {
  if (ctx.dir === 'n') return [];
  const s = ctx.dir === 'e' ? east : 0;
  const cols = [[left + s + (s ? 1 : 0), w], [right + s, w]];
  for (const [at] of cols) {
    const x = at + ctx.glance;
    if (ctx.shut) { r(x - 1, y + h - 2, w + 2, 1, lid); continue; }
    if (ctx.pose === 'lean') { r(x, y + 1, w, h - 1, color); r(x - 1, y + 1, w + 1, 1, lid); continue; }
    r(x, y, w, h, color);
    if (glint) r(x, y, 1, 1, glint);
  }
  return cols;
}

export function standardSpot(ctx, over = {}) {
  const y = ctx.m.head;
  return { top: 10 + y, left: 10, right: 30, neck: 26 + ctx.m.body, eyeY: 16 + y, ears: 15 + y, eyes: ctx.dir === 'n' ? [] : ctx.dir === 'e' ? [[17, 2], [28, 2]] : [[13, 2], [25, 2]], ...over };
}
