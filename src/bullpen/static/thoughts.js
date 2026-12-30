// Thought bubbles over the people at work. Every word comes from the server, which reads it from their transcripts.
import { INK, RAMP } from './palette.js';
import { ICON, drawIcon } from './thought-icons.js';
import { ago } from './status.js';
import { keep, kept } from './keep.js';
import { wrap } from './words.js';

const KEEP = 'bullpen-thoughts';
// How long a bubble stays while others are waiting for the space.
const TURN_MS = 5000, TURN_MS_PER_LETTER = 25, ADMIT_MS = 250, POP_MS = 120;
// After this long the next in line gets its place kept free.
const KEEP_FREE_MS = 6000;
// Share of the view that bubbles may cover, and as much again for those who need the user, so that the office stays in sight.
const COVER = 0.18, MARGIN = 4, TRAIL = 16;
// With more people thinking than this, a bubble shows only its picture until somebody looks at it.
const WORDY = 3;
const HEADINGS = { thought: 'Thought', said: 'Said', does: 'Doing now' };
const LOOKS = {
  thought: { face: '#efe9ff', shade: RAMP.violet[4], text: RAMP.violet[0], soft: RAMP.violet[1], cloud: true },
  said: { face: RAMP.paper[4], shade: RAMP.paper[2], text: INK, soft: '#6b5577' },
  does: { face: RAMP.metal[0], shade: RAMP.metal[1], text: RAMP.paper[3], soft: RAMP.metal[4] },
  ask: { face: RAMP.gold[4], shade: RAMP.gold[3], text: INK, soft: RAMP.gold[0] },
  failed: { face: '#ffe3df', shade: RAMP.red[4], text: RAMP.red[0], soft: RAMP.red[1] },
};
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

const shared = (a, b, gap = 0) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) + gap) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) + gap);
// Where a bubble can hang: how far along it the head is, and how much of its height it is pushed up.
const SLOTS = [[0.5, 0], [0.2, 0], [0.8, 0], [0.5, 0.6], [0.2, 0.6], [0.8, 0.6]];

// The puffs from a bubble that was pushed up to the head it belongs to.
const trailOf = (p, box) => ({ x: p.x - TRAIL / 2, y: box.y + box.h, w: TRAIL, h: Math.max(0, p.y - box.y - box.h) });

/**
 * Who has a bubble right now. Nobody's bubble covers another one. If not all of them fit they take turns, and the one
 * who has waited longest is next. Whoever needs the user goes first and stays.
 */
export class Turns {
  constructor() { this.up = new Map(); this.last = new Map(); this.admitted = -Infinity; this.next = null; }

  /**
   * `people` have id, letters, full, urgent, w and h, the head at x and y, and `low`, a y that is below them.
   * `grip` is the box that somebody shown in full had before, under the mouse.
   * `avoid` are places that a bubble covers only if it has to, `taken` are places it never covers. Returns people with `box` and `since`.
   */
  seat(people, { now, width, height, avoid = [], taken = [], still = false, atOnce = false }) {
    const here = new Set(people.map((p) => p.id)), placed = taken.map((box) => ({ id: null, full: true, x: 0, y: 0, box }));
    for (const id of this.up.keys()) if (!here.has(id)) this.up.delete(id);
    for (const id of this.last.keys()) if (!here.has(id)) this.last.delete(id);
    const most = width * height * COVER, left = { yes: most, no: most }, share = (p) => (p.urgent ? 'yes' : 'no');
    let free = null;
    const put = (p, slot, box) => {
      const was = this.up.get(p.id), since = was?.since ?? now;
      this.up.set(p.id, { since, slot });
      if (!p.full) left[share(p)] -= p.w * p.h;
      placed.push({ ...p, box, since });
    };
    for (const p of people.filter((x) => x.full)) {
      const box = this.whole(p, width, height, placed);
      if (!box) continue;
      put(p, 0, box);
      // The mouse is still on the old place, so nobody else may move in there.
      if (p.grip) placed.push({ id: null, full: true, x: p.x, y: p.y, box: p.grip });
    }
    const others = people.filter((p) => !p.full), done = (p) => now - this.up.get(p.id).since > TURN_MS + p.letters * TURN_MS_PER_LETTER;
    const fits = (p) => p.w * p.h + (free && !p.urgent ? free.w * free.h : 0) <= left[share(p)] || !placed.some((x) => !x.full);
    const settle = (p) => {
      const slot = fits(p) && this.slot(p, this.up.get(p.id)?.slot, free ? [...placed, free] : placed, avoid, width, height);
      if (slot) { put(p, slot.n, slot.box); return true; }
      return false;
    };
    const drop = (p) => { this.up.delete(p.id); this.last.set(p.id, now); };
    const up = others.filter((p) => this.up.has(p.id)).sort((a, b) => this.up.get(a.id).since - this.up.get(b.id).since);
    const longest = (a, b) => (this.last.get(a.id) ?? -Infinity) - (this.last.get(b.id) ?? -Infinity);
    const waiting = still ? [] : others.filter((p) => !this.up.has(p.id)).sort((a, b) => !!b.urgent - !!a.urgent || longest(a, b));
    const over = still ? [] : up.filter((p) => done(p) && (!p.urgent || waiting[0]?.urgent));
    for (const p of up) if (p.urgent && !over.includes(p) && !settle(p)) drop(p);
    for (const p of waiting) if (p.urgent) settle(p);
    // Neighbours who come and go at different times would never leave enough room for the next in line.
    const fixed = [...placed], next = waiting.find((p) => !p.urgent && this.slot(p, undefined, fixed, [], width, height));
    if (next?.id !== this.next?.id) this.next = next ? { id: next.id, since: now } : null;
    for (const p of up.filter((x) => !x.urgent)) if (!over.includes(p) && !settle(p)) drop(p);
    if (next && now - this.next.since > KEEP_FREE_MS) free = { ...next, box: this.slot(next, undefined, fixed, avoid, width, height).box };
    if (now - this.admitted >= ADMIT_MS && !still) {
      const queue = waiting.filter((p) => !p.urgent), come = (p) => {
        const kept = free;
        if (free?.id === p.id) free = null;
        const came = settle(p);
        if (!came) free = kept;
        return came;
      };
      // They come up one after another, not all at once, unless nothing may move.
      if (atOnce) queue.forEach(come);
      else if (queue.some(come)) this.admitted = now;
    }
    for (const p of over) if (!settle(p)) drop(p);
    return placed.filter((p) => p.id !== null);
  }

  slot(p, current, placed, avoid, width, height) {
    let best = null;
    for (const n of current === undefined ? SLOTS.keys() : [current, ...SLOTS.keys()]) {
      const [along, up] = SLOTS[n], y = Math.round(p.y - p.h - up * p.h);
      const box = { x: Math.round(clamp(p.x - p.w * along, MARGIN, width - p.w - MARGIN)), y, w: p.w, h: p.h };
      if (y < MARGIN || y + p.h > height || p.x < 0 || p.x > width || p.x < box.x || p.x > box.x + box.w) continue;
      const trail = trailOf(p, box);
      if (placed.some((o) => shared(box, o.box, MARGIN) || shared(trail, o.box) || (!o.full && shared(box, trailOf(o, o.box))))) continue;
      if (n === current) return { n, box };
      const cost = avoid.reduce((sum, r) => sum + shared(box, r) * (r.weight ?? 1), 0) + n * p.w * p.h * 0.02;
      if (!best || cost < best.cost) best = { n, box, cost };
    }
    return best;
  }

  // The one being looked at is always there, whole: above the head, or else beneath the feet.
  whole(p, width, height, placed) {
    const x = Math.round(clamp(p.x - p.w / 2, MARGIN, Math.max(MARGIN, width - p.w - MARGIN)));
    const above = p.y - p.h, below = p.low, most = height - p.h - MARGIN;
    const spots = [above, below, MARGIN].map((y) => ({ x, y: Math.round(clamp(y, MARGIN, Math.max(MARGIN, most))), w: p.w, h: p.h }));
    // Over the place it had when the mouse came to it, or else it would jump away from the mouse.
    const held = p.grip && { ...spots[0], x: Math.round(clamp(clamp(x, p.grip.x + p.grip.w - p.w, p.grip.x), MARGIN, Math.max(MARGIN, width - p.w - MARGIN))), y: Math.round(clamp(p.grip.y + p.grip.h - p.h, MARGIN, Math.max(MARGIN, most))) };
    const roomy = above >= MARGIN ? spots : [spots[1], spots[0], spots[2]];
    // Two can be looked at together, one under the mouse and one selected. The second one steps aside.
    const beside = placed.flatMap(({ box: o }) => [o.x - p.w - MARGIN, o.x + o.w + MARGIN]).filter((a) => a >= MARGIN && a + p.w <= width - MARGIN);
    const all = [...(held ? [held] : []), ...roomy, ...beside.flatMap((a) => spots.map((b) => ({ ...b, x: Math.round(a) }))), ...placed.flatMap(({ box: o }) => [o.y - p.h - MARGIN, o.y + o.h + MARGIN]).filter((b) => b >= MARGIN && b <= most).map((b) => ({ ...spots[0], y: Math.round(b) }))];
    return all.find((box) => !placed.some((o) => shared(box, o.box, MARGIN))) ?? null;
  }
}

// Drawing --------------------------------------------------------------------

const surface = (w, h) => Object.assign(document.createElement('canvas'), { width: w, height: h });

// Bumps all along the edge. Everything here is in art pixels.
function cloud(g, w, h, grow) {
  const r = 5, disc = (x, y, size) => {
    for (let j = -size; j <= size; j++) { const half = Math.floor(Math.sqrt((size + 0.4) ** 2 - j * j)); g.fillRect(x - half, y + j, half * 2 + 1, 1); }
  };
  g.fillRect(r + 1 - grow, r + 1 - grow, w - 2 * r - 2 + grow * 2, h - 2 * r - 2 + grow * 2);
  const across = Math.max(1, Math.round((w - 2 * r - 3) / 9)), down = Math.max(1, Math.round((h - 2 * r - 3) / 9));
  for (let i = 0; i <= across; i++) {
    const x = Math.round(r + 1 + (i * (w - 2 * r - 3)) / across), size = r - 1 + (i % 2) + grow;
    disc(x, r + 1, size); disc(x, h - r - 2, size);
  }
  for (let i = 1; i < down; i++) { const y = Math.round(r + 1 + (i * (h - 2 * r - 3)) / down); disc(r + 1, y, r - 1 + (i % 2) + grow); disc(w - r - 2, y, r - 1 + (i % 2) + grow); }
}
function plate(g, w, h, grow) {
  const a = 1 - grow;
  g.fillRect(a + 2, a, w - 2 * a - 4, h - 2 * a);
  g.fillRect(a + 1, a + 1, w - 2 * a - 2, h - 2 * a - 2);
  g.fillRect(a, a + 2, w - 2 * a, h - 2 * a - 4);
}

function paintBubble({ look, icon, w, h, u, size, blocks, band }) {
  const shape = look.cloud ? cloud : plate, W = Math.ceil(w / u), H = Math.ceil(h / u);
  const low = surface(W, H), g = low.getContext('2d'), face = surface(W, H), f = face.getContext('2d'), mask = surface(W, H);
  g.fillStyle = INK; shape(g, W, H, 1);
  g.fillStyle = look.shade; shape(g, W, H, 0);
  f.fillStyle = look.face; f.translate(0, -1); shape(f, W, H, 0); f.translate(0, 1);
  shape(mask.getContext('2d'), W, H, 0);
  f.globalCompositeOperation = 'destination-in'; f.drawImage(mask, 0, 0);
  g.drawImage(face, 0, 0);
  if (band) {
    g.globalCompositeOperation = 'source-atop';
    g.fillStyle = look.shade; g.fillRect(1, Math.round(band.y / u), W - 2, 1);
    g.globalCompositeOperation = 'source-over';
  }
  for (const i of [icon, band && { kind: band.kind, x: icon.x, y: band.y + band.pad }]) if (i) drawIcon(g, i.kind, Math.round(i.x / u), Math.round(i.y / u));
  const c = surface(W * u, H * u), out = c.getContext('2d');
  out.imageSmoothingEnabled = false;
  out.drawImage(low, 0, 0, W * u, H * u);
  out.textBaseline = 'middle';
  out.font = `${size}px VT323, monospace`;
  for (const { lines, x, y, colour } of blocks) {
    out.fillStyle = colour;
    lines.forEach((line, i) => out.fillText(line, x, Math.round(y + size * 0.9 * (i + 0.5))));
  }
  return c;
}

const lookOf = (t) => (t.kind === 'ask' ? LOOKS.ask : t.kind === 'failed' ? LOOKS.failed : LOOKS[t.by]);

export class Thoughts {
  /** `changed` is called when the office has to be drawn again. */
  constructor(changed) {
    this.turns = new Turns();
    this.pictures = new Map();
    this.boxes = [];
    this.crowded = false;
    this.touched = null;
    this.grip = null;
    this.view = '';
    this.changed = changed;
    this.on = kept(KEEP) !== 'off';
    this.ruler = surface(1, 1).getContext('2d');
  }

  /** The button that turns them on and off, for good. */
  button() {
    const b = document.createElement('button');
    b.id = 'thoughts';
    b.className = 'key';
    b.title = 'Show or hide what everybody is thinking';
    const icon = surface(ICON, ICON), words = document.createElement('span');
    icon.setAttribute('aria-hidden', 'true');
    drawIcon(icon.getContext('2d'), 'think', 0, 0);
    b.append(icon, words);
    const dress = () => { b.setAttribute('aria-pressed', String(this.on)); words.textContent = this.on ? 'Thoughts on' : 'Thoughts off'; };
    b.addEventListener('click', () => {
      this.on = !this.on;
      this.boxes = [];
      if (!keep(KEEP, this.on ? 'on' : 'off')) b.title = 'Show or hide what everybody is thinking. This browser does not let the page remember it';
      dress();
      this.changed();
    });
    dress();
    return b;
  }

  measure(size) {
    this.ruler.font = `${size}px VT323, monospace`;
    return (words) => this.ruler.measureText(words).width;
  }

  /** Whether this one has a bubble now. */
  shows(id) { return this.on && this.boxes.some((b) => b.id === id); }

  /** The finished picture of one bubble. Kept, because drawing text is the slow part. */
  picture(w, full, { s, dpr, width, height, now }) {
    const t = w.thought, zoomed = s / dpr;
    const size = Math.round(clamp(8 * s, 16 * dpr, 21 * dpr)), u = Math.max(1, Math.round(size / 9));
    if (!full && this.crowded && w.state !== 'waiting') return this.small(t, zoomed < 0.8 ? Math.max(1, Math.round(dpr)) : u);
    const age = full && t.at && t.by !== 'does' ? ago(new Date(t.at).getTime(), now) : '';
    const wide = Math.round(Math.min(width - 2 * MARGIN, full ? 360 * dpr : clamp(105 * s, 165 * dpr, 290 * dpr)));
    const key = [size, wide, full, full ? height : '', age, zoomed > 2 ? 4 : zoomed > 1.25 ? 3 : 2, t.kind, t.by, t.text, t.now].join('|');
    const known = this.pictures.get(key);
    if (known) return known;
    const measure = this.measure(size), look = lookOf(t), line = size * 0.9;
    const pad = u * (look.cloud ? 6 : 4), side = pad + u * (ICON + 3), space = wide - side - pad;
    const now2 = full && t.now && t.now !== t.text ? t.now : null;
    const most = full ? Math.max(2, Math.floor((height * 0.9 - 2 * pad) / line) - (now2 ? 4 : 1)) : zoomed > 2 ? 4 : zoomed > 1.25 ? 3 : 2;
    const lines = wrap(t.text, space, most, measure), doing = now2 ? wrap(now2, space, 2, measure) : [];
    const heading = full ? [`${t.kind === 'ask' ? 'Needs you' : HEADINGS[t.by]}${age ? `, ${age} ago` : ''}`] : [];
    const used = Math.max(...[...heading, ...lines, ...doing].map(measure)), w0 = Math.ceil(side + used + pad);
    const head = heading.length * line, body = Math.max(lines.length * line + head, ICON * u);
    const bandPad = u * 3, band = now2 ? { y: Math.round(pad + body + bandPad), pad: bandPad, kind: t.kind } : null;
    const h = Math.ceil((band ? band.y + bandPad + Math.max(doing.length * line, ICON * u) : pad + body) + pad);
    // In full, the words and the step each have a picture. Otherwise the step's picture stands beside the words.
    const main = band && t.by !== 'does' ? (t.by === 'thought' ? 'think' : 'say') : t.kind;
    const top = (count, high) => Math.max(0, (high - count * line) / 2);
    const picture = {
      w: w0, h, letters: lines.join('').length, look, u,
      canvas: paintBubble({
        look, u, size, w: w0, h, band,
        icon: { kind: main, x: pad, y: full ? pad : pad + Math.max(0, (body - ICON * u) / 2) },
        blocks: [
          { lines: heading, x: side, y: pad, colour: look.soft },
          { lines, x: side, y: pad + head + top(lines.length, body - head), colour: look.text },
          ...(band ? [{ lines: doing, x: side, y: band.y + bandPad + top(doing.length, ICON * u), colour: look.soft }] : []),
        ],
      }),
    };
    if (this.pictures.size > 150) this.pictures.clear();
    this.pictures.set(key, picture);
    return picture;
  }

  small(t, u) {
    const look = lookOf(t), key = ['small', t.kind, t.by, u].join('|'), known = this.pictures.get(key);
    if (known) return known;
    const pad = u * (look.cloud ? 4 : 3), side = ICON * u + 2 * pad;
    const picture = { w: side, h: side, letters: 0, look, u, canvas: paintBubble({ look, u, size: u, w: side, h: side, blocks: [], icon: { kind: t.kind, x: pad, y: pad } }) };
    this.pictures.set(key, picture);
    return picture;
  }

  /**
   * `people` are {w, x, top, low} in office pixels, `avoid` rectangles in office pixels. `from` is the office point in the
   * corner of the view and `s` its scale. `looked` are the ids of the ones under the mouse and selected.
   * `taken` are the boxes on the canvas where somebody speaks.
   * `foot` is the strip at the bottom of the view that belongs to the buttons.
   */
  draw(out, people, { from, s, dpr, looked, avoid, taken = [], still, calm, now, foot }) {
    if (!this.on) return;
    const { width } = out.canvas, height = out.canvas.height - foot, at = performance.now(), seen = [];
    const view = [from.x, from.y, s, width, height].join();
    if (view !== this.view || looked[0] !== this.touched) this.grip = null;
    this.view = view;
    const inView = [];
    for (const p of people) {
      const { w } = p, full = looked.includes(w.id);
      if (!w.thought || w.stale !== undefined || !(full || w.state === 'working' || w.state === 'waiting')) continue;
      const x = (p.x - from.x) * s, top = (p.top - from.y) * s;
      if (x >= 0 && x <= width && top >= 0 && top <= height) inView.push({ p, w, full, x, top });
    }
    // One more or one less must not make all of them change back and forth.
    const many = inView.filter(({ w }) => w.state === 'working').length;
    this.crowded = many > WORDY || (this.crowded && many === WORDY);
    for (const { p, w, full, x, top } of inView) {
      const picture = this.picture(w, full, { s, dpr, width, height, now });
      // Room for the arrow over somebody who is picked.
      const gap = Math.max(full ? 15 * s : 6 * s, picture.u * (picture.look.cloud ? 11 : 6));
      seen.push({ id: w.id, x, y: top - gap, head: top, low: (p.low - from.y) * s, w: picture.canvas.width, h: picture.canvas.height, letters: picture.letters, full, picture, urgent: w.state === 'waiting', grip: w.id === this.touched ? this.grip : null });
    }
    seen.sort((a, b) => looked.indexOf(a.id) - looked.indexOf(b.id));
    const rects = avoid.map((r) => ({ x: (r.x - from.x) * s, y: (r.y - from.y) * s, w: r.w * s, h: r.h * s, weight: r.weight }));
    const placed = this.turns.seat(seen, { now: at, width, height, avoid: rects, taken, still, atOnce: calm });
    // Somebody who is picked has the arrow over the head already.
    for (const p of placed) if (!p.full) this.tail(out, p, p.picture.look, p.picture.u);
    for (const p of placed) {
      if (!calm && !p.full && at - p.since < POP_MS) this.changed();
      else out.drawImage(p.picture.canvas, p.box.x, p.box.y);
    }
    this.boxes = placed.map(({ id, box, full }) => ({ id, box, full }));
  }

  // A thought hangs over the head on puffs. Words and steps point at it, with puffs only where it is far.
  tail(out, { box, x, head }, look, u) {
    const foot = box.y + box.h, start = Math.round(clamp(x, box.x + u * 8, box.x + box.w - u * 8)), rows = look.cloud ? 0 : 4;
    for (let k = 0; k < rows; k++) {
      const half = (rows - k) * u;
      out.fillStyle = INK; out.fillRect(start - half - u, foot + k * u, 2 * (half + u), u * 2);
      out.fillStyle = look.shade; out.fillRect(start - half, foot + k * u - u, half * 2, u * (k ? 1 : 2));
    }
    const from = foot + rows * u, long = head - from, dots = Math.floor(long / (u * 6));
    for (let k = 0; k < dots; k++) {
      const along = (k + 0.6) / dots, size = (dots - k > 1 ? 4 : 2) * u, a = Math.round(start + (x - start) * along - size / 2), b = Math.round(from + long * along - size / 2);
      out.fillStyle = INK; out.fillRect(a - u, b, size + 2 * u, size); out.fillRect(a, b - u, size, size + 2 * u);
      out.fillStyle = look.cloud ? look.face : look.shade; out.fillRect(a, b, size, size);
    }
  }

  /**
   * Whose bubble is at this point of the canvas. One that opened because the mouse came to it keeps the place it had
   * then, too. One that only opened because its owner is looked at lets go at once.
   */
  at(x, y) {
    if (!this.on) return null;
    const inside = (b) => b && x >= b.x && x < b.x + b.w && y >= b.y && y < b.y + b.h, mine = this.boxes.find((b) => b.id === this.touched);
    if (mine && (inside(mine.box) || inside(this.grip))) return this.touched;
    const found = this.boxes.find(({ box, full }) => !full && inside(box));
    this.touched = found?.id ?? null;
    this.grip = found?.box ?? null;
    return this.touched;
  }
}
