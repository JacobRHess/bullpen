// Where everybody goes on the family map. No drawing. Whoever has a place keeps it, and no two boxes ever touch.
import { through } from './map-ropes.js';

const GAP_X = 12, GAP_Y = 10, FAMILY_GAP = 40;
const ANGLES = 32, STEP = 12, DOCK_ANGLES = 48, DOCK_STEP = 20;
const THROUGH_BOX = 220, OVER_ROPE = 170, ACROSS_ROPE = 45, CROWD = 16, CROWDED = 70, INWARD = 0.7, CORE = 0.84;
// A fresh family is laid out in each of these ways, and the one that can be shown largest with the fewest tangles is kept.
const SHAPES = [0.7, 0.85, 1, 1.2], TIDINESS = [1, 0.4], TANGLE = 0.012;
// Trying them all takes too long for a large one.
const LARGE = 24, FEW_SHAPES = [0.85, 1, 1.2];
const PLAIN = { shape: 1, tidy: 1 }, ROOM = 0.8;

const apart = (a, b, gx = GAP_X, gy = GAP_Y) => Math.abs(a.x - b.x) >= (a.w + b.w) / 2 + gx || Math.abs(a.y - b.y) >= (a.h + b.h) / 2 + gy;

const side = (a, b, c) => Math.sign((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x));
const crosses = (a, b, c, d) => side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0;
const turn = (a, b) => Math.abs(Math.atan2(Math.sin(a - b), Math.cos(a - b)));

export function edges(boxes) {
  const all = [...boxes];
  if (!all.length) return { x: 0, y: 0, w: 0, h: 0 };
  const x0 = Math.min(...all.map((b) => b.x - b.w / 2)), x1 = Math.max(...all.map((b) => b.x + b.w / 2));
  const y0 = Math.min(...all.map((b) => b.y - b.h / 2)), y1 = Math.max(...all.map((b) => b.y + b.h / 2));
  return { x: (x0 + x1) / 2, y: (y0 + y1) / 2, w: x1 - x0, h: y1 - y0 };
}

export class Chart {
  constructor() { this.at = new Map(); }

  /**
   * nodes: [{id, boss, w, h}], where `boss` is the id of another one in the list, or null for the middle of a family.
   * `aspect` is width through height of the space the map will be looked at in. True if anything changed.
   */
  arrange(nodes, aspect = 1.4) {
    this.nodes = new Map(nodes.map((n) => [n.id, n]));
    this.team = new Map();
    for (const n of nodes) if (n.boss !== null) this.team.set(n.boss, [...(this.team.get(n.boss) ?? []), n]);
    this.aspect = Math.min(2.2, Math.max(0.5, aspect));
    this.way ??= PLAIN;
    this.sizes = new Map();
    let changed = false;
    for (const id of [...this.at.keys()]) if (!this.nodes.has(id)) { this.at.delete(id); changed = true; }
    const heads = nodes.filter((n) => n.boss === null), size = (n) => this.below(n.id);
    for (const n of heads) if (this.at.has(n.id)) changed = this.grow(n) || changed;
    for (const n of heads.filter((x) => !this.at.has(x.id)).sort((a, b) => size(b) - size(a))) { this.dock(n); changed = true; }
    if (this.at.size !== nodes.length) throw new Error(`${nodes.length - this.at.size} of ${nodes.length} have no place on the map`);
    return changed;
  }

  below(id) {
    if (!this.sizes.has(id)) this.sizes.set(id, (this.team.get(id) ?? []).reduce((sum, n) => sum + 1 + this.below(n.id), 0));
    return this.sizes.get(id);
  }

  // Places everybody under `boss` who has no place yet, the biggest teams first.
  grow(boss) {
    const team = [...(this.team.get(boss.id) ?? [])].sort((a, b) => this.below(b.id) - this.below(a.id));
    let changed = false;
    for (const n of team) {
      if (!this.at.has(n.id)) { this.at.set(n.id, this.spot(n, boss, team)); changed = true; }
      changed = this.grow(n) || changed;
    }
    return changed;
  }

  ropes(except) {
    return [...this.at].filter(([id]) => id !== except && this.at.has(this.nodes.get(id).boss)).map(([id, b]) => ({ id, boss: this.nodes.get(id).boss, from: this.at.get(this.nodes.get(id).boss), to: b }));
  }

  get stretch() { return Math.sqrt(this.aspect) * this.way.shape; }

  // How many ropes run over each other or over somebody.
  tangles() {
    const ropes = this.ropes();
    let n = 0;
    ropes.forEach((r, i) => {
      for (const [id, b] of this.at) if (id !== r.id && id !== r.boss && through(r.from, r.to, b, CORE)) n++;
      for (const o of ropes.slice(i + 1)) if (o.boss !== r.boss && o.id !== r.boss && r.id !== o.boss && crosses(r.from, r.to, o.from, o.to)) n++;
    });
    return n;
  }

  // The best free place near its boss: close, on the outside, spread around, and with no rope running over anybody.
  spot(n, boss, team) {
    const { way } = this, here = this.at.get(boss.id), others = [...this.at].filter(([id]) => id !== boss.id).map(([, b]) => b), ropes = this.ropes();
    const above = this.at.get(boss.boss), outward = above && Math.atan2(here.y - above.y, here.x - above.x);
    const mates = team.map((x) => this.at.get(x.id)).filter(Boolean).map((b) => Math.atan2((b.y - here.y) * this.stretch, (b.x - here.x) / this.stretch));
    const fair = (2 * Math.PI) / Math.min(8, team.length + (above ? 1 : 0)), room = Math.sqrt(this.below(n.id) + 1) * (this.below(n.id) ? ROOM : 1);
    const { stretch } = this, w = n.w * room, h = n.h * room, crowd = !this.below(n.id) && team.length > CROWD;
    let best = null, least = Infinity;
    for (let r = STEP * 4; r < least; r += STEP) {
      for (let i = 0; i < ANGLES; i++) {
        const angle = -Math.PI / 2 + (i * 2 * Math.PI) / ANGLES;
        const x = Math.round(here.x + Math.cos(angle) * r * stretch), y = Math.round(here.y + (Math.sin(angle) * r) / stretch);
        if (Math.abs(x - here.x) < (here.w + w) / 2 + GAP_X && Math.abs(y - here.y) < (here.h + h) / 2 + GAP_Y) continue;
        if (others.some((o) => Math.abs(x - o.x) < (o.w + w) / 2 + GAP_X && Math.abs(y - o.y) < (o.h + h) / 2 + GAP_Y)) continue;
        const b = { x, y, w: n.w, h: n.h };
        let cost = r;
        if (above) cost += r * INWARD * (1 - Math.cos(turn(Math.atan2(b.y - here.y, b.x - here.x), outward)));
        for (const m of mates) cost += CROWDED * Math.max(0, 1 - turn(angle, m) / fair) / mates.length;
        if (cost >= least) continue;
        // In a large crowd some ropes have to go round others anyway.
        if (!crowd) for (let j = 0; j < others.length && cost < least; j++) if (through(here, b, others[j], CORE)) cost += THROUGH_BOX * way.tidy;
        if (!crowd) for (let j = 0; j < ropes.length && cost < least; j++) {
          const rope = ropes[j];
          if (rope.boss !== boss.id && rope.id !== boss.id && crosses(here, b, rope.from, rope.to)) cost += ACROSS_ROPE * way.tidy;
          if (through(rope.from, rope.to, b, CORE)) cost += OVER_ROPE * way.tidy;
        }
        if (cost < least) { least = cost; best = b; }
      }
    }
    return best;
  }

  // A family is laid out by itself and then set down, whole, as near to the middle as it fits.
  dock(head) {
    const own = this.lay(head);
    if (!this.at.size) { Object.assign(this, { at: own.at, way: own.way }); return; }
    const shape = edges(own.at.values()), middle = edges(this.at.values()), taken = [...this.families(), ...this.at.values()];
    for (let r = 0; ; r += DOCK_STEP) {
      for (let i = 0; i < DOCK_ANGLES; i++) {
        const angle = (i * 2 * Math.PI) / DOCK_ANGLES, x = middle.x + Math.cos(angle) * r * this.stretch, y = middle.y + (Math.sin(angle) * r) / this.stretch;
        if (taken.some((b) => !apart({ ...shape, x, y }, b, FAMILY_GAP, FAMILY_GAP * 0.7))) continue;
        for (const [id, b] of own.at) this.at.set(id, { ...b, x: Math.round(b.x + x - shape.x), y: Math.round(b.y + y - shape.y) });
        return;
      }
    }
  }

  lay(head) {
    let best = null, most = -Infinity;
    const size = this.below(head.id), all = (shapes, tidiness) => shapes.flatMap((shape) => tidiness.map((tidy) => ({ shape, tidy })));
    const ways = size < 3 ? [PLAIN] : size > LARGE ? all(FEW_SHAPES, [TIDINESS[0]]) : all(SHAPES, TIDINESS);
    for (const way of ways) {
      const own = Object.assign(new Chart(), { nodes: this.nodes, team: this.team, sizes: this.sizes, aspect: this.aspect, way });
      own.at.set(head.id, { x: 0, y: 0, w: head.w, h: head.h });
      own.grow(head);
      const { w, h } = edges(own.at.values()), good = (1000 / Math.max(w / this.aspect, h)) / (1 + own.tangles() * TANGLE);
      if (good > most) { most = good; best = own; }
    }
    return best;
  }

  families() {
    const found = new Map();
    for (const [id, b] of this.at) {
      let top = id;
      while (this.nodes.get(top).boss !== null) top = this.nodes.get(top).boss;
      found.set(top, [...(found.get(top) ?? []), b]);
    }
    return [...found.values()].map(edges);
  }

  /** The nearest one in the direction of an arrow key, or null. */
  next(id, dx, dy) {
    const from = this.at.get(id);
    let best = null, least = Infinity;
    for (const [other, b] of this.at) {
      const along = (b.x - from.x) * dx + (b.y - from.y) * dy, across = Math.abs((b.x - from.x) * dy) + Math.abs((b.y - from.y) * dx);
      if (other === id || along <= 0 || across > along * 2.5) continue;
      const far = along + across * 1.5;
      if (far < least) { least = far; best = other; }
    }
    return best;
  }
}
