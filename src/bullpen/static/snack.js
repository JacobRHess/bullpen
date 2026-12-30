// The breakroom: one small table with one doughnut on it, never two. Two who have nothing to do race for it.
import { INK, RAMP, SHADOW } from './palette.js';
import { MOOD_S, drawMood } from './chudling-life.js';

const FIRST_S = [15, 30], NEXT_S = [180, 360], SMELL_S = [3, 8];
const EAT_S = 3, GIVE_UP_S = 45, REACH = 12;

const between = ([a, b], random) => a + random() * (b - a);

// at(): the foot of the table. guests(): who could come, as {id, x, y, still}. called(runners): they set off,
// or are sent back when their place is gone. felt(id, seconds, kind): how it ended for one.
export class Snack {
  constructor({ at, guests, called, felt, random = Math.random }) {
    Object.assign(this, { at, guests, called, felt, random, out: false, runners: [], wait: between(FIRST_S, random) });
  }

  spot(side) { const { x, y } = this.at(); return { x: x + side * 32, y: y + 1, dir: side < 0 ? 'e' : 'w' }; }

  place(id) { const r = this.runners.find((o) => o.id === id); return r ? this.spot(r.side) : null; }

  step(dt) {
    const guests = new Map(this.guests().map((o) => [o.id, o])), before = this.runners.length;
    this.runners = this.runners.filter((r) => guests.has(r.id) && (r.left -= dt) > 0);
    for (const r of this.runners) {
      const o = guests.get(r.id), to = this.spot(r.side);
      if (r.mood || !o.still || Math.hypot(o.x - to.x, o.y - to.y) > REACH) continue;
      r.mood = this.out ? 'cheer' : 'slump';
      r.left = r.mood === 'cheer' ? EAT_S + MOOD_S.cheer : MOOD_S.slump;
      if (this.out) { this.out = false; this.wait = between(NEXT_S, this.random); }
      this.felt(r.id, r.left, r.mood);
    }
    if (this.runners.length < before) this.called([]);
    if (this.runners.length || (this.wait -= dt) > 0) return;
    if (!this.out) { this.out = true; this.wait = between(SMELL_S, this.random); return; }
    this.wait = between(SMELL_S, this.random);
    const pool = [...guests.keys()];
    for (const side of [-1, 1]) if (pool.length) this.runners.push({ id: pool.splice(Math.floor(this.random() * pool.length), 1)[0], side, left: GIVE_UP_S, mood: '' });
    if (this.runners.length) this.called(this.runners);
  }

  eats(r) { return r.mood === 'cheer' && r.left > MOOD_S.cheer; }

  drawTable(g) {
    const { x, y } = this.at(), r = (c, a, b, w, h) => { g.fillStyle = c; g.fillRect(x + a, y + b, w, h); }, { wood, paper } = RAMP;
    r(SHADOW, -18, -2, 38, 5);
    r(INK, -4, -14, 8, 14); r(wood[1], -3, -14, 6, 12); r(wood[2], -3, -14, 2, 12);
    r(INK, -9, -4, 18, 5); r(wood[1], -8, -3, 16, 3); r(wood[3], -8, -3, 16, 1);
    r(INK, -17, -24, 34, 12); r(INK, -19, -22, 38, 8);
    r(wood[1], -16, -15, 32, 2); r(wood[2], -18, -21, 36, 6); r(wood[3], -16, -23, 32, 8); r(wood[4], -14, -23, 28, 1);
    r(paper[1], -9, -20, 18, 4); r(paper[4], -8, -21, 16, 4); r(paper[3], -5, -20, 10, 2);
    if (this.out) drawDoughnut(g, x, y - 23, 0);
    else { r(wood[4], -3, -20, 1, 1); r(wood[3], 2, -19, 1, 1); r(wood[4], 4, -20, 1, 1); }
  }

  /** What `id` holds or shows over its head. x is its middle, top the top of its head, hands how far below that its hands are. */
  drawOver(g, id, x, top, hands, t) {
    const r = this.runners.find((o) => o.id === id);
    if (!r?.mood) return;
    if (this.eats(r)) drawDoughnut(g, x, top + hands, 1 + Math.floor((1 - (r.left - MOOD_S.cheer) / EAT_S) * 3));
    else drawMood(g, r.mood, x, top, t);
  }
}

const RING = ['..xxxxxxx..', '.xxxxxxxxx.', 'xxxx...xxxx', 'xxxx...xxxx', '.xxxxxxxxx.', '..xxxxxxx..'];

// x is its middle, y its middle too. Every bite takes a piece off the right.
function drawDoughnut(g, x, y, bites) {
  const left = Math.round(x) - 5, top = Math.round(y) - 3, wide = 11 - bites * 3;
  const row = (line, y0, color, grow = 0) => {
    for (let i = 0; i < wide; i++) if (line[i] === 'x') { g.fillStyle = color; g.fillRect(left + i - grow, y0 - grow, 1 + grow * 2, 1 + grow * 2); }
  };
  RING.forEach((line, i) => row(line, top + i, INK, 1));
  row(RING[5], top + 6, INK, 1);
  row(RING[4], top + 5, RAMP.wood[3]); row(RING[5], top + 6, RAMP.wood[2]);
  RING.forEach((line, i) => { if (i < 5) row(line, top + i, i ? '#ec7fb0' : '#ffb3d2'); });
  for (const [a, b, c] of [[2, 1, RAMP.gold[4]], [5, 1, RAMP.teal[4]], [8, 1, RAMP.paper[4]], [1, 3, RAMP.teal[4]], [9, 3, RAMP.gold[4]], [4, 4, RAMP.paper[4]], [7, 4, RAMP.teal[4]]]) if (a < wide) { g.fillStyle = c; g.fillRect(left + a, top + b, 1, 1); }
}
