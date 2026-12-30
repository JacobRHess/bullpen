import { INK, RAMP, SHADOW } from './palette.js';
import { Pixels, brush } from './cast-kit.js';
import { lookFor } from './characters.js';
import { MOOD_S, Papers, drawHammer, drawMood, drawSnap, drawTool, toolOf } from './chudling-life.js';

// Chudlings: each one is a real running subagent. They burst out of the nest, charge past their lead, then
// roam as a pack and dash off on errands. A released helper settles at the desk of its lead instead.
// When the subagent ends, its chudling runs to its lead, says goodbye and withers away.

const { wood, darkwood, gold, green, metal, paper, red } = RAMP;
export const CHUDLING = 24;
const FOOT = 22, WITHER_S = 5, WAVE_S = 2.5, BYE_S = 12, HOP_S = 0.45, LATCH_S = 0.9, LEASH = 60, FOLLOW_S = 0.7, GRAVITY = 420, FASTEST = 420, CHARGE = 1.9;
// If the page did not look for this long, whoever has gone meanwhile went long ago.
const LONG_GONE_MS = (BYE_S + 3) * 1000;
export const WITHERED = ['#4f4038', '#75635b', '#a08a80', '#b9a79d', '#d0c2b8'];
const cache = new Map();

const PICTURES = 4000;

// No two need look alike, but the colour is always that of the team. Half the width of each row of the body, from the top.
const BODIES = [
  [5, 7, 7, 8, 8, 8, 8, 8, 8, 7, 7, 5],
  [4, 5, 6, 7, 7, 7, 7, 7, 7, 7, 7, 6, 5],
  [6, 8, 9, 9, 9, 9, 9, 9, 8, 6],
  [3, 5, 5, 6, 6, 7, 8, 8, 8, 8, 8, 7, 5],
];
// From column 6, the lowest row right on the head. a to c are the shades of the leaf, y and o those of a bud.
const LEAVES = [
  ['......cccb..', '..cb..bbbbb.', '..bbbaabb...', '.....aa.....', '.....aa.....'],
  ['......ccb...', '.....cbbbb..', '.....bbbba..', '.....abba...', '.....aa.....'],
  ['....ccb.....', '..cbbbbcb...', '..bbaabbbb..', '....aabba...', '.....aa.....'],
  ['.cc......cb.', '.bbc....bbb.', '..bbb..bba..', '....baab....', '.....aa.....'],
  ['.....yyo....', '.....yoo....', '..cb..a.....', '..bbbaa.....', '.....aa.....'],
  ['....cccb....', '...cb..bb...', '...b...ba...', '......aa....', '.....aa.....'],
];
const SMALL_LEAVES = [['.....cc.', '.cb.bbb.', '..baab..'], ['...cb...', '...bbb..', '...aa...'], ['.cb..cb.', '..bbbb..', '...aa...']];
const FACES = [{ eyes: [8, 14], mouth: 'flat' }, { eyes: [9, 13], mouth: 'smile', cheeks: true }, { eyes: [7, 15], mouth: 'smile' }, { eyes: [8, 14], mouth: 'tooth', cheeks: true }];
const kinOf = (seed) => ({ body: seed % BODIES.length, leaf: (seed >>> 4) % LEAVES.length, face: (seed >>> 9) % FACES.length });
const PLAIN = { body: 0, leaf: 0, face: 0 };

function picture(accent, { step = 0, flip = false, eyes = 'open', tiny = false, pose = '', kin = PLAIN, hat = false } = {}) {
  const key = `${accent[2]}|${step}|${flip}|${eyes}|${tiny}|${pose}|${kin.body}${kin.leaf}${kin.face}|${hat}`;
  if (cache.has(key)) return cache.get(key);
  if (cache.size >= PICTURES) cache.clear();
  const px = new Pixels(CHUDLING, CHUDLING), look = { ramp: accent, leaf: accent === WITHERED ? wood : green, step, eyes, pose, kin, hat };
  (tiny ? drawTiny : drawBig)(brush(px), look);
  const c = px.outline().canvas(flip);
  cache.set(key, c);
  return c;
}

function sprout(r, rows, x, y, leaf, sway = 0) {
  const shades = { a: leaf[1], b: leaf[2], c: leaf[3], y: gold[4], o: gold[2] };
  rows.forEach((row, j) => [...row].forEach((key, i) => { if (shades[key]) r(x + i + (j < 3 ? sway : 0), y + j, 1, 1, shades[key]); }));
}

function drawTiny(r, { ramp, leaf, step, eyes, pose, kin }) {
  const run = pose === 'run', air = run && step % 2;
  [8, 13].forEach((x, i) => r(x + (run && !air ? (i === step / 2 ? 2 : -1) : 0), 19, 2, run ? (air ? 1 : 2) : (i + step) % 2 ? 2 : 1, ramp[1]));
  r(8, 12, 8, 7, ramp[2]); r(7, 13, 10, 5, ramp[2]);
  r(8, 12, 7, 1, ramp[4]); r(7, 13, 1, 4, ramp[3]); r(8, 13, 3, 1, ramp[3]); r(16, 14, 1, 4, ramp[1]); r(8, 18, 8, 1, ramp[1]);
  const e = run ? 1 : 0;
  if (eyes === 'open') for (const x of [9, 13]) { r(x + e, 14, 2, 3, INK); r(x + e, 14, 1, 1, '#ffffff'); }
  else if (eyes === 'shut') for (const x of [9, 13]) r(x + e, 15, 2, 1, INK);
  else if (eyes === 'glad') for (const x of [8, 13]) { r(x + 1, 14, 1, 1, INK); r(x, 15, 1, 1, INK); r(x + 2, 15, 1, 1, INK); }
  else if (eyes === 'sad') for (const x of [9, 13]) r(x, 15, 2, 2, INK);
  if (pose === 'cheer' || pose === 'wave') { r(17, 9 + step, 2, 4, ramp[2]); if (pose === 'cheer') r(5, 9 + step, 2, 4, ramp[2]); }
  sprout(r, SMALL_LEAVES[kin.leaf % SMALL_LEAVES.length], 8, 9, leaf, run ? -1 : 0);
}

// Only those that do a job wear one. The tip of the leaf looks out of it.
function hardHat(r, top, leaf, lean) {
  const x = 12 + lean;
  r(x, top - 6, 1, 2, leaf[1]); r(x + 1, top - 6, 2, 1, leaf[2]);
  r(x - 4, top - 3, 8, 1, paper[4]); r(x - 5, top - 2, 10, 2, paper[4]); r(x + 2, top - 3, 2, 3, paper[2]); r(x + 4, top - 2, 1, 2, paper[2]);
  r(x - 1, top - 4, 2, 4, gold[2]); r(x - 7, top, 14, 1, paper[3]); r(x - 7, top + 1, 14, 1, INK);
}

function drawBig(r, { ramp, leaf, step, eyes, pose, kin, hat }) {
  const rows = BODIES[kin.body], half = Math.max(...rows), top = 19 - rows.length, left = 12 - half, right = 11 + half;
  const run = pose === 'run', air = run && step % 2, face = FACES[kin.face];
  // Sitting, the legs hang down and swing. Running, they reach out and are tucked in by turns.
  if (pose === 'sit') [6, 14].forEach((x, i) => r(x + (i === step ? 1 : 0), 18, 3, 5, ramp[1]));
  else if (run) [6, 14].forEach((x, i) => { const ahead = i === (step >> 1); r(x + (air ? 1 : ahead ? 3 : -2), 18, 3, air ? 2 : ahead ? 4 : 3, ramp[air || ahead ? 1 : 0]); });
  else [5, 10, 15].forEach((x, i) => r(x, 18, 3, (i + step) % 2 ? 3 : 2, ramp[1]));

  const lean = (i) => (run && i < rows.length / 2 ? 1 : 0), last = rows.length - 1;
  rows.forEach((h, i) => {
    const x = 12 - h + lean(i), y = top + i;
    r(x, y, h * 2, 1, i === last ? ramp[1] : ramp[2]);
    if (i === 0) { r(x, y, h * 2 - 1, 1, ramp[4]); return; }
    if (i === last) return;
    r(x, y, 1, 1, ramp[i < last - 2 ? 3 : 2]);
    r(x + h * 2 - (i > last - 4 ? 2 : 1), y, i > last - 4 ? 2 : 1, 1, ramp[1]);
  });
  const h1 = rows[1];
  r(13 - h1 + lean(1), top + 1, h1, 1, ramp[3]); r(13 - h1 + lean(1), top + 1, 2, 1, ramp[4]);
  r(8, 15, 8, 2, ramp[3]); r(9, 17, 6, 1, ramp[3]);

  const [L, R] = [left - 2, right + 1];
  if (pose === 'cheer') { r(L, 5 + step, 2, 6, ramp[2]); r(R, 5 + step, 2, 6, ramp[1]); }
  else if (pose === 'slump') { r(L, 15, 2, 4, ramp[2]); r(R, 15, 2, 4, ramp[1]); }
  else if (pose === 'wave') { r(L, step ? 11 : 12, 2, 3, ramp[2]); r(R, 6, 2, 6, ramp[1]); r(Math.min(21, R + step), 4, 2, 3, ramp[2]); }
  else if (run) { r(L, step < 2 ? 10 : 14, 2, 3, ramp[2]); r(R, step < 2 ? 14 : 10, 2, 3, ramp[1]); }
  else { r(L, step ? 11 : 12, 2, 3, ramp[2]); r(R, step ? 13 : 12, 2, 3, ramp[1]); }

  const y = top + (rows.length < 11 ? 2 : 3), [e0, e1] = face.eyes.map((x) => x + (run ? 1 : 0)), mid = (e0 + e1) / 2;
  if (eyes === 'open') for (const x of [e0, e1]) { r(x, y, 2, 4, INK); r(x, y, 1, 1, '#ffffff'); }
  else if (eyes === 'glad') for (const x of [e0 - 1, e1 - 1]) { r(x + 1, y + 1, 2, 1, INK); r(x, y + 2, 1, 1, INK); r(x + 3, y + 2, 1, 1, INK); }
  else if (eyes === 'sad') { for (const x of [e0, e1]) r(x, y + 2, 2, 3, INK); r(e0 - 1, y, 3, 1, ramp[0]); r(e1, y, 3, 1, ramp[0]); r(mid, y + 5, 2, 1, ramp[0]); }
  else if (eyes === 'shut') for (const x of [e0 - 1, e1 - 1]) r(x, y + 2, 4, 1, INK);
  if (eyes === 'glad') { r(mid - 1, y + 4, 4, 1, ramp[0]); r(mid, y + 5, 2, 1, red[3]); }
  else if (eyes === 'open' || eyes === 'shut') {
    r(mid, y + 4, 2, 1, ramp[0]);
    if (face.mouth === 'smile') { r(mid - 1, y + 3, 1, 1, ramp[0]); r(mid + 2, y + 3, 1, 1, ramp[0]); }
    if (face.mouth === 'tooth') { r(mid - 1, y + 4, 4, 1, ramp[0]); r(mid + 1, y + 5, 1, 1, '#ffffff'); }
  }
  if (face.cheeks && eyes !== 'none') { r(e0 - 1, y + 4, 2, 1, red[3]); r(e1 + 1, y + 4, 2, 1, red[3]); }

  if (hat) hardHat(r, top, leaf, run ? 1 : 0);
  else if (pose === 'slump') { r(11, top - 2, 2, 2, leaf[1]); r(13, top - 2, 6, 2, leaf[1]); r(17, top - 1, 3, 3, leaf[2]); }
  else sprout(r, LEAVES[kin.leaf], 6, top - 5, leaf, air ? -1 : 0);
}
export const chudlingPicture = (id, accent, tiny, pose = {}) => picture(accent, { ...pose, tiny, kin: kinOf(lookFor(id).seed) });

// Being carried, thrown, bouncing and getting up again, for chudlings and grown-ups alike.
export const isLoose = (o) => Boolean(o.held || o.flying);
export function lift(o) { Object.assign(o, { held: true, flying: false, z: 0, vz: 0, daze: 0, path: [], wait: 0 }); }
export function carry(o, x, y) { o.x = x; o.y = y; }
export function toss(o, vx, vy) {
  const speed = Math.hypot(vx, vy), k = Math.min(1, FASTEST / (speed || 1));
  Object.assign(o, { held: false, flying: true, bounces: 0, tx: vx * k, ty: vy * k, z: 14, vz: 50 + speed * k * 0.3 });
}
// Counted, because on a slow screen the speed alone may never die down.
const BOUNCES = 4;
/** Moves someone who is off their feet. True while their usual walking has to wait. */
export function tumble(o, dt, { x0, x1, y0, y1 }, landed) {
  if (o.held) return true;
  if (o.flying) {
    o.x += o.tx * dt; o.y += o.ty * dt; o.z += o.vz * dt; o.vz -= GRAVITY * dt;
    if (o.x < x0 || o.x > x1) { o.x = Math.min(x1, Math.max(x0, o.x)); o.tx *= -0.6; }
    if (o.y < y0 || o.y > y1) { o.y = Math.min(y1, Math.max(y0, o.y)); o.ty *= -0.6; }
    if (o.z <= 0) {
      o.z = 0; o.vz *= -0.5; o.tx *= 0.6; o.ty *= 0.6;
      if (++o.bounces >= BOUNCES) { o.flying = false; o.daze = 0.7; }
    }
    return true;
  }
  if (!(o.daze > 0)) return false;
  o.daze -= dt;
  if (o.daze <= 0) landed();
  return true;
}

const between = (a, b) => a + Math.random() * (b - a);
// One that shows no sign of life, or that could not be looked at, stays where it is.
const resting = (c) => c.w.state === 'idle' || Boolean(c.w.stale);

const lengthOf = (path, from) => path.reduce(([sum, at], p) => [sum + Math.hypot(p.x - at.x, p.y - at.y), p], [0, from])[0];

// Straight along its path at an even pace.
function stroll(c, far) {
  while (far > 0 && c.path.length) {
    const to = c.path[0], dx = to.x - c.x, dy = to.y - c.y, d = Math.hypot(dx, dy), go = Math.min(far, d);
    if (Math.abs(dx) > 1) c.flip = dx < 0;
    if (go === d) { c.x = to.x; c.y = to.y; c.path.shift(); } else { c.x += (dx / d) * go; c.y += (dy / d) * go; }
    far -= go;
  }
}

export class Swarm {
  constructor() { this.all = new Map(); this.papers = new Papers(); this.gate = 0; this.born = 0; this.keepOff = null; this.looked = -Infinity; }

  /**
   * `ways` has routeOut(worker), routeBack(chudling), errand(chudling), toward(chudling, boss) and toLead(chudling),
   * which return lists of {x, y}; home(worker): the spots at the desk where it stays, or null; and leadAt(worker):
   * {id, x, y} of the lead at its desk, or null. `reports` is what helpers have handed in: id to {found, failed}.
   */
  sync(workers, { yard, bounds, nest, ways, colourOf, first, still, moved, reports = new Map(), now = Date.now() }) {
    Object.assign(this, { yard, bounds, ways, still });
    const lately = now - this.looked < LONG_GONE_MS;
    this.looked = now;
    const present = new Set(workers.map((w) => w.id));
    let queue = 0;
    for (const w of workers) {
      const known = this.all.get(w.id);
      if (known) {
        if (known.w.activity !== w.activity && !this.still) { known.hop = HOP_S; if (!ways.home(w)) known.rest = Math.min(known.rest, 0.4); }
        if (known.w.helps !== w.helps && !known.inside && !still) { known.w = w; this.go(known, isLoose(known) ? [] : ways.routeBack(known)); known.spot = null; }
        known.w = w;
        this.feel(known, reports.get(w.id)?.found ?? 0);
        if (known.leaving) Object.assign(known, { leaving: false, rest: 1, paper: false, path: [] });
        continue;
      }
      const calm = first || still, n = this.born++, seat = this.place(this.all.size);
      this.all.set(w.id, {
        w, accent: colourOf(w), kin: kinOf(lookFor(w.id).seed), tied: calm ? w.helps : null, latch: 0, boss: null, tiny: false, ...(calm ? seat : { x: nest.x, y: nest.y }), vx: 0, vy: 0, path: calm ? [] : ways.routeOut(w),
        inside: !calm, wait: calm ? 0 : 0.6 + queue++ * 0.16, hop: 0, flip: false, leaving: false, ambling: false, charging: !calm,
        rest: between(1, 7), speed: 120 + ((n * 37) % 60), phase: n * 1.7,
        spot: null, perch: null, settling: false, found: reports.get(w.id)?.found ?? 0, felt: w.step?.id, mood: null, deliver: false, paper: false,
      });
      const c = this.all.get(w.id), spot = calm && this.spotFor(c);
      if (spot) this.settle(c, spot);
    }
    for (const c of this.all.values()) {
      c.boss = this.all.get(c.w.parent) ?? null;
      c.tiny ||= Boolean(c.boss);
    }
    if (queue) this.gate = Math.max(this.gate, 1.6 + queue * 0.16);
    for (const [id, c] of this.all) {
      if (!present.has(id)) {
        if (still || c.inside || !lately || (c.leaving && now - c.leaving > LONG_GONE_MS)) this.all.delete(id);
        else if (!c.leaving) this.part(c, reports.get(id), now);
      } else if (still) {
        const spot = this.spotFor(c);
        if (spot && !isLoose(c)) this.settle(c, spot); else if (moved && !isLoose(c)) Object.assign(c, this.clamp(c));
      } else if (moved && !isLoose(c) && !c.inside && !c.leaving && !c.perch && c.path.length) this.go(c, ways.routeBack(c), true);
    }
  }

  /** An oval {x, y, rx, ry} of the yard where they do not hang about, or null. */
  keepOffFrom(oval) {
    this.keepOff = oval;
    if (oval && this.still) for (const c of this.all.values()) if (!isLoose(c) && !c.perch) Object.assign(c, this.clamp(c));
  }

  /** The desks may have moved or gone, so its spot is looked up each time. */
  spotFor(c) {
    const spots = c.leaving ? null : this.ways.home(c.w);
    if (!spots) return null;
    if (c.spot === null) {
      const taken = new Set([...this.all.values()].filter((o) => o !== c && !o.leaving && o.w.helps === c.w.helps).map((o) => o.spot));
      c.spot = spots.findIndex((_, i) => !taken.has(i));
      if (c.spot < 0) c.spot = this.all.size % spots.length;
    }
    return spots[c.spot % spots.length];
  }

  settle(c, spot) { Object.assign(c, { perch: spot, settling: false, x: spot.x, y: spot.y, vx: 0, vy: 0, flip: spot.flip }); }

  /** Off its spot, if it had one, and along `path`. */
  go(c, path, ambling = false) {
    const off = c.perch ? [...c.perch.way].reverse() : [];
    Object.assign(c, { perch: null, settling: false, delivering: false, path: [...off, ...path], ambling });
  }

  /** What the newest look at it says: something found, a step that went well or badly. */
  feel(c, found) {
    if (found > c.found && !this.still) c.deliver = true;
    c.found = found;
    const { step } = c.w;
    if (!step || step.id === c.felt) return;
    c.felt = step.id;
    if (!this.still && !c.inside && !isLoose(c)) c.mood = { kind: step.mood === 'pass' ? 'cheer' : 'slump', left: MOOD_S[step.mood === 'pass' ? 'cheer' : 'slump'] };
  }

  /** It has ended: off to its lead, with whatever it has not handed in yet. */
  part(c, report, now) {
    c.paper = c.deliver || (report?.found ?? 0) > c.found;
    c.failed = Boolean(report?.failed);
    const boss = c.boss && !c.boss.leaving && !c.boss.inside ? c.boss : null;
    this.go(c, boss ? this.ways.toward(c, boss) : this.ways.toLead(c));
    Object.assign(c, { leaving: now, bye: BYE_S, wither: WITHER_S, mood: null, deliver: false, held: false, flying: false, daze: 0, z: 0, vx: 0, vy: 0 });
    c.pace = Math.max(c.speed * 1.2, lengthOf(c.path, c) / (BYE_S - WITHER_S - WAVE_S));
  }

  handOver(c) {
    const lead = this.ways.leadAt(c.w);
    if (lead) this.papers.throwTo(lead.id, { x: c.x, y: c.y - 24 }, { x: lead.x, y: lead.y }, bringsOf(c));
    Object.assign(c, { deliver: false, delivering: false, paper: false });
  }

  farewell(c, dt) {
    c.bye -= dt;
    if (c.bye > WITHER_S) {
      if (c.path.length) stroll(c, c.pace * dt);
      if (!c.path.length && c.paper) this.handOver(c);
      return;
    }
    c.path = [];
    c.wither = c.bye;
    if (c.bye <= 0) this.all.delete(c.w.id);
  }

  place(i) {
    const { x, y, w, h } = this.yard, cols = Math.max(1, Math.floor((w - 20) / 26));
    return { x: x + 16 + (i % cols) * 26, y: y + 26 + ((Math.floor(i / cols) * 24) % Math.max(1, h - 26)) };
  }

  clamp({ x, y }) {
    const { yard, keepOff: k } = this;
    if (k) {
      const dx = (x - k.x) / k.rx, dy = (y - k.y) / k.ry, far = Math.hypot(dx, dy);
      if (far < 1) { x = k.x + (far ? dx / far : 1) * k.rx; y = k.y + (far ? dy / far : 0) * k.ry; }
    }
    return { x: Math.min(yard.x + yard.w - 12, Math.max(yard.x + 12, x)), y: Math.min(yard.y + yard.h, Math.max(yard.y + 18, y)) };
  }

  /** Sends everyone who can run along `lap`. Returns how many. */
  stampede(lap) {
    let n = 0;
    for (const c of this.all.values()) {
      if (c.leaving || isLoose(c) || resting(c)) continue;
      if (follows(c)) { n++; continue; }
      this.go(c, []);
      Object.assign(c, { path: lap.map((p) => ({ x: p.x + between(-5, 5), y: p.y + between(-5, 5) })), ambling: false, wait: n++ * 0.1, hop: HOP_S });
    }
    return n;
  }

  /** Those with nothing to carry and nobody to follow. */
  free() { return [...this.all.values()].filter((c) => !c.leaving && !c.inside && !isLoose(c) && !(c.daze > 0) && !(c.wait > 0) && !c.deliver && !follows(c) && !c.w.stale); }

  get moving() { return !this.still && this.all.size > 0; }

  step(dt, t, held) {
    this.gate = Math.max(0, this.gate - dt);
    this.papers.step(dt);
    const list = [...this.all.values()], packs = new Map();
    for (const c of list) if (!packs.has(c.w.parent)) packs.set(c.w.parent, packs.size);
    for (const c of list) {
      c.hop = Math.max(0, c.hop - dt);
      c.latch = c.perch && !this.still ? Math.max(0, c.latch - dt) : 0;
      const landed = () => { c.vx = c.vy = 0; if (this.still) Object.assign(c, this.clamp(c)); else if (!c.leaving) this.go(c, this.ways.routeBack(c), true); };
      if (isLoose(c)) Object.assign(c, { perch: null, settling: false, delivering: false, mood: null });
      if (tumble(c, dt, this.bounds, landed) || this.still) continue;
      if (c.leaving) { this.farewell(c, dt); continue; }
      if (c.wait > 0) { c.wait -= dt; if (c.wait <= 0) c.inside = false; continue; }
      if (c.mood && (c.mood.left -= dt) <= 0) c.mood = null;
      const spot = c.perch && this.spotFor(c);
      if (spot) this.settle(c, spot);
      else if (c.perch) { c.spot = null; this.go(c, this.ways.routeBack(c), true); }
      if (c.mood && !c.path.length) { c.vx = c.vy = 0; continue; }
      if ((held.has(c.w.id) && (c.ambling || !c.path.length)) || (resting(c) && !c.path.length) || c.w.stale) { c.vx = c.vy = 0; continue; }
      this.run(c, dt, t, list, packs);
    }
  }

  run(c, dt, t, list, packs) {
    if (c.deliver && !c.delivering) {
      this.go(c, this.ways.toLead(c));
      Object.assign(c, { delivering: true, hop: HOP_S });
    }
    let to = c.path[0], speed = c.delivering ? c.speed * 1.5 : c.charging && c.w.helps ? c.speed * CHARGE : c.speed;
    if (!to) c.charging = false;
    const follow = follows(c), spot = follow ? null : this.spotFor(c);
    if (follow) {
      // The one in front keeps moving, so the way to it is looked up again every now and then.
      const far = Math.hypot(c.boss.x - c.x, c.boss.y - c.y) > LEASH;
      c.rest = Math.min(c.rest, FOLLOW_S) - dt;
      if (!far) c.path = [];
      else if (!to || c.rest <= 0) Object.assign(c, { path: this.ways.toward(c, c.boss), rest: FOLLOW_S });
      to = c.path[0];
      speed = Math.max(speed, c.boss.speed) * 1.4;
    }
    if (to) {
      if (Math.hypot(to.x - c.x, to.y - c.y) < 9) { c.path.shift(); if (!c.path.length) c.ambling = false; return; }
    } else if (c.delivering) {
      this.handOver(c);
      Object.assign(c, { hop: HOP_S, rest: between(2, 5) });
      return;
    } else if (spot && !c.perch) {
      if (c.settling) {
        const joins = c.tied !== c.w.helps;
        this.settle(c, spot);
        Object.assign(c, { hop: joins ? 0 : HOP_S, latch: joins ? LATCH_S : 0, tied: c.w.helps, rest: between(12, 28) });
      }
      else Object.assign(c, { settling: true, path: spot.way.map((p) => ({ ...p })), ambling: true });
      return;
    } else if (follow) {
      const side = c.phase % 2 - 1;
      to = { x: c.boss.x + (c.boss.flip ? 1 : -1) * 21, y: c.boss.y + side * 12 };
    } else {
      c.rest -= dt;
      if (c.rest <= 0) { this.go(c, this.ways.errand(c), true); Object.assign(c, { rest: this.ways.home(c.w) ? between(15, 40) : between(2, 9), hop: HOP_S }); return; }
      if (c.perch) return;
      const { x, y, w, h } = this.yard, k = packs.get(c.w.parent);
      const cx = x + w * (0.5 + 0.36 * Math.sin(t * 0.23 + (k * 2 * Math.PI) / packs.size)), cy = y + h * (0.6 + 0.2 * Math.sin(t * 0.41 + k));
      const spin = t * (k % 2 ? -0.9 : 0.9) + c.phase, reach = 20 + (c.phase * 13) % 46;
      to = { x: cx + Math.cos(spin) * reach * 1.7, y: cy + Math.sin(spin) * Math.min(reach, h * 0.4) };
      speed *= 0.75;
    }
    let ax = to.x - c.x, ay = to.y - c.y;
    const far = Math.hypot(ax, ay) || 1, ease = Math.min(1, far / 10) / far;
    ax *= ease; ay *= ease;
    // On a path they squeeze past each other, in the open they keep apart.
    const space = c.path.length ? 11 : 21, push = c.path.length ? 0.5 : 1.3;
    for (const o of list) {
      if (o === c || o.wait > 0 || isLoose(o) || o.perch || o.leaving || Math.abs(o.x - c.x) > space) continue;
      const dx = c.x - o.x, dy = c.y - o.y, d = Math.hypot(dx, dy);
      if (d >= space) continue;
      const f = (push * (space - d)) / space;
      ax += (d ? dx / d : Math.cos(c.phase)) * f;
      ay += (d ? dy / d : Math.sin(c.phase)) * f;
    }
    const turn = Math.min(1, dt * 8);
    c.vx += (ax * speed - c.vx) * turn; c.vy += (ay * speed - c.vy) * turn;
    c.x += c.vx * dt; c.y += c.vy * dt;
    if (Math.abs(c.vx) > 6) c.flip = c.vx < 0;
    if (!c.path.length && !follow && !spot) Object.assign(c, this.clamp(c));
  }

  /** Who is drawn later stands in front. One that sits on a desk is in front of it, one that peeks over it behind. */
  depth(c) { return isLoose(c) ? Infinity : c.perch?.depth ?? c.y; }

  draw(g, c, t) {
    if (c.inside) return;
    const strolling = c.leaving && c.path.length, moving = strolling || (!c.perch && Math.hypot(c.vx, c.vy) > 8), beat = Math.floor(t * 15 + c.phase) % 4;
    const pose = isLoose(c) ? '' : c.leaving ? (strolling ? '' : c.failed ? 'slump' : 'wave') : c.mood ? c.mood.kind : c.perch?.pose === 'sit' ? 'sit' : '', shape = pose || (moving && !isLoose(c) ? 'run' : ''), snap = c.latch > 0 ? 1 - c.latch / LATCH_S : null;
    // One that peeks past the screen leans out and back.
    const lean = c.perch?.pose === 'peek' && !resting(c) && !this.still ? [0, 0, 1, 2, 3, 3, 2, 1][Math.floor(t * 3 + c.phase) % 8] * (c.flip ? -1 : 1) : 0;
    const x = Math.round(c.x) - CHUDLING / 2 + lean, y = Math.round(c.y) - FOOT;
    if (c.leaving && c.bye <= WITHER_S) { wither(g, c, x, y); return; }
    const slow = Math.floor(t * 3 + c.phase) % 2, busy = !resting(c) && !this.still;
    const up = isLoose(c) ? Math.round(c.z || 0) : c.hop > 0 ? Math.round(Math.sin((c.hop / HOP_S) * Math.PI) * 10)
      : pose === 'cheer' ? Math.round(Math.abs(Math.sin(t * 9 + c.phase)) * 6) : snap !== null ? leap(snap).up : moving ? (beat % 2) * 2 : 0;
    const step = isLoose(c) ? Math.floor(t * 16) % 2 : moving ? beat : busy && (c.perch || pose) ? slow : 0;
    const eyes = snap > 0.18 || pose === 'cheer' || pose === 'wave' ? 'glad' : pose === 'slump' ? 'sad' : c.daze > 0 || resting(c) || (!moving && (t + c.phase) % 4.3 < 0.2) ? 'shut' : c.perch?.pose === 'look' ? 'none' : 'open';
    if (follows(c)) drawLeash(g, c);
    else if (c.w.helps && c.perch) {
      const lead = this.ways.leadAt(c.w);
      if (lead) drawLine(g, c, { x: lead.x, y: lead.y + 14 }, busy && snap === null ? t : null, snap === null ? {} : leap(snap));
    }
    if (!c.perch || c.perch.pose === 'look' || c.perch.pose === 'stand') {
      g.fillStyle = SHADOW;
      if (c.tiny) g.fillRect(x + 7, y + FOOT - 1, 10, 2); else g.fillRect(x + 4, y + FOOT - 1, 16, 3);
    }
    g.globalAlpha = c.w.stale ? 0.5 : 1;
    const image = picture(c.accent, { step, flip: c.flip && pose !== 'wave', eyes, tiny: c.tiny, pose: shape, kin: c.kin, hat: c.w.doing });
    if (snap === null) g.drawImage(image, x, y - up);
    else {
      const { wide } = leap(snap);
      g.drawImage(image, x - wide / 2, y - up + wide, CHUDLING + wide, CHUDLING - wide);
      if (snap > SNAP_AT) drawSnap(g, x + 12, y + 12, (snap - SNAP_AT) / (1 - SNAP_AT));
    }
    const carries = (c.delivering || c.paper) && !isLoose(c), tool = !carries && !c.leaving && !c.mood && !isLoose(c) && toolOf(c.w);
    if (carries) drawTool(g, bringsOf(c), x + (c.flip ? 5 : 19), y - up + 4, c.flip);
    else if (tool === 'hammer') drawHammer(g, x + (c.flip ? 3 : 21), y - up + 14, c.flip, busy && c.perch ? t + c.phase : null);
    else if (tool) drawTool(g, tool, x + (c.flip ? (c.tiny ? 7 : 3) : (c.tiny ? 17 : 21)), y - up + (c.tiny ? 17 : 14) - (busy && !moving ? slow : 0), c.flip);
    if (pose === 'cheer' || pose === 'slump') drawMood(g, pose, x + 12, y - up, t);
    if (pose === 'wave') drawMood(g, 'bye', x + 12, y, t);
    g.globalAlpha = 1;
  }

  at(x, y) {
    const near = [...this.all.values()].filter((c) => !c.leaving && !c.inside).map((c) => [Math.hypot(c.x - x, c.y - (c.tiny ? 6 : 10) - y), c]).filter(([d, c]) => d < (c.tiny ? 10 : 15));
    return near.sort((a, b) => a[0] - b[0])[0]?.[1];
  }
}

const bringsOf = (c) => (c.w.doing ? 'crate' : 'paper');

// One that another subagent started runs behind it, unless that one is on its way out.
const follows = (c) => Boolean(c.boss && !c.boss.leaving && !c.boss.inside);

function drawLeash(g, c) {
  const from = { x: c.x, y: c.y - 8 - (c.z || 0) }, to = { x: c.boss.x, y: c.boss.y - 8 - (c.boss.z || 0) }, long = Math.hypot(to.x - from.x, to.y - from.y);
  if (long > LEASH * 1.5) return;
  drawCord(g, c.accent, from, to, long);
}

// Reaching its agent for the first time: it ducks, throws the cord as it jumps, and lands tied to it. `wide` is how much it is squashed.
const DUCK = 0.18, SNAP_AT = 0.62;
function leap(k) {
  if (k < DUCK) return { up: 0, wide: 4, cord: 0 };
  if (k < SNAP_AT) { const fly = (k - DUCK) / (SNAP_AT - DUCK); return { up: Math.round(Math.sin(fly * Math.PI) * 11), wide: -2, cord: fly }; }
  return { up: 0, wide: k < 0.76 ? 6 : k < 0.86 ? -2 : 0, cord: 1 };
}

/** What ties a helper to the agent it is attached to. While it works, sparks run along it. */
function drawLine(g, c, to, t, { up = 0, cord = 1 } = {}) {
  const from = { x: c.x, y: c.y - 12 - up }, long = Math.hypot(to.x - from.x, to.y - from.y);
  drawCord(g, c.accent, from, to, long, cord);
  if (t === null) return;
  const at = (t * 0.8 + c.phase) % 1, x = Math.round(from.x + (to.x - from.x) * at), y = Math.round(from.y + (to.y - from.y) * at + Math.sin(at * Math.PI) * 4);
  g.fillStyle = INK; g.fillRect(x - 2, y - 2, 6, 6);
  g.fillStyle = gold[4]; g.fillRect(x - 1, y - 1, 4, 4);
}

function drawCord(g, accent, from, to, long, part = 1) {
  for (let d = 6; d < (long - 6) * part; d += 4) {
    const x = Math.round(from.x + ((to.x - from.x) * d) / long), y = Math.round(from.y + ((to.y - from.y) * d) / long + Math.sin((d / long) * Math.PI) * 4);
    g.fillStyle = INK; g.fillRect(x, y, 2, 3);
    g.fillStyle = accent[3]; g.fillRect(x, y, 2, 2);
  }
}

// Pales, droops and shrivels to the floor, then blows off as dust.
function wither(g, c, x, y) {
  const gone = 1 - c.wither / WITHER_S, pale = gone >= 0.15;
  const tall = Math.max(3, Math.round(CHUDLING * (1 - Math.max(0, gone - 0.25) * 1.6))), wide = CHUDLING - Math.round(Math.max(0, gone - 0.5) * 18);
  if (gone < 0.72) g.drawImage(picture(pale ? WITHERED : c.accent, { flip: c.flip, eyes: 'shut', tiny: c.tiny, kin: c.kin }), Math.round(x + (CHUDLING - wide) / 2), y + CHUDLING - tall, wide, tall);
  if (gone < 0.55) return;
  const blow = (gone - 0.55) / 0.45;
  for (let i = 0; i < 16; i++) {
    if (i / 16 < blow - 0.35) continue;
    g.fillStyle = [paper[1], '#a08a80', wood[2]][i % 3];
    g.fillRect(Math.round(x + 5 + ((i * 5) % 14) + blow * (8 + i * 2)), Math.round(y + 20 - ((i * 7) % 6) - blow * (5 + ((i * 5) % 18))), 1 + (i % 2), 1 + (i % 3 ? 0 : 1));
  }
}

/** The gate, x at its middle and y at its foot, 92 wide and 43 high. `gate` is how far it is open, in seconds left. */
export function drawNest(g, x, y, gate, t) {
  const r = (c, a, b, w, h) => { g.fillStyle = c; g.fillRect(x + a, y + b, w, h); };
  r(SHADOW, -44, 1, 92, 4);
  r(INK, -46, -30, 92, 31); r(INK, -37, -38, 74, 10); r(INK, -23, -43, 46, 6);
  r(gold[1], -45, -29, 90, 29); r(wood[3], -36, -37, 72, 9); r(wood[4], -22, -42, 44, 5);
  r(gold[0], -45, -5, 90, 5);
  for (let i = 0; i < 90; i++) {
    const a = -44 + ((i * 29) % 84), b = -36 + ((i * 17) % 34);
    if (Math.abs(a) > 34 && b < -29) continue;
    r([wood[1], gold[4], gold[2], wood[2]][i % 4], a, b, 4 + (i % 4), 1);
  }
  for (let i = 0; i < 7; i++) { r(darkwood[1], -43 + i * 14, -2 - (i % 2) * 2, 7, 1); r(gold[3], -46 + ((i * 31) % 90), -31 + (i % 3) * 9, 3, 1); }
  r(INK, -19, -27, 38, 28); r(darkwood[2], -18, -26, 36, 2); r(darkwood[3], -18, -26, 36, 1); r(darkwood[1], -18, -24, 2, 24); r(darkwood[1], 16, -24, 2, 24);
  r('#110c14', -15, -23, 30, 23);
  if (gate <= 0) for (let i = 0; i < 3; i++) if (Math.floor(t * 0.7 + i * 1.9) % 4) { r(gold[4], -11 + i * 8, -12 + (i % 2) * 5, 1, 3); r(gold[4], -8 + i * 8, -12 + (i % 2) * 5, 1, 3); }
  const drop = Math.round(23 - Math.min(1, gate) * 19);
  for (let i = 0; i < 6; i++) { r(INK, -14 + i * 5, -23, 3, drop); r(metal[3], -14 + i * 5, -23, 2, drop - 1); r(metal[4], -14 + i * 5, -23, 1, drop - 2); }
  r(metal[1], -15, -24 + drop, 30, 2); r(metal[2], -15, -24, 30, 2);
}
