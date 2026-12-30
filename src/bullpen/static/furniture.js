import { INK, SHADOW, RAMP } from './palette.js';
import { CENTREPIECES } from './centrepieces.js';

// depth is how far the footprint reaches up from the ground line. Wall items have depth 0.
export const ITEMS = {
  desk: { w: 72, h: 64, depth: 32 },
  chair: { w: 26, h: 28, depth: 12 },
  'server-rack': { w: 36, h: 76, depth: 16 },
  'gpu-tower': { w: 40, h: 56, depth: 16 },
  easel: { w: 38, h: 58, depth: 12 },
  'print-table': { w: 68, h: 46, depth: 26 },
  'filing-cabinet': { w: 26, h: 48, depth: 14 },
  bookshelf: { w: 54, h: 64, depth: 12 },
  whiteboard: { w: 60, h: 54, depth: 10 },
  'plant-tall': { w: 34, h: 58, depth: 12 },
  'plant-small': { w: 20, h: 26, depth: 9 },
  lamp: { w: 22, h: 58, depth: 9 },
  rug: { w: 96, h: 46, depth: 46 },
  'water-cooler': { w: 20, h: 48, depth: 12 },
  printer: { w: 38, h: 44, depth: 18 },
  bin: { w: 16, h: 20, depth: 9 },
  'reception-desk': { w: 112, h: 50, depth: 28 },
  boxes: { w: 46, h: 40, depth: 18 },
  'wall-clock': { w: 19, h: 19, depth: 0 },
  'wall-window': { w: 58, h: 36, depth: 0 },
  'wall-poster': { w: 24, h: 32, depth: 0 },
  'wall-screen': { w: 60, h: 34, depth: 0 },
  'cable-tray': { w: 64, h: 14, depth: 0 },
  pinboard: { w: 46, h: 30, depth: 0 },
  'coat-stand': { w: 28, h: 58, depth: 10 },
  ...CENTREPIECES,
};

const SCREENS = ['working', 'waiting', 'done', 'idle', 'asleep', 'open', 'empty'];
const { wood, darkwood, metal, plastic, paper, green, red, blue, gold, clay, teal, violet } = RAMP;
const CARD = ['#5d3f2b', '#8a6140', '#b0825a', '#cda277', '#e2c199'];
const GLASS = ['#11131d', '#191d2b', '#252b3d', '#38415a', '#55617d'];
const BRIGHT = [clay, teal, violet, blue, red];
const PAD = 4;
// The shadow right under something that touches the floor.
const CONTACT = 'rgba(20, 12, 26, 0.5)';

function hash(value) {
  let h = 2166136261;
  for (const c of String(value)) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  return (h ^ (h >>> 13)) >>> 0;
}

function dice(seed) {
  let s = seed >>> 0;
  return sides => {
    s = (s + 0x6d2b79f5) >>> 0;
    let n = Math.imul(s ^ (s >>> 15), 1 | s);
    n = (n + Math.imul(n ^ (n >>> 7), 61 | n)) ^ n;
    return ((n ^ (n >>> 14)) >>> 0) % sides;
  };
}

class Pen {
  p(x, y, c) { this.r(x, y, 1, 1, c); }
  box(x, y, w, h, ramp, i = 2) {
    this.r(x, y, w, h, INK);
    this.panel(x + 1, y + 1, w - 2, h - 2, ramp, i);
  }
  panel(x, y, w, h, ramp, i = 2) {
    this.r(x, y, w, h, ramp[i]);
    this.r(x, y + h - 1, w, 1, ramp[Math.max(0, i - 1)]);
    this.r(x + w - 1, y, 1, h, ramp[Math.max(0, i - 1)]);
    this.r(x, y, w, 1, ramp[Math.min(4, i + 1)]);
    this.r(x, y, 1, h - 1, ramp[Math.min(4, i + 1)]);
  }
  oval(cx, cy, rx, ry, c) {
    for (let y = -ry; y <= ry; y++) {
      const half = Math.floor(rx * Math.sqrt(Math.max(0, 1 - (y * y) / ((ry + 0.35) * (ry + 0.35)))) + 0.3);
      this.r(cx - half, cy + y, half * 2 + 1, 1, c);
    }
  }
  line(x0, y0, x1, y1, c, w = 1) {
    const n = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0), 1);
    for (let i = 0; i <= n; i++) this.r(Math.round(x0 + ((x1 - x0) * i) / n), Math.round(y0 + ((y1 - y0) * i) / n), w, 1, c);
  }
  curve(x0, y0, cx, cy, x1, y1, step) {
    const n = Math.ceil(Math.hypot(cx - x0, cy - y0) + Math.hypot(x1 - cx, y1 - cy));
    for (let i = 0; i <= n; i++) {
      const u = i / n, v = 1 - u;
      step(Math.round(v * v * x0 + 2 * u * v * cx + u * u * x1), Math.round(v * v * y0 + 2 * u * v * cy + u * u * y1), u);
    }
  }
  stamp(x, y, rows, colours) {
    rows.forEach((row, j) => [...row].forEach((c, i) => { if (c !== '.') this.p(x + i, y + j, colours[c]); }));
  }
  grain(x, y, w, h, ramp, i, roll, every = 3) {
    for (let j = 1; j < h; j += every) {
      let at = x + roll(8);
      while (at < x + w - 3) {
        const run = Math.min(4 + roll(14), x + w - at);
        this.r(at, y + j + roll(2), run, 1, ramp[i]);
        at += run + 3 + roll(12);
      }
    }
  }
}

class Buffer extends Pen {
  constructor(w, h, pad = 0) {
    super();
    Object.assign(this, { w, h, pad, W: w + pad * 2, H: h + pad * 2 });
    this.data = new Array(this.W * this.H).fill(null);
    this.under = new Array(this.W * this.H).fill(false);
  }
  each(x, y, w, h, fn) {
    for (let j = Math.max(0, y + this.pad); j < Math.min(this.H, y + this.pad + h); j++)
      for (let i = Math.max(0, x + this.pad); i < Math.min(this.W, x + this.pad + w); i++) fn(j * this.W + i);
  }
  r(x, y, w, h, c) { this.each(x, y, w, h, i => { this.data[i] = c; }); }
  shade(x, y, w, h) { this.each(x, y, w, h, i => { this.under[i] = true; }); }
  clear(x, y, w, h) { this.each(x, y, w, h, i => { this.data[i] = null; }); }
  outline() {
    const { W, H } = this, src = this.data.slice(), at = (x, y) => x >= 0 && y >= 0 && x < W && y < H && src[y * W + x] && src[y * W + x] !== INK;
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++)
      if (!src[y * W + x] && (at(x - 1, y) || at(x + 1, y) || at(x, y - 1) || at(x, y + 1))) this.data[y * W + x] = INK;
  }
  // A part drawn on its own and outlined before it is laid over the rest.
  part(x, y, w, h, draw) {
    const own = new Buffer(w, h, 1);
    draw(own);
    own.outline();
    own.data.forEach((c, i) => { if (c) this.p(x - 1 + (i % own.W), y - 1 + Math.floor(i / own.W), c); });
  }
  canvas() {
    const el = document.createElement('canvas');
    el.width = this.W; el.height = this.H;
    const g = el.getContext('2d');
    for (let y = 0; y < this.H; y++) for (let x = 0; x < this.W; x++) {
      const i = y * this.W + x, c = this.data[i] || (this.under[i] && (y && this.data[i - this.W] ? CONTACT : SHADOW));
      if (c) { g.fillStyle = c; g.fillRect(x, y, 1, 1); }
    }
    return el;
  }
}

class Live extends Pen {
  constructor(g, x, y) { super(); Object.assign(this, { g, x, y }); }
  r(x, y, w, h, c) { this.g.fillStyle = c; this.g.fillRect(this.x + x, this.y + y, w, h); }
}

const cache = new Map();
function cached(key, make) {
  if (!cache.has(key)) cache.set(key, make());
  return cache.get(key);
}

// ---- screens

const CODE = [teal[3], clay[3], violet[3], blue[3], paper[3], red[3], gold[4]];
const LINES = 24, PITCH = 3;

function codeStrip(w, h, v) {
  const roll = dice(v * 977 + 5), b = new Buffer(w, LINES * PITCH + h), rows = [];
  let indent = 0;
  for (let i = 0; i < LINES; i++) {
    const row = [];
    if (roll(9) === 0) { rows.push(row); indent = 0; continue; }
    let x = 5 + indent * 2;
    const words = 2 + roll(4), note = roll(6) === 0;
    for (let k = 0; k < words && x < w - 7; k++) {
      const run = Math.min(2 + roll(8), w - 6 - x);
      row.push([x, run, note ? metal[2] : CODE[roll(CODE.length)]]);
      x += run + 1;
    }
    rows.push(row);
    indent = Math.max(0, Math.min(3, indent + roll(3) - 1));
  }
  b.r(0, 0, w, b.h, GLASS[1]);
  b.r(0, 0, 4, b.h, GLASS[0]);
  for (let y = 1, i = 0; y < b.h; y += PITCH, i++) {
    b.r(1, y, 2, 1, GLASS[3]);
    rows[i % LINES].forEach(([x, run, c]) => b.r(x, y, run, 1, c));
  }
  return b.canvas();
}

function screenArt(w, h, state, v, blink, accent) {
  const b = new Buffer(w, h), cx = w >> 1, cy = h >> 1;
  if (state === 'waiting') {
    const [back, edge] = blink ? [gold[3], gold[4]] : [gold[1], gold[2]];
    b.r(0, 0, w, h, back);
    b.r(0, 0, w, 1, edge); b.r(0, h - 1, w, 1, edge); b.r(0, 0, 1, h, edge); b.r(w - 1, 0, 1, h, edge);
    b.r(cx - 1, cy - 6, 3, 7, INK); b.r(cx - 1, cy + 3, 3, 3, INK);
    for (const x of [3, w - 7]) for (let i = 0; i < 3; i++) b.r(x + (i === 1 ? 1 : 0), cy - 3 + i * 3, i === 1 ? 2 : 4, 1, blink ? gold[1] : gold[3]);
  } else if (state === 'done') {
    b.r(0, 0, w, h, green[1]); b.r(0, 0, w, 1, green[2]); b.r(0, h - 1, w, 1, green[0]);
    const size = h > 18 ? 8 : 7;
    b.oval(cx, cy, size, size - 1, green[0]);
    b.oval(cx, cy, size - 1, size - 2, green[2]);
    for (let i = 0; i < 3; i++) b.r(cx - 4 + i, cy + i, 1, 3, paper[4]);
    for (let i = 0; i < 5; i++) b.r(cx - 1 + i, cy + 1 - i, 1, 3, paper[4]);
    if (w > 28) for (const x of [2, w - 6]) { b.r(x, 3, 4, 1, green[3]); b.r(x, 5, 3, 1, green[2]); b.r(x, h - 4, 4, 1, green[2]); }
  } else if (state === 'open') {
    b.r(0, 0, w, h, paper[3]);
    b.r(0, 0, w, 3, accent[1]); b.r(0, 0, w, 1, accent[2]);
    b.p(w - 3, 1, paper[4]); b.p(w - 5, 1, accent[3]); b.r(2, 1, 5, 1, accent[4]);
    b.r(0, 3, 7, h - 3, paper[2]); b.r(7, 3, 1, h - 3, paper[1]);
    for (let y = 5; y < h - 2; y += 3) b.r(2, y, y === 5 ? 4 : 3, 1, y === 5 ? accent[2] : paper[0]);
    b.r(10, 5, 9, 2, paper[0]);
    for (let y = 9; y < h - 5; y += 2) b.r(10, y, w - 14 - ((y * 5 + v) % 7), 1, paper[1]);
    b.r(9, h - 4, w - 11, 3, paper[1]); b.r(10, h - 3, w - 13, 1, paper[4]);
  } else {
    b.r(0, 0, w, h, GLASS[0]);
    b.r(0, 0, w, 1, GLASS[1]);
    for (let i = 0; i < Math.min(h, 12); i++) { b.r(w - 12 + i - (i >> 1), i, 3, 1, GLASS[1]); b.p(w - 7 + i - (i >> 1), i, GLASS[1]); }
    b.clear(w, 0, 9, h);
  }
  return b.canvas();
}

function bounce(n, span) {
  const m = ((n % (span * 2)) + span * 2) % (span * 2);
  return m < span ? m : span * 2 - m;
}

function saver(l, x, y, w, h, o) {
  l.r(x, y, w, h, GLASS[0]);
  const n = Math.floor(o.t * 4) + o.v * 13;
  if (o.v % 3 === 0) {
    for (let k = 3; k >= 0; k--) {
      const c = [o.accent[2], o.accent[1], o.accent[0], GLASS[1]][k];
      l.r(x + 1 + bounce(n - k * 2, w - 8), y + 1 + bounce(n - k * 2 + 5, h - 6), 6, 4, c);
    }
    l.r(x + 2 + bounce(n, w - 8), y + 2 + bounce(n + 5, h - 6), 2, 1, o.accent[4]);
  } else if (o.v % 3 === 1) {
    const roll = dice(o.v + 3);
    for (let i = 0; i < 14; i++) {
      const speed = 1 + (i % 3), sx = (roll(w) * 3 + Math.floor((n * speed) / 2)) % w;
      l.p(x + w - 1 - sx, y + 1 + roll(h - 2), [GLASS[3], GLASS[4], plastic[3]][speed - 1]);
    }
  } else {
    for (let i = 0; i < w; i++) {
      const s = Math.sin((i + n) / 4), c = Math.sin((i - n) / 5 + 2);
      l.p(x + i, y + Math.round(h / 2 + c * (h / 3)), GLASS[4]);
      l.r(x + i, y + Math.round(h / 2 + s * (h / 4)), 1, 2, o.accent[i % 9 < 2 ? 3 : 1]);
    }
  }
}

function screen(l, x, y, w, h, o) {
  if (o.screen === 'idle') { saver(l, x, y, w, h, o); return; }
  if (o.screen === 'working') {
    const v = o.v % 6, strip = cached(`code|${w}|${h}|${v}`, () => codeStrip(w, h, v));
    const at = Math.floor(o.t * 6 + o.v * 7) % (LINES * PITCH);
    l.g.drawImage(strip, 0, at, w, h, l.x + x, l.y + y, w, h);
    l.r(x, y, w, 2, GLASS[3]); l.r(x + 1, y, 6, 2, GLASS[1]); l.r(x + 2, y + 1, 4, 1, o.accent[3]); l.r(x + 9, y + 1, 4, 1, GLASS[4]);
    l.r(x + w - 4, y + 2, 4, h - 2, GLASS[0]);
    for (let i = 0; i < h - 4; i += 2) l.r(x + w - 3, y + 3 + i, 1 + ((i * 7 + v * 3 + (at >> 2)) % 3 ? 1 : 0), 1, GLASS[3]);
    if (Math.floor(o.t * 3) % 2 === 0) l.r(x + 6 + ((at * 5) % (w - 16)), y + h - 4, 1, 3, paper[4]);
    return;
  }
  const blink = Math.floor(o.t * 2) % 2 === 0, state = o.screen === 'empty' ? 'asleep' : o.screen, v = o.v % 7;
  l.g.drawImage(cached(`screen|${w}|${h}|${state}|${state === 'waiting' && blink}|${v}|${o.accent[2]}`, () => screenArt(w, h, state, v, blink, o.accent)), l.x + x, l.y + y);
}

const lit = o => !['asleep', 'empty'].includes(o.screen);

// ---- things that sit on desks. Each fits a small box whose last row is the desk surface.

const CLUTTER = {
  mug(a, x, y, c) {
    a.part(x, y - 7, 8, 7, b => {
      b.r(0, 1, 6, 6, c[2]); b.r(0, 1, 1, 6, c[3]); b.r(5, 2, 1, 5, c[1]); b.r(0, 0, 6, 1, c[4]); b.r(1, 1, 4, 1, wood[0]);
      b.r(2, 3, 2, 2, c[4]); b.p(6, 2, c[2]); b.r(7, 3, 1, 2, c[2]); b.p(6, 5, c[1]);
    });
  },
  pens(a, x, y, c) {
    a.part(x, y - 13, 7, 13, b => {
      b.r(1, 2, 1, 5, gold[2]); b.p(1, 1, paper[2]); b.p(1, 0, INK); b.r(3, 0, 1, 7, red[2]); b.p(3, 0, red[4]); b.r(5, 1, 1, 6, blue[2]); b.p(5, 1, blue[3]);
      b.r(0, 6, 7, 7, c[1]); b.r(0, 6, 7, 1, c[3]); b.r(1, 7, 1, 6, c[2]); b.r(0, 10, 7, 1, c[0]);
    });
  },
  plant(a, x, y, c) {
    a.part(x, y - 18, 13, 18, b => {
      const leaf = (x0, y0, x1, y1) => { b.line(x0, y0, x1, y1, green[1], 2); b.line(x0, y0, x1, y1, green[3]); };
      leaf(6, 11, 1, 6); leaf(6, 11, 11, 5); leaf(6, 11, 3, 1); leaf(6, 11, 8, 1); leaf(6, 11, 0, 10); leaf(6, 11, 11, 9);
      b.p(3, 1, green[4]); b.p(8, 1, green[4]); b.p(11, 5, green[4]); b.r(6, 6, 1, 6, green[2]);
      b.r(2, 11, 9, 2, c[3]); b.r(3, 13, 7, 5, c[2]); b.r(8, 13, 2, 5, c[1]); b.r(3, 13, 7, 1, c[1]); b.p(2, 11, c[4]);
    });
  },
  cactus(a, x, y, c) {
    a.part(x, y - 15, 11, 15, b => {
      b.r(4, 0, 4, 10, green[2]); b.r(4, 1, 1, 9, green[3]); b.r(7, 1, 1, 9, green[1]);
      b.r(1, 3, 2, 4, green[2]); b.r(1, 6, 3, 2, green[1]); b.r(9, 2, 2, 3, green[2]); b.r(8, 4, 3, 2, green[1]);
      for (const [i, j] of [[5, 2], [6, 5], [5, 8], [1, 4], [10, 3]]) b.p(i, j, green[4]);
      b.r(5, 0, 2, 1, red[3]);
      b.r(2, 9, 8, 2, c[3]); b.r(3, 11, 6, 4, c[2]); b.r(8, 11, 1, 4, c[1]);
    });
  },
  photo(a, x, y, c) {
    a.part(x, y - 13, 12, 13, b => {
      b.r(0, 0, 12, 12, wood[2]); b.r(0, 0, 12, 1, wood[4]); b.r(0, 0, 1, 12, wood[3]); b.r(11, 1, 1, 11, wood[1]); b.r(0, 11, 12, 1, wood[1]);
      b.r(2, 2, 8, 8, blue[3]); b.r(2, 7, 8, 3, green[2]);
      b.r(3, 6, 3, 4, c[2]); b.r(3, 4, 3, 2, clay[4]); b.r(3, 3, 3, 1, wood[0]); b.r(7, 7, 2, 3, violet[2]); b.r(7, 5, 2, 2, wood[2]);
      b.r(8, 12, 3, 1, wood[0]);
    });
  },
  books(a, x, y, c, roll) {
    a.part(x, y - 14, 16, 14, b => {
      let top = 14;
      for (let i = 0; i < 3 + roll(2); i++) {
        const hue = [c, blue, red, teal, violet][(i + roll(3)) % 5], w = 12 + roll(4), at = roll(16 - w + 1);
        top -= 3;
        b.r(at, top, w, 3, hue[2]); b.r(at, top, w, 1, hue[3]); b.r(at, top + 2, w, 1, hue[1]); b.r(at + 2, top + 1, 1, 1, hue[4]); b.r(at + w - 5, top + 1, 3, 1, hue[4]);
      }
    });
  },
  papers(a, x, y) {
    a.part(x, y - 12, 14, 12, b => {
      b.r(2, 0, 11, 10, paper[1]); b.r(0, 2, 11, 10, paper[4]); b.r(0, 11, 11, 1, paper[2]); b.r(10, 3, 1, 9, paper[2]);
      b.r(2, 4, 5, 1, paper[0]); for (const [j, w] of [[6, 7], [8, 6], [10, 4]]) b.r(2, j, w, 1, paper[1]);
      b.p(12, 1, paper[3]);
    });
  },
  tray(a, x, y, c) {
    a.part(x, y - 12, 16, 12, b => {
      for (const j of [0, 6]) {
        b.r(2, j, 12, 2, paper[4]); b.r(2, j + 1, 12, 1, paper[2]); b.r(4, j, 5, 1, paper[1]);
        b.r(0, j + 2, 16, 3, metal[2]); b.r(0, j + 2, 16, 1, metal[4]); b.r(0, j, 1, 5, metal[3]); b.r(15, j, 1, 5, metal[1]); b.r(6, j + 3, 4, 1, c[3]);
      }
      b.r(1, 5, 1, 1, metal[1]); b.r(14, 5, 1, 1, metal[1]); b.r(1, 11, 14, 1, metal[1]);
    });
  },
  headset(a, x, y, c) {
    a.part(x, y - 19, 15, 19, b => {
      b.r(7, 2, 1, 15, metal[3]); b.r(4, 17, 7, 2, metal[2]); b.r(4, 17, 7, 1, metal[4]);
      b.r(4, 0, 7, 2, c[2]); b.r(4, 0, 6, 1, c[4]); b.r(2, 1, 2, 2, c[2]); b.r(11, 1, 2, 2, c[1]); b.r(1, 3, 1, 3, c[2]); b.r(13, 3, 1, 3, c[1]);
      b.r(0, 6, 4, 7, plastic[3]); b.r(0, 6, 1, 7, plastic[4]); b.r(3, 6, 1, 7, plastic[1]); b.r(11, 6, 4, 7, plastic[3]); b.r(11, 6, 1, 7, plastic[1]); b.r(14, 7, 1, 6, plastic[2]);
      b.r(1, 8, 1, 3, c[2]); b.r(13, 8, 1, 3, c[2]);
    });
  },
  duck(a, x, y) {
    a.part(x, y - 8, 10, 8, b => {
      b.r(2, 0, 4, 4, gold[2]); b.r(2, 0, 3, 1, gold[4]); b.r(0, 2, 2, 1, clay[1]); b.p(3, 1, INK);
      b.r(1, 4, 9, 3, gold[2]); b.r(8, 3, 2, 2, gold[2]); b.r(2, 7, 7, 1, gold[1]); b.r(4, 4, 3, 1, gold[4]); b.r(5, 5, 3, 1, gold[1]);
    });
  },
  bottle(a, x, y, c) {
    a.part(x, y - 14, 5, 14, b => {
      b.r(1, 0, 3, 2, plastic[1]); b.r(1, 0, 3, 1, plastic[3]); b.r(1, 2, 3, 1, c[1]);
      b.r(0, 3, 5, 11, c[2]); b.r(0, 3, 1, 11, c[3]); b.r(4, 3, 1, 11, c[1]); b.r(0, 7, 5, 3, c[4]); b.r(1, 8, 3, 1, c[1]); b.p(1, 4, c[4]);
    });
  },
  phone(a, x, y, c) {
    a.part(x, y - 9, 6, 9, b => { b.r(0, 0, 6, 9, c[3]); b.r(5, 1, 1, 8, c[1]); b.r(1, 1, 4, 6, GLASS[2]); b.p(1, 1, GLASS[4]); b.p(2, 2, GLASS[3]); b.r(2, 8, 2, 1, plastic[2]); });
  },
  notebook(a, x, y, c) {
    a.part(x, y - 11, 11, 11, b => {
      b.r(0, 0, 11, 11, c[1]); b.r(1, 0, 10, 10, c[2]); b.r(1, 0, 10, 1, c[3]); b.r(9, 0, 1, 10, c[0]); b.r(3, 3, 4, 2, paper[4]);
      for (let j = 1; j < 10; j += 2) b.p(0, j, metal[4]);
      b.line(8, 8, 12, 4, gold[2]);
    });
  },
  lamp(a, x, y, c) {
    a.part(x, y - 26, 15, 26, b => {
      b.r(0, 23, 10, 3, metal[2]); b.r(0, 23, 10, 1, metal[4]); b.r(0, 25, 10, 1, metal[1]);
      b.line(4, 22, 1, 13, metal[3], 2); b.line(1, 13, 8, 5, metal[3], 2); b.r(0, 12, 3, 3, metal[1]); b.p(1, 13, metal[4]);
      b.r(8, 1, 4, 3, c[2]); b.r(6, 4, 8, 3, c[2]); b.r(5, 7, 10, 2, c[1]); b.r(8, 1, 1, 6, c[3]); b.r(6, 4, 2, 3, c[3]); b.r(9, 0, 2, 1, c[3]);
    });
  },
};

function lampGlow(l, x, y, on) {
  l.r(x + 6, y - 17, 8, 1, on ? paper[4] : metal[1]);
  if (on) l.r(x + 7, y - 16, 6, 1, gold[4]);
}

function monitor(a, x, y, w, h, c, stickies) {
  a.box(x, y, w, h, plastic, 1);
  a.r(x + 2, y + 2, w - 4, h - 6, INK);
  a.r(x + (w >> 1) - 1, y + 1, 2, 1, plastic[0]);
  a.r(x + (w >> 1) - 2, y + h - 3, 4, 1, c[3]);
  a.p(x + w - 4, y + h - 3, plastic[3]);
  if (stickies > 0) a.part(x - 2, y + h - 9, 5, 6, b => { b.r(0, 0, 5, 6, gold[4]); b.r(0, 5, 5, 1, gold[2]); b.r(1, 2, 3, 1, gold[1]); b.r(1, 4, 2, 1, gold[1]); });
  if (stickies > 1) a.part(x + w - 4, y + 5, 5, 5, b => { b.r(0, 0, 5, 5, red[4]); b.r(0, 4, 5, 1, red[2]); b.r(1, 2, 3, 1, red[1]); });
}

function keyboard(a, x, y, w, c) {
  a.box(x, y, w, 8, plastic, 3);
  for (let j = 0; j < 3; j++) for (let i = 0; i < Math.floor((w - 3) / 3); i++) a.r(x + 2 + i * 3, y + 2 + j * 2, 2, 1, plastic[4]);
  a.r(x + 2, y + 2, 2, 1, c[2]); a.r(x + w - 5, y + 4, 2, 1, c[2]);
  a.r(x + 8, y + 6, w - 16, 1, plastic[4]);
}

function drawers(a, x, y, w, h, n, ramp, i) {
  a.box(x, y, w, h, ramp, i);
  const each = Math.floor((h - 1) / n);
  for (let k = 0; k < n; k++) {
    const top = y + k * each, hx = x + (w >> 1) - 3;
    if (k) { a.r(x + 1, top, w - 2, 1, INK); a.r(x + 1, top + 1, w - 2, 1, ramp[i + 1]); }
    a.r(hx, top + Math.floor(each / 2), 6, 1, metal[4]); a.r(hx, top + Math.floor(each / 2) + 1, 6, 1, ramp[Math.max(0, i - 2)]);
  }
}

function tabletop(a, x, y, w, h, lip, ramp, roll) {
  a.r(x, y, w, h + lip + 2, INK);
  a.r(x + 1, y + 1, w - 2, h, ramp[3]);
  a.grain(x + 2, y + 2, w - 4, h - 2, ramp, 2, roll);
  const kx = x + 6 + roll(w - 14), ky = y + 4 + roll(Math.max(1, h - 8));
  a.r(kx, ky, 3, 1, ramp[2]); a.p(kx + 1, ky, ramp[1]);
  a.r(x + 1, y + 1, w - 2, 1, ramp[4]); a.r(x + 1, y + 1, 1, h, ramp[4]); a.r(x + w - 2, y + 2, 1, h - 1, ramp[2]);
  a.r(x + 1, y + 1 + h, w - 2, lip, ramp[2]); a.r(x + 1, y + 1 + h, w - 2, 1, ramp[4]); a.r(x + 1, y + h + lip, w - 2, 1, ramp[1]);
}

const DESK_LEFT = ['lamp', 'plant', 'photo', 'books', 'headset', 'lamp', 'cactus', 'tray'];
const DESK_BITS = ['mug', 'pens', 'duck', 'bottle', 'phone', 'mug'];
const DESK_RIGHT = ['papers', 'photo', 'tray', 'plant', 'books', 'notebook', 'headset', 'cactus'];

function deskPlan(o) {
  const roll = dice(o.v * 131 + 7);
  const left = DESK_LEFT[roll(8)];
  let right = DESK_RIGHT[roll(8)];
  if (right === left) right = 'papers';
  return { left, right, bitL: DESK_BITS[roll(6)], bitR: DESK_BITS[roll(6)], hue: BRIGHT[roll(5)], hue2: BRIGHT[roll(5)], stickies: roll(4), tower: roll(2) === 1, roll };
}

function pcTower(a, x, y, w, h, c) {
  a.box(x, y, w, h, plastic, 1);
  a.r(x + 2, y + 2, w - 5, 2, plastic[0]); a.r(x + 3, y + 3, w - 8, 1, plastic[2]);
  a.r(x + 2, y + 5, 1, h - 7, c[2]);
  for (let j = y + 6; j < y + h - 2; j += 2) a.r(x + 4, j, w - 7, 1, plastic[0]);
}

const ART = {
  ...CENTREPIECES,
  desk: {
    key: o => o.screen === 'empty',
    base(a, o) {
      const bare = o.screen === 'empty', d = deskPlan(o), ramp = o.v % 4 === 3 ? darkwood : wood;
      a.shade(3, 58, 70, 8);
      a.box(20, 48, 32, 10, ramp, 0);
      a.r(21, 52, 30, 1, INK);
      drawers(a, 2, 48, 19, 16, 2, ramp, 2);
      if (d.tower) { a.box(51, 48, 19, 16, ramp, 1); a.r(53, 50, 15, 13, INK); pcTower(a, 54, 51, 12, 12, o.accent); a.line(66, 52, 67, 58, plastic[2]); }
      else drawers(a, 51, 48, 19, 16, 3, ramp, 2);
      tabletop(a, 0, 28, 72, 17, 3, ramp, d.roll);
      a.r(22, 37, 30, 9, o.accent[1]); a.r(22, 37, 30, 1, o.accent[2]); a.r(22, 45, 30, 1, o.accent[0]);
      a.line(38, 33, 47, 33, plastic[0]); a.r(47, 30, 4, 3, INK); a.r(48, 31, 2, 1, plastic[2]); a.p(46, 32, plastic[0]);
      a.box(33, 26, 6, 8, metal, 2); a.box(27, 32, 18, 4, metal, 3);
      monitor(a, 17, 1, 38, 27, o.accent, bare ? 0 : d.stickies);
      keyboard(a, 23, 38, 22, o.accent);
      a.part(47, 40, 4, 5, b => { b.r(0, 0, 4, 5, plastic[4]); b.r(3, 1, 1, 4, plastic[3]); b.p(1, 1, plastic[2]); });
      a.line(48, 39, 46, 36, plastic[1]);
      if (bare) return;
      CLUTTER[d.left](a, d.left === 'tray' || d.left === 'books' ? 2 : 3, 41, d.hue, d.roll);
      CLUTTER[d.right](a, d.right === 'papers' ? 56 : 55, d.right === 'papers' ? 44 : 41, d.hue2, d.roll);
      if (d.left !== 'papers') CLUTTER[d.bitL](a, 12, 46, d.hue2, d.roll);
      if (!['papers', 'notebook'].includes(d.right)) CLUTTER[d.bitR](a, 60, 46, d.hue, d.roll);
      else CLUTTER.mug(a, 61, 33, d.hue);
    },
    live(l, o) {
      screen(l, 20, 4, 32, 20, o);
      if (o.screen === 'empty') return;
      if (deskPlan(o).left === 'lamp') lampGlow(l, 3, 41, lit(o));
      if (lit(o)) l.p(51, 25, teal[3]);
    },
  },
  // Facing n the backrest hides the sitter's lap. Facing s, part 'back' goes behind the sitter and the default part in front.
  chair: { key: o => `${o.dir}${o.part}`, base: (a, o) => chair(a, o, 26, 28) },
  'server-rack': {
    base(a, o) {
      const roll = dice(o.v + 11);
      a.shade(3, 70, 36, 8);
      a.box(1, 0, 34, 74, metal, 1); a.r(3, 74, 5, 2, INK); a.r(28, 74, 5, 2, INK);
      a.r(2, 1, 32, 4, metal[2]); a.r(2, 1, 32, 1, metal[3]); for (let x = 5; x < 31; x += 3) a.r(x, 3, 2, 1, metal[0]);
      a.r(4, 6, 28, 65, INK); a.r(12, 1, 12, 2, o.accent[2]);
      for (let k = 0; k < 9; k++) {
        const y = 7 + k * 7, type = rackUnit(o, k);
        a.panel(5, y, 26, 6, metal, 2); a.p(6, y + 2, metal[4]); a.p(29, y + 2, metal[4]);
        if (type === 0) for (let i = 0; i < 4; i++) { a.r(8 + i * 4, y + 1, 3, 4, metal[0]); a.r(8 + i * 4, y + 1, 3, 1, metal[3]); }
        else if (type === 1) { for (let i = 0; i < 7; i++) a.r(8 + i * 2, y + 2, 1, 2, metal[0]); a.r(8, y + 4, 13, 1, metal[1]); }
        else if (type === 2) {
          a.r(7, y + 1, 21, 4, metal[0]);
          for (let i = 0; i < 7; i++) a.r(8 + i * 3, y + 2, 2, 2, metal[3]);
        } else { a.r(8, y + 1, 11, 4, GLASS[0]); a.r(21, y + 1, 1, 4, metal[1]); a.r(23, y + 1, 1, 4, metal[1]); }
      }
      for (let k = 0; k < 8; k++) if (rackUnit(o, k) === 2) for (let i = 0; i < 4; i++) {
        const c = [o.accent[2], blue[2], gold[2], red[2]][i], x = 9 + i * 5 + roll(2), y = 10 + k * 7;
        a.curve(x, y, x + 5 - roll(9), y + 12, x + 4 - roll(7), y + 5, (i2, j2) => a.p(i2, j2, c));
      }
      a.r(33, 6, 1, 66, metal[0]); a.r(32, 36, 1, 7, metal[4]);
    },
    live(l, o) {
      for (let k = 0; k < 9; k++) {
        const y = 7 + k * 7, type = rackUnit(o, k), tick = Math.floor(o.t * (3 + (k % 3))) + o.v + k * 5, busy = o.on && (tick * 7) % 5 < 3;
        if (type === 3) {
          if (o.on) { l.r(9, y + 2, 9, 2, o.accent[0]); l.r(9, y + 2, 2 + (tick % 7), 1, o.accent[3]); l.r(9, y + 3, 2 + ((tick * 3) % 6), 1, o.accent[2]); }
        } else if (type === 2) { if (o.on) for (let i = 0; i < 7; i++) if ((tick * (i + 3)) % 4 < 2) l.p(8 + i * 3, y + 1, teal[3]); }
        if (type !== 2) { l.p(27, y + 1, o.on ? teal[3] : metal[0]); l.p(27, y + 3, busy ? blue[3] : metal[0]); }
      }
    },
  },
  'gpu-tower': {
    base(a, o) {
      a.shade(3, 49, 40, 9);
      a.box(1, 2, 38, 51, plastic, 1); a.r(3, 53, 7, 3, INK); a.r(30, 53, 7, 3, INK); a.r(4, 53, 5, 1, plastic[2]); a.r(31, 53, 5, 1, plastic[2]);
      a.r(2, 3, 36, 5, plastic[2]); a.r(2, 3, 36, 1, plastic[3]); for (let x = 5; x < 28; x += 2) a.r(x, 5, 1, 2, plastic[0]); a.r(31, 5, 3, 1, plastic[0]);
      a.r(3, 9, 34, 41, INK); a.r(4, 10, 32, 39, GLASS[1]);
      a.r(6, 12, 17, 13, green[0]); a.r(6, 12, 17, 1, green[1]); a.r(8, 14, 7, 7, metal[1]); a.r(9, 15, 5, 5, metal[3]); a.r(9, 15, 5, 1, metal[4]);
      for (let i = 0; i < 4; i++) { a.r(17 + i * 2, 13, 1, 9, i % 2 ? metal[3] : o.accent[2]); }
      a.r(7, 23, 12, 1, gold[1]);
      a.curve(23, 14, 31, 14, 31, 22, (x, y) => { a.p(x, y, o.accent[2]); a.p(x, y + 1, o.accent[1]); });
      a.box(26, 21, 10, 7, metal, 1); a.r(28, 24, 5, 1, metal[3]);
      a.box(4, 29, 32, 12, plastic, 2); a.r(5, 30, 30, 1, o.accent[2]);
      a.r(4, 43, 32, 6, metal[0]); a.r(6, 44, 14, 4, metal[1]); a.r(7, 45, 9, 1, metal[3]); for (let x = 23; x < 35; x += 2) a.r(x, 45, 1, 3, metal[2]);
      for (let i = 0; i < 5; i++) a.r(28 + i, 11 + i, 2, 1, GLASS[2]);
    },
    live(l, o) {
      const turn = o.load == null ? 1 : Math.floor(o.t * o.load * 14) % 4;
      for (let k = 0; k < 3; k++) {
        const x = 10 + k * 10, y = 36;
        l.oval(x, y, 4, 4, INK); l.oval(x, y, 3, 3, plastic[0]);
        const spokes = [[[-3, 0], [-2, 0], [2, 0], [3, 0], [0, -1], [0, 1]], [[-2, -2], [-1, -1], [1, 1], [2, 2], [1, -1], [-1, 1]], [[0, -3], [0, -2], [0, 2], [0, 3], [1, 0], [-1, 0]], [[2, -2], [1, -1], [-1, 1], [-2, 2], [1, 1], [-1, -1]]][turn];
        spokes.forEach(([i, j]) => l.p(x + i, y + j, plastic[3])); l.p(x, y, o.on ? o.accent[3] : plastic[2]);
      }
      const strip = o.on ? [o.accent[3], o.accent[2]] : [plastic[0], plastic[0]];
      for (let i = 0; i < 8; i++) l.r(4 + i * 4, 48, 4, 1, strip[o.on ? (i + Math.floor(o.t * 5)) % 4 === 0 ? 0 : 1 : 0]);
      l.p(35, 5, o.on ? teal[3] : plastic[0]);
    },
  },
  easel: {
    base(a) {
      a.shade(5, 53, 32, 6);
      a.line(17, 4, 17, 50, wood[1], 3); a.line(10, 40, 3, 56, wood[2], 3); a.line(26, 40, 33, 56, wood[2], 3); a.line(10, 40, 3, 56, wood[3]); a.line(26, 40, 33, 56, wood[3]);
      a.r(16, 1, 5, 6, wood[2]); a.r(16, 1, 1, 6, wood[4]); a.r(9, 48, 20, 2, wood[1]);
      a.box(3, 5, 32, 34, paper, 3); a.r(5, 7, 28, 30, paper[4]); a.r(33, 6, 1, 32, paper[1]);
      a.box(1, 38, 36, 5, wood, 3); a.r(3, 42, 32, 1, wood[1]);
      [red, blue, green, violet].forEach((c, i) => { a.r(6 + i * 5, 39, 3, 2, c[2]); a.p(6 + i * 5, 39, c[4]); });
      a.line(27, 40, 34, 36, wood[4]); a.r(34, 35, 2, 1, red[2]);
    },
    live(l, o) { painting(l, 5, 7, 28, 30, o); },
  },
  'print-table': {
    base(a, o) {
      const roll = dice(o.v + 23);
      a.shade(3, 40, 66, 7);
      a.box(3, 28, 5, 18, wood, 1); a.box(60, 28, 5, 18, wood, 1); a.box(8, 36, 52, 4, wood, 1);
      for (let i = 0; i < 4; i++) a.part(11 + i * 7, 31, 6, 5, b => { b.oval(2, 2, 2, 2, paper[4]); b.p(2, 2, paper[0]); });
      a.part(43, 28, 14, 8, b => { b.r(0, 0, 14, 8, CARD[2]); b.r(0, 0, 14, 2, CARD[4]); b.r(6, 0, 2, 8, CARD[1]); });
      tabletop(a, 0, 8, 68, 20, 3, wood, roll);
      a.box(4, 13, 24, 14, teal, 1); for (let x = 7; x < 27; x += 4) a.r(x, 14, 1, 11, teal[0]); for (let y = 17; y < 25; y += 4) a.r(5, y, 22, 1, teal[0]);
      a.part(9, 14, 13, 10, b => { b.r(0, 0, 13, 10, paper[4]); b.r(1, 1, 11, 8, o.accent[1]); b.oval(8, 4, 2, 2, gold[4]); b.r(1, 6, 11, 3, o.accent[3]); b.r(3, 5, 4, 2, o.accent[2]); });
      a.line(23, 24, 27, 15, metal[4]);
      a.part(31, 13, 11, 13, b => { b.r(0, 0, 11, 13, paper[4]); b.r(1, 1, 9, 9, blue[1]); b.r(1, 7, 9, 3, green[2]); b.r(3, 4, 3, 4, clay[2]); b.r(2, 11, 5, 1, paper[1]); });
      a.part(37, 16, 10, 11, b => { b.r(0, 0, 10, 11, paper[3]); b.r(1, 1, 8, 7, violet[1]); b.r(2, 3, 2, 5, violet[3]); b.r(5, 2, 3, 6, clay[3]); b.r(2, 9, 4, 1, paper[1]); });
      [blue, red, gold, plastic].forEach((c, i) => a.part(50 + (i % 2) * 8, 7 + (i >> 1) * 10, 5, 8, b => { b.r(1, 0, 3, 2, plastic[4]); b.r(0, 2, 5, 6, c[2]); b.r(0, 2, 1, 6, c[4]); b.r(4, 3, 1, 5, c[1]); b.r(1, 4, 3, 2, paper[4]); }));
      a.part(4, 2, 40, 7, b => { b.r(0, 0, 40, 7, paper[3]); b.r(0, 0, 40, 2, paper[4]); b.r(0, 5, 40, 2, paper[1]); b.r(0, 1, 2, 5, paper[0]); b.p(0, 3, INK); b.r(38, 1, 2, 5, paper[2]); });
      a.r(26, 3, 3, 7, o.accent[2]); a.r(26, 3, 3, 1, o.accent[3]);
    },
  },
  'filing-cabinet': {
    base(a, o) {
      const roll = dice(o.v + 31);
      a.shade(3, 42, 26, 8);
      a.box(0, 10, 26, 37, metal, 2); a.r(1, 11, 24, 3, metal[4]); a.r(1, 13, 24, 1, metal[3]);
      a.r(2, 47, 22, 1, INK);
      for (let k = 0; k < 3; k++) {
        const y = 15 + k * 11, open = k === roll(5) ? 1 : 0;
        a.r(2, y - 1, 22, 11, INK); a.panel(3, y, 20, 9, metal, 2); if (open) { a.r(4, y - 2, 18, 2, paper[3]); a.r(6, y - 3, 5, 2, gold[2]); a.r(13, y - 3, 5, 2, blue[2]); }
        a.r(9, y + 2, 8, 3, metal[0]); a.r(10, y + 3, 6, 1, paper[4]); a.r(8, y + 6, 10, 1, metal[4]); a.r(8, y + 7, 10, 1, metal[0]);
      }
      a.r(21, 16, 1, 1, metal[4]);
      const top = roll(3);
      if (top === 0) CLUTTER.duck(a, 7, 13); else if (top === 1) CLUTTER.books(a, 5, 13, o.accent, roll); else CLUTTER.tray(a, 5, 13, o.accent, roll);
      a.part(17, 30, 4, 4, b => { b.r(0, 0, 4, 4, o.accent[3]); b.r(0, 3, 4, 1, o.accent[1]); });
    },
  },
  bookshelf: {
    base(a, o) {
      const roll = dice(o.v + 41), ramp = o.v % 2 ? darkwood : wood;
      a.shade(3, 58, 54, 8);
      a.box(0, 0, 54, 63, ramp, 2); a.r(1, 1, 52, 3, ramp[3]); a.r(1, 1, 52, 1, ramp[4]); a.r(3, 63, 48, 1, INK);
      a.r(3, 5, 48, 54, INK);
      for (let s = 0; s < 4; s++) {
        const y = 6 + s * 14;
        a.r(4, y, 46, 11, ramp[0]); a.r(4, y, 46, 2, INK);
        let x = 5;
        const gapAt = 1 + roll(5);
        for (let n = 0; x < 48; n++) {
          if (n === gapAt && x < 36) {
            const kind = roll(4);
            if (kind === 0) a.part(x + 1, y + 3, 9, 8, b => { b.oval(4, 3, 3, 3, blue[2]); b.r(3, 1, 3, 2, green[2]); b.r(2, 4, 2, 1, green[2]); b.r(2, 7, 5, 1, gold[1]); });
            else if (kind === 1) a.part(x + 1, y + 1, 9, 10, b => { b.line(4, 6, 1, 1, green[2], 2); b.line(4, 6, 7, 0, green[3], 2); b.line(4, 6, 4, 2, green[1], 2); b.r(1, 6, 7, 4, clay[2]); b.r(1, 6, 7, 1, clay[3]); b.r(6, 7, 2, 3, clay[1]); });
            else if (kind === 2) a.part(x + 1, y + 2, 9, 9, b => { b.r(2, 0, 5, 4, gold[2]); b.r(2, 0, 1, 4, gold[4]); b.r(0, 0, 1, 3, gold[2]); b.r(8, 0, 1, 3, gold[2]); b.r(4, 4, 1, 3, gold[1]); b.r(2, 7, 5, 2, ramp[3]); });
            else a.part(x + 1, y + 5, 9, 6, b => { b.r(0, 0, 9, 6, CARD[2]); b.r(0, 0, 9, 1, CARD[4]); b.r(3, 2, 3, 2, paper[4]); });
            x += 12; continue;
          }
          const w = 2 + roll(3), h = 7 + roll(3), c = [red, blue, green, violet, clay, teal, paper, o.accent, plastic][roll(9)], i = c === paper ? 1 : 1 + roll(2);
          if (x + w > 49) break;
          a.r(x, y + 11 - h, w, h, c[i]); a.r(x, y + 11 - h, 1, h, c[i + 1]); a.r(x, y + 11 - h, w, 1, c[i + 2]);
          if (w > 2) { a.r(x + 1, y + 13 - h, w - 1, 1, c[Math.min(4, i + 2)]); a.r(x + 1, y + 9, w - 1, 1, c[i - 1]); }
          a.r(x + w, y + 11 - h, 1, h, INK);
          x += w + 1;
        }
        a.r(4, y + 11, 46, 2, ramp[3]); a.r(4, y + 11, 46, 1, ramp[4]); a.r(4, y + 13, 46, 1, INK);
      }
      a.r(51, 5, 2, 57, ramp[1]);
    },
  },
  whiteboard: {
    base(a, o) {
      const roll = dice(o.v + 53), ink = [blue[1], red[1], green[1], INK][roll(4)];
      a.shade(5, 49, 52, 6);
      for (const x of [7, 50]) { a.r(x, 36, 3, 14, metal[2]); a.r(x, 36, 1, 14, metal[4]); a.r(x - 4, 49, 11, 2, metal[2]); a.r(x - 4, 49, 11, 1, metal[3]); a.r(x - 4, 51, 3, 2, plastic[0]); a.r(x + 4, 51, 3, 2, plastic[0]); }
      a.box(0, 0, 60, 39, metal, 3); a.r(2, 2, 56, 34, metal[1]); a.r(3, 3, 54, 32, paper[4]); a.r(3, 34, 54, 1, paper[2]); a.r(56, 3, 1, 32, paper[2]);
      a.r(6, 6, 14, 1, ink); a.r(6, 7, 14, 1, ink); a.r(6, 9, 9, 1, metal[3]);
      const node = (x, y, c) => { a.r(x, y, 10, 6, c); a.r(x + 1, y + 1, 8, 4, paper[4]); a.r(x + 3, y + 2, 4, 1, c); a.r(x + 3, y + 4, 2, 1, metal[3]); };
      if (o.v % 2) {
        node(6, 13, ink); node(22, 13, red[2]); node(22, 24, blue[2]);
        a.r(16, 15, 5, 1, INK); a.p(19, 14, INK); a.p(19, 16, INK); a.r(26, 19, 1, 4, INK); a.p(25, 21, INK); a.p(27, 21, INK); a.r(11, 19, 1, 9, INK); a.r(11, 27, 10, 1, INK); a.p(19, 26, INK); a.p(19, 28, INK);
      } else {
        for (let i = 0; i < 3; i++) { a.r(6 + i * 10, 13, 8, 1, ink); if (i) a.r(4 + i * 10, 12, 1, 20, metal[4]); }
        for (let i = 0; i < 7; i++) { const c = [gold, red, blue, teal][roll(4)]; a.r(6 + (i % 3) * 10, 16 + Math.floor(i / 3) * 6, 7, 5, c[4] === '#b4d6e8' ? blue[3] : c[4]); a.r(6 + (i % 3) * 10, 20 + Math.floor(i / 3) * 6, 7, 1, c[2]); a.r(7 + (i % 3) * 10, 18 + Math.floor(i / 3) * 6, 4, 1, c[1]); }
      }
      for (let i = 0; i < 5; i++) { a.r(38, 9 + i * 5, 3, 3, INK); a.p(39, 10 + i * 5, i < 3 ? ink : paper[4]); a.r(43, 10 + i * 5, 6 + roll(7), 1, i < 3 ? metal[3] : ink); }
      a.box(12, 36, 36, 5, metal, 3); [red, blue, green].forEach((c, i) => { a.r(16 + i * 6, 37, 5, 2, c[2]); a.r(16 + i * 6, 37, 1, 2, c[4]); }); a.r(37, 36, 7, 3, plastic[1]); a.r(37, 38, 7, 1, paper[2]);
    },
  },
  'plant-tall': {
    base(a, o) {
      const roll = dice(o.v + 61);
      a.shade(11, 53, 18, 5);
      a.box(8, 40, 18, 5, o.accent, 2); a.r(10, 41, 14, 2, wood[0]);
      const tones = [green[1], green[2], green[3]];
      if (o.v % 3 === 0) {
        for (const [x, top, tip] of [[9, 14, 5], [24, 12, 28], [12, 6, 9], [21, 4, 24], [16, 1, 17], [10, 24, 3], [23, 22, 29]])
          a.part(0, 0, 34, 43, b => b.curve(17 + (x - 17) / 3, 42, x, 26, tip, top, (i, j, u) => { const w = u > 0.92 ? 1 : u > 0.75 ? 2 : 4; b.r(i - 1, j, w, 1, gold[1]); if (w > 2) { b.r(i, j, 2, 1, tones[1]); if (j % 4 < 2) b.r(i, j, 2, 1, tones[0]); } }));
      } else if (o.v % 3 === 1) {
        a.line(17, 42, 16, 14, wood[1], 2); a.line(17, 34, 24, 22, wood[1]); a.line(17, 36, 9, 26, wood[1]);
        for (const [x, y, s] of [[8, 27, 5], [26, 24, 5], [16, 28, 5], [5, 17, 4], [28, 14, 4], [22, 17, 5], [11, 13, 5], [17, 7, 6], [24, 7, 4], [9, 6, 4]])
          a.part(x - s, y - s, s * 2 + 1, s * 2 + 1, b => { b.oval(s, s, s, s - 1, tones[0]); b.oval(s - 1, s - 1, s - 1, s - 2, tones[1]); b.oval(s - 1, s - 2, s - 3, 1, tones[2]); b.line(s - 2, s + 1, s + 2, s - 1, green[4]); });
      } else {
        for (const [cx, cy, tx, ty] of [[6, 14, 2, 34], [28, 14, 30, 34], [8, 4, 3, 22], [26, 4, 30, 22], [11, 1, 5, 11], [23, 1, 29, 11], [17, 7, 16, 3]])
          a.part(0, 0, 34, 43, b => {
            const spine = [];
            b.curve(17, 42, cx, cy, tx, ty, (i, j, u) => spine.push([i, j, u]));
            spine.forEach(([i, j, u]) => { const s = u < 0.35 ? 0 : Math.round(3 * Math.sin(Math.PI * (u - 0.3) / 0.75)); b.r(i - s, j, s * 2 + 1, 1, tones[(i + j) % 3 ? 1 : 0]); });
            spine.forEach(([i, j, u]) => b.p(i, j, green[u < 0.35 ? 2 : 3]));
          });
      }
      a.box(9, 44, 16, 13, o.accent, 2); a.r(10, 45, 14, 1, o.accent[1]); a.r(11, 46, 2, 9, o.accent[3]); a.r(21, 46, 3, 10, o.accent[1]); a.r(10, 50, 14, 1, o.accent[4]);
      a.r(12 + roll(3), 43, 2, 1, green[1]);
    },
  },
  'plant-small': {
    base(a, o) {
      a.shade(6, 22, 12, 4);
      if (o.v % 3 === 2) { CLUTTER.cactus(a, 4, 24, o.accent); return; }
      for (const [tx, ty] of [[2, 12], [17, 12], [3, 5], [16, 4], [7, 1], [12, 1], [9, 6]])
        a.part(0, 0, 20, 17, b => { b.curve(10, 16, (10 + tx) / 2, ty - 1, tx, ty, (i, j, u) => { b.r(i - (u > 0.4 ? 1 : 0), j, u > 0.4 && u < 0.9 ? 3 : 1, 1, green[1]); }); b.curve(10, 16, (10 + tx) / 2, ty - 1, tx, ty, (i, j) => b.p(i, j, green[3])); });
      if (o.v % 3 === 0) for (const [x, y] of [[4, 6], [15, 5], [9, 3]]) { a.r(x - 1, y, 3, 1, red[3]); a.r(x, y - 1, 1, 3, red[3]); a.p(x, y, gold[4]); }
      a.box(4, 14, 12, 4, o.accent, 3); a.box(5, 17, 10, 8, o.accent, 2); a.r(12, 18, 2, 6, o.accent[1]);
    },
  },
  lamp: {
    key: o => o.on,
    base(a, o) {
      a.shade(5, 52, 16, 6);
      a.r(10, 18, 2, 36, metal[2]); a.r(10, 18, 1, 36, metal[4]); a.r(9, 34, 4, 2, gold[1]); a.r(9, 34, 4, 1, gold[2]);
      a.box(4, 52, 14, 5, metal, 2); a.r(7, 51, 8, 2, metal[3]);
      a.part(1, 1, 20, 18, b => {
        for (let j = 0; j < 18; j++) {
          const inset = Math.round((17 - j) / 4), c = o.on ? gold[4] : paper[2];
          b.r(inset, j, 20 - inset * 2, 1, c); b.r(inset, j, 2, 1, o.on ? paper[4] : paper[3]); b.r(17 - inset, j, 3, 1, o.on ? gold[2] : paper[1]);
        }
        b.r(4, 0, 12, 1, o.accent[2]); b.r(0, 16, 20, 2, o.accent[2]); b.r(0, 17, 20, 1, o.accent[1]);
        for (const x of [6, 10, 14]) b.line(x, 2, x + Math.sign(x - 10), 15, o.on ? paper[4] : paper[1]);
      });
      a.r(14, 20, 1, 7, metal[3]); a.p(14, 27, gold[2]);
      if (o.on) a.r(8, 19, 6, 1, paper[4]);
    },
  },
  rug: {
    base(a, o) {
      const c = o.accent;
      a.r(3, 1, 90, 44, c[1]); a.r(3, 1, 90, 1, c[2]);
      for (let y = 1; y < 45; y += 2) { a.r(1, y, 2, 1, paper[2]); a.r(93, y, 2, 1, paper[2]); }
      a.r(6, 4, 84, 38, c[2]); a.r(8, 6, 80, 34, c[1]); a.r(10, 8, 76, 30, c[0]); a.r(11, 9, 74, 28, c[1]);
      for (let x = 8; x < 88; x += 4) { a.r(x + 1, 5, 2, 1, c[4]); a.r(x + 1, 40, 2, 1, c[4]); }
      for (let y = 8; y < 38; y += 4) { a.r(7, y + 1, 1, 2, c[4]); a.r(88, y + 1, 1, 2, c[4]); }
      const diamond = (cx, cy, s, tone) => { for (let j = -s; j <= s; j++) { const half = (s - Math.abs(j)) * 2; a.r(cx - half, cy + j, half * 2 + 1, 1, tone); } };
      for (const x of [27, 48, 69]) { diamond(x, 23, 8, c[0]); diamond(x, 23, 7, c[2]); diamond(x, 23, 5, c[1]); diamond(x, 23, 3, c[3]); diamond(x, 23, 1, c[0]); a.p(x, 23, c[4]); }
      for (const x of [16, 37, 58, 79]) for (const y of [13, 33]) { diamond(x, y, 2, c[2]); a.r(x - 1, y, 3, 1, c[4]); }
      const roll = dice(o.v + 71);
      for (let i = 0; i < 90; i++) { const x = 11 + roll(74), y = 9 + roll(28); a.each(x, y, 2, 1, k => { const at = c.indexOf(a.data[k]); if (at > 0) a.data[k] = c[at - 1]; }); }
    },
  },
  'water-cooler': {
    base(a) {
      a.shade(4, 42, 18, 7);
      a.box(1, 20, 18, 27, plastic, 4); a.r(2, 21, 16, 2, paper[4]); a.r(15, 23, 3, 23, plastic[3]); a.r(3, 47, 3, 1, INK); a.r(14, 47, 3, 1, INK);
      a.box(4, 25, 12, 10, plastic, 1); a.r(6, 26, 2, 4, blue[2]); a.r(12, 26, 2, 4, red[2]); a.p(6, 26, blue[3]); a.p(12, 26, red[4]); a.r(5, 33, 10, 1, metal[3]);
      a.r(4, 38, 10, 1, plastic[3]); a.r(4, 40, 10, 1, plastic[3]); a.r(4, 42, 10, 1, plastic[3]);
      a.r(6, 17, 8, 4, blue[1]);
      a.part(3, 1, 14, 17, b => { b.r(2, 0, 10, 17, blue[2]); b.r(0, 2, 14, 12, blue[2]); b.r(1, 1, 12, 1, blue[3]); b.r(1, 14, 12, 1, blue[2]); b.r(1, 4, 12, 1, paper[4]); b.r(2, 5, 2, 8, blue[3]); b.r(11, 5, 2, 9, blue[1]); b.r(0, 8, 14, 1, blue[1]); b.r(0, 9, 14, 1, blue[3]); });
      a.part(15, 25, 4, 12, b => { b.r(0, 0, 4, 12, paper[4]); b.r(3, 0, 1, 12, paper[2]); for (let j = 1; j < 12; j += 2) b.r(0, j, 4, 1, paper[2]); });
    },
    live(l, o) {
      const n = Math.floor(o.t * 5 + o.v) % 60;
      if (n < 9) { l.r(9, 15 - n, 2, 1, paper[4]); l.p(9, 14 - n, paper[4]); if (n > 2) l.p(7, 17 - n, blue[3]); }
    },
  },
  printer: {
    base(a, o) {
      a.shade(3, 38, 37, 7);
      drawers(a, 2, 27, 34, 16, 2, plastic, 2); a.r(4, 43, 5, 1, INK); a.r(29, 43, 5, 1, INK);
      a.r(5, 30, 6, 3, paper[4]); a.r(6, 31, 3, 1, paper[0]);
      a.box(0, 9, 38, 19, plastic, 3); a.r(1, 10, 36, 3, plastic[4]); a.r(1, 26, 36, 1, plastic[2]);
      a.box(4, 17, 25, 8, plastic, 0); a.r(6, 21, 21, 3, paper[4]); a.r(6, 23, 21, 1, paper[2]); a.r(9, 21, 10, 1, paper[1]); a.r(6, 18, 21, 1, INK);
      a.box(3, 3, 26, 8, plastic, 2); a.r(4, 4, 24, 2, plastic[4]); a.r(6, 8, 20, 1, plastic[1]);
      a.part(8, 1, 17, 3, b => { b.r(0, 0, 17, 4, paper[4]); b.r(3, 1, 9, 1, paper[1]); b.r(3, 3, 7, 1, paper[1]); });
      a.box(28, 12, 9, 9, plastic, 1); a.r(30, 18, 2, 1, o.accent[3]); a.r(33, 18, 2, 1, plastic[3]);
    },
    live(l, o) { l.r(30, 14, 5, 3, o.on ? blue[2] : GLASS[1]); if (o.on) { l.r(31, 15, 3, 1, paper[4]); l.p(35, 23, Math.floor(o.t * 2) % 2 ? teal[3] : teal[1]); } else l.p(35, 23, plastic[1]); },
  },
  bin: {
    base(a, o) {
      const roll = dice(o.v + 83);
      a.shade(4, 15, 12, 6);
      a.part(3, 1, 6, 5, b => { b.oval(2, 3, 2, 2, paper[3]); b.p(1, 2, paper[4]); b.p(3, 4, paper[0]); b.p(2, 3, paper[1]); });
      a.part(8, 2, 5, 5, b => { b.oval(2, 2, 2, 2, paper[4]); b.p(3, 3, paper[1]); b.p(1, 2, paper[2]); });
      if (roll(2)) a.part(6, 1, 3, 7, b => { b.r(0, 0, 3, 8, gold[4]); b.r(1, 1, 1, 4, gold[1]); });
      a.box(1, 5, 14, 4, metal, 3);
      for (let j = 0; j < 11; j++) { const s = j >> 2; a.r(2 + (s >> 1), 8 + j, 12 - (s >> 1) * 2, 1, metal[1]); for (let x = 2 + (s >> 1); x < 14 - (s >> 1); x++) if ((x + j) % 3 === 0) a.p(x, 8 + j, metal[3]); }
      a.r(3, 18, 10, 1, metal[2]); a.r(3, 8, 1, 10, metal[3]);
    },
  },
  'reception-desk': {
    base(a, o) {
      const roll = dice(o.v + 97), c = o.accent;
      a.shade(4, 44, 110, 8);
      a.box(2, 26, 108, 24, wood, 2);
      for (let x = 6; x < 108; x += 9) { a.r(x, 28, 1, 18, wood[1]); a.r(x + 1, 28, 1, 18, wood[3]); a.r(x + 4, 31 + roll(9), 1, 5, wood[1]); }
      a.r(3, 45, 106, 4, darkwood[1]); a.r(3, 45, 106, 1, darkwood[3]); a.r(3, 40, 106, 2, c[2]); a.r(3, 42, 106, 1, c[1]);
      a.box(41, 30, 30, 10, c, 1); a.r(44, 33, 5, 4, c[3]); a.r(45, 34, 3, 2, c[1]); a.r(52, 33, 15, 1, c[4]); a.r(52, 36, 11, 1, c[3]);
      tabletop(a, 0, 13, 112, 12, 2, wood, roll);
      a.part(6, 1, 26, 19, b => { b.r(0, 0, 26, 15, plastic[2]); b.r(0, 0, 26, 1, plastic[4]); b.r(0, 14, 26, 1, plastic[0]); b.r(25, 0, 1, 15, plastic[1]); b.r(11, 5, 4, 4, c[2]); b.r(12, 6, 2, 2, c[4]); b.r(4, 11, 7, 1, plastic[1]); b.r(15, 11, 7, 1, plastic[1]); b.r(11, 15, 4, 2, metal[2]); b.r(7, 17, 12, 2, metal[3]); b.r(7, 18, 12, 1, metal[1]); });
      a.part(43, 15, 21, 9, b => { b.r(0, 0, 21, 9, c[1]); b.r(1, 0, 9, 8, paper[4]); b.r(11, 0, 9, 8, paper[4]); b.r(10, 0, 1, 8, paper[1]); for (const j of [2, 4, 6]) { b.r(2, j, 6, 1, paper[1]); b.r(12, j, j === 6 ? 3 : 7, 1, paper[1]); } });
      a.line(61, 21, 67, 15, blue[1], 2); a.p(67, 15, blue[3]);
      a.part(72, 17, 8, 6, b => { b.p(3, 0, gold[4]); b.p(4, 0, gold[2]); b.r(1, 2, 6, 2, gold[2]); b.r(2, 1, 4, 1, gold[4]); b.r(0, 4, 8, 2, darkwood[1]); b.r(5, 2, 2, 2, gold[1]); });
      a.part(87, 1, 17, 22, b => {
        for (const [x, y, h] of [[3, 5, red], [8, 2, clay], [13, 5, violet], [6, 8, paper], [11, 9, red]]) { b.line(8, 14, x, y, green[2]); b.r(x - 1, y - 1, 3, 3, h[3]); b.r(x, y - 2, 1, 5, h[3]); b.r(x - 2, y, 5, 1, h[3]); b.p(x, y, gold[4]); }
        b.r(4, 11, 3, 2, green[3]); b.r(10, 12, 4, 2, green[2]); b.r(5, 13, 7, 9, c[2]); b.r(5, 13, 1, 9, c[4]); b.r(10, 13, 2, 9, c[1]); b.r(4, 13, 9, 1, c[3]);
      });
    },
  },
  boxes: {
    base(a, o) {
      const crate = (x, y, w, h, tape) => {
        a.box(x, y + 6, w, h - 6, CARD, 2); a.r(x, y, w, 7, INK); a.r(x + 1, y + 1, w - 2, 5, CARD[3]); a.r(x + 1, y + 1, w - 2, 1, CARD[4]); a.r(x + 1, y + 3, w - 2, 1, CARD[2]);
        const m = x + (w >> 1) - 2; a.r(m, y + 1, 4, 5, tape[4]); a.r(m, y + 7, 4, 4, tape[3]); a.p(m, y + 11, tape[3]); a.p(m + 2, y + 11, tape[3]);
      };
      a.shade(3, 34, 45, 7);
      crate(0, 14, 25, 26, paper);
      a.r(3, 30, 7, 6, paper[4]); a.r(4, 31, 5, 1, INK); a.r(4, 33, 3, 1, paper[0]); a.r(4, 35, 1, 1, INK); a.r(6, 35, 2, 1, INK);
      a.r(18, 32, 1, 5, CARD[0]); a.r(17, 33, 3, 1, CARD[0]); a.r(21, 32, 1, 5, CARD[0]); a.r(20, 33, 3, 1, CARD[0]);
      crate(23, 20, 23, 20, o.accent);
      a.r(26, 32, 6, 1, CARD[0]); a.r(26, 34, 8, 1, CARD[1]); a.r(39, 31, 4, 5, paper[3]); a.r(40, 32, 2, 1, INK); a.r(40, 34, 2, 1, INK);
      if (o.v % 2) crate(5, 0, 19, 16, paper);
      else {
        a.r(3, 6, 20, 11, INK); a.r(4, 7, 18, 9, CARD[0]); a.part(5, 1, 6, 8, b => { b.r(0, 0, 6, 9, blue[2]); b.r(0, 0, 1, 9, blue[3]); b.r(2, 2, 3, 1, paper[4]); }); a.part(12, 2, 4, 7, b => { b.r(0, 0, 4, 7, red[2]); b.r(0, 0, 4, 1, red[4]); });
        a.line(18, 8, 20, 1, plastic[4]); a.r(4, 9, 18, 7, CARD[2]); a.r(4, 9, 18, 1, CARD[4]); a.r(1, 7, 3, 4, CARD[3]); a.r(22, 7, 3, 4, CARD[1]); a.r(8, 12, 7, 1, CARD[0]);
      }
      a.box(28, 11, 14, 10, CARD, 3); a.r(29, 15, 12, 2, o.accent[2]); a.r(34, 12, 2, 8, o.accent[2]); a.r(34, 12, 1, 8, o.accent[3]);
    },
  },
  'wall-clock': {
    base(a, o) {
      a.shade(4, 13, 14, 6);
      a.oval(9, 9, 8, 8, o.accent[1]); a.oval(9, 8, 7, 7, o.accent[3]); a.oval(9, 9, 7, 7, o.accent[2]); a.oval(9, 9, 6, 6, paper[4]);
      a.r(6, 15, 7, 1, paper[2]); [[9, 3], [9, 15], [3, 9], [15, 9]].forEach(([x, y]) => a.p(x, y, INK)); [[6, 4], [12, 4], [4, 6], [14, 6], [4, 12], [14, 12], [6, 14], [12, 14]].forEach(([x, y]) => a.p(x, y, paper[0]));
    },
    live(l, o) {
      const hand = (turn, len, c) => l.line(9, 9, 9 + Math.round(Math.sin(turn * Math.PI * 2) * len), 9 - Math.round(Math.cos(turn * Math.PI * 2) * len), c);
      hand((o.hour % 12) / 12, 3, INK); hand(o.hour % 1, 5, INK); l.p(9, 9, red[2]);
    },
  },
  'wall-window': {
    key: o => sky(o.hour).name,
    base(a, o) {
      const s = sky(o.hour), roll = dice(o.v + 101);
      a.shade(2, 4, 57, 33);
      a.box(1, 0, 56, 32, paper, 3); a.r(4, 3, 50, 26, INK);
      s.bands.forEach((c, i) => a.r(5, 4 + i * 6, 48, 6, c));
      s.bands.slice(1).forEach((c, i) => { for (let x = 5; x < 53; x += 2) a.p(x, 9 + i * 6, c); });
      if (s.stars) for (let i = 0; i < 16; i++) a.p(5 + roll(48), 4 + roll(12), i % 4 ? s.stars : paper[4]);
      let x = 5;
      while (x < 53) {
        const w = Math.min(5 + roll(6), 53 - x), h = 6 + roll(11);
        a.r(x, 28 - h, w, h, s.town[roll(2)]); a.r(x, 28 - h, 1, h, s.town[2]); if (roll(3) === 0) a.r(x + (w >> 1), 26 - h, 1, 2, s.town[0]);
        for (let j = 30 - h; j < 27; j += 2) for (let i = x + 2; i < x + w - 1; i += 2) if (roll(3)) a.p(i, j, roll(3) === 0 ? s.lamp : s.town[2]);
        x += w;
      }
      a.r(27, 3, 4, 26, INK); a.r(28, 3, 2, 26, paper[3]); a.r(28, 3, 1, 26, paper[4]); a.r(5, 16, 48, 1, INK); a.r(5, 15, 48, 1, paper[2]);
      for (const gx of [9, 34]) for (let i = 0; i < 5; i++) a.p(gx + 5 - i, 5 + i, s.shine);
      a.box(0, 30, 58, 6, paper, 3); a.r(1, 31, 56, 1, paper[4]); a.r(1, 34, 56, 1, paper[1]);
      if (o.v % 3 === 0) a.part(8, 22, 9, 10, b => { b.line(4, 6, 1, 1, green[2], 2); b.line(4, 6, 7, 1, green[3], 2); b.line(4, 6, 4, 0, green[1], 2); b.r(1, 6, 7, 4, clay[2]); b.r(1, 6, 7, 1, clay[4]); });
      else if (o.v % 3 === 1) { a.r(5, 4, 48, 6, INK); for (let j = 4; j < 9; j += 2) { a.r(5, j, 48, 1, paper[3]); a.r(5, j + 1, 48, 1, paper[1]); } a.r(50, 9, 1, 8, paper[4]); a.p(50, 17, gold[2]); }
    },
    live(l, o) {
      const falls = weather();
      if (!falls) return;
      const [fast, count, color] = falls === 'snow' ? [4, 16, paper[4]] : [26, 11, blue[4]], pot = o.v % 3 === 0, blind = o.v % 3 === 1;
      for (let i = 0; i < count; i++) {
        const y = 4 + (Math.floor(o.t * fast * (1 + (i % 3) * 0.25)) + i * 17) % 24, x = 6 + (i * 29 + (falls === 'snow' ? Math.round(Math.sin(o.t * 0.8 + i) * 1.5) : 0) + 46) % 46;
        if ((x > 25 && x < 32) || y === 15 || y === 16 || (blind && (y < 10 || x === 50)) || (pot && y > 20 && x < 19)) continue;
        l.r(x, y, 1, falls === 'rain' && y < 14 ? 2 : 1, color);
      }
    },
  },
  'wall-poster': {
    base(a, o) {
      const c = o.accent, d = o.v % 5;
      a.shade(2, 2, 24, 32);
      a.box(0, 0, 24, 32, d % 2 ? plastic : wood, 1); a.r(2, 2, 20, 28, paper[4]); a.r(3, 3, 18, 22, c[1]); a.r(6, 27, 12, 1, paper[0]); a.r(8, 28, 8, 1, paper[1]);
      if (d === 0) { a.r(3, 3, 18, 8, c[2]); a.oval(15, 8, 3, 3, paper[4]); for (let i = 0; i < 12; i++) { a.r(9 - (i >> 1), 12 + i, i + 1, 1, c[0]); a.r(16 - (i >> 1), 15 + Math.min(i, 9), Math.min(i, 9) + 1, 1, c[1] === c[0] ? c[2] : INK); } a.r(8, 12, 2, 2, paper[4]); a.p(7, 14, paper[4]); a.p(10, 14, paper[4]); a.r(3, 22, 18, 3, c[0]); }
      else if (d === 1) { a.r(3, 3, 18, 22, GLASS[0]); a.stamp(6, 9, ['c......', 'cc.....', '.cc....', '..cc...', '.cc....', 'cc.....', 'c......'], { c: c[3] }); a.r(12, 15, 6, 2, paper[4]); a.r(3, 3, 18, 3, GLASS[2]); a.p(5, 4, c[3]); a.p(7, 4, c[2]); a.r(6, 20, 9, 1, GLASS[3]); a.r(6, 22, 6, 1, GLASS[3]); }
      else if (d === 2) { for (let j = 0; j < 3; j++) for (let i = 0; i < 3; i++) { const k = (i * 2 + j) % 4, px = 3 + i * 6, py = 3 + j * 7; a.r(px, py, 6, 7, c[[1, 2, 0, 3][k]]); if (k === 1) a.oval(px + 2, py + 3, 2, 2, paper[4]); else if (k === 3) for (let n = 0; n < 6; n++) a.r(px, py + 1 + n, n + 1, 1, c[1]); else if (k === 0) a.r(px + 1, py + 2, 4, 3, c[4]); else a.r(px, py + 3, 6, 1, c[3]); } a.r(3, 24, 18, 1, c[0]); }
      else if (d === 3) { a.r(3, 3, 18, 22, violet[0]); for (const [x, y] of [[5, 5], [17, 7], [6, 13], [18, 16], [14, 4], [4, 20]]) a.p(x, y, paper[4]); a.part(8, 6, 8, 13, b => { b.r(2, 0, 4, 2, c[2]); b.r(1, 2, 6, 8, paper[4]); b.r(5, 2, 2, 8, paper[2]); b.r(3, 4, 2, 2, blue[2]); b.r(0, 7, 1, 4, c[2]); b.r(7, 7, 1, 4, c[1]); b.r(2, 10, 4, 1, metal[2]); b.r(3, 11, 2, 2, gold[2]); }); a.r(11, 20, 2, 3, gold[4]); }
      else { a.oval(12, 13, 7, 7, c[3]); a.oval(12, 13, 5, 5, c[1]); a.oval(12, 13, 3, 3, c[4]); a.r(12, 4, 1, 19, paper[4]); a.r(4, 13, 17, 1, paper[4]); a.oval(12, 13, 1, 1, c[0]); }
      for (let i = 0; i < 4; i++) a.p(18 - i, 4 + i, paper[4]);
    },
  },
  'wall-screen': {
    base(a, o) {
      a.shade(2, 3, 60, 33);
      a.box(0, 0, 60, 34, plastic, 1); a.r(2, 2, 56, 29, INK); a.r(28, 32, 4, 1, o.accent[3]);
    },
    // Colour and motion only: a made-up chart would read as real data.
    live(l, o) {
      const c = o.accent;
      if (!o.on) { l.g.drawImage(cached('screen|54|27|wall', () => screenArt(54, 27, 'asleep', 0, false, c)), l.x + 3, l.y + 3); return; }
      l.r(3, 3, 54, 27, GLASS[0]);
      [[6, 6], [14, 9], [20, 5], [31, 8], [38, 5], [53, 7], [27, 12]].forEach(([x, y], i) => l.p(x, y, Math.floor(o.t + i * 0.7) % 4 ? GLASS[4] : paper[4]));
      l.oval(46, 8, 3, 3, c[4]); l.oval(48, 7, 3, 3, GLASS[0]);
      for (let k = 0; k < 3; k++) for (let i = 0; i < 27; i++) {
        const y = Math.round(16 + k * 4 + Math.sin(i / 3.5 + o.t * (0.5 + k * 0.25) + k * 2) * (5 - k));
        l.r(3 + i * 2, 3 + y - 3, 2, 1, c[3 - k]); l.r(3 + i * 2, 3 + y - 2, 2, 27 - y + 2, c[2 - Math.min(2, k)]);
      }
    },
  },
  'cable-tray': {
    base(a, o) {
      const roll = dice(o.v + 113);
      a.r(4, 1, 2, 3, metal[2]); a.r(57, 1, 2, 3, metal[2]);
      a.box(0, 3, 64, 7, metal, 2); a.r(1, 4, 62, 1, metal[4]);
      for (let x = 3; x < 61; x += 6) { a.r(x, 6, 4, 2, INK); a.r(x, 6, 4, 1, metal[0]); }
      [o.accent, blue, red, plastic, teal].forEach((c, i) => {
        const x = 3 + i * 12 + roll(3), w = 7 + roll(3);
        a.part(0, 0, 64, 13, b => b.curve(x, 7, x + (w >> 1), 17 + roll(3), x + w, 7, (px, py) => { b.r(px, Math.min(py, 12), 1, 1, c[2]); }));
        a.r(x - 1, 5, 3, 3, INK); a.r(x, 5, 1, 2, c[3]); a.r(x + w - 1, 5, 3, 3, INK); a.r(x + w, 5, 1, 2, c[3]);
      });
    },
  },
  pinboard: {
    base(a, o) {
      const roll = dice(o.v + 127);
      a.shade(2, 2, 46, 30);
      a.box(0, 0, 46, 30, wood, 2); a.r(2, 2, 42, 26, INK); a.r(3, 3, 40, 24, CARD[2]);
      for (let i = 0; i < 70; i++) a.p(3 + roll(40), 3 + roll(24), CARD[1 + roll(3)]);
      const spots = [[5, 5, 9, 10], [17, 4, 11, 8], [32, 6, 8, 9], [7, 17, 11, 8], [21, 14, 8, 11], [32, 17, 9, 8]], pins = [];
      spots.forEach(([x, y, w, h], i) => {
        const c = [paper, gold, o.accent, paper, red, violet][(i + roll(2)) % 6];
        a.r(x + 1, y + 1, w, h, CARD[0]); a.r(x, y, w, h, c === paper ? paper[4] : c[4]); a.r(x, y + h - 1, w, 1, c === paper ? paper[2] : c[3] === gold[3] ? gold[2] : c[3]);
        if (i % 3 === 1) { a.r(x + 1, y + 1, w - 2, h - 3, blue[2]); a.r(x + 1, y + h - 5, w - 2, 3, green[2]); a.p(x + 3, y + h - 5, paper[4]); }
        else for (let j = 3; j < h - 1; j += 2) a.r(x + 2, y + j, w - 4 - roll(3), 1, c === paper ? paper[0] : c[1]);
        pins.push([x + (w >> 1), y]);
      });
      a.line(...pins[0], ...pins[4], red[2]); a.line(...pins[4], ...pins[2], red[2]);
      pins.forEach(([x, y], i) => { a.r(x, y, 2, 2, [red, blue, teal][i % 3][2]); a.p(x, y, [red, blue, teal][i % 3][3]); a.p(x + 1, y + 2, CARD[0]); });
    },
  },
  'coat-stand': {
    base(a, o) {
      const c = BRIGHT[o.v % 5], d = BRIGHT[(o.v + 2) % 5];
      a.shade(5, 52, 20, 6);
      a.r(13, 2, 3, 50, wood[2]); a.r(13, 2, 1, 50, wood[4]); a.r(15, 2, 1, 50, wood[1]); a.oval(14, 2, 2, 1, wood[3]);
      a.line(13, 9, 5, 4, wood[2], 2); a.line(15, 9, 22, 4, wood[2], 2); a.line(13, 50, 5, 56, wood[2], 3); a.line(15, 50, 21, 56, wood[1], 3); a.r(12, 50, 5, 7, wood[2]); a.r(12, 50, 1, 7, wood[4]);
      a.part(1, 6, 12, 33, b => { b.r(4, 0, 3, 2, c[1]); b.r(2, 2, 8, 4, c[2]); b.r(1, 5, 10, 24, c[2]); b.r(0, 8, 3, 18, c[1]); b.r(0, 8, 1, 17, c[2]); b.r(1, 5, 1, 4, c[3]); b.r(6, 4, 1, 25, c[0]); b.r(9, 6, 2, 23, c[1]); b.r(4, 6, 1, 22, c[3]); for (const j of [9, 15, 21]) b.p(7, j, c[4]); b.r(7, 23, 3, 1, c[0]); b.r(2, 29, 8, 1, c[1]); });
      a.part(17, 7, 7, 25, b => { b.r(1, 0, 4, 3, d[2]); b.r(0, 3, 3, 20, d[2]); b.r(4, 2, 3, 16, d[1]); for (let j = 5; j < 22; j += 4) b.r(0, j, 3, 2, d[4]); for (let j = 4; j < 18; j += 4) b.r(4, j, 3, 2, d[3]); b.r(0, 23, 1, 2, d[3]); b.r(2, 23, 1, 2, d[3]); b.r(4, 18, 1, 2, d[2]); b.r(6, 18, 1, 2, d[2]); });
    },
  },
};


function rackUnit(o, k) { return [0, 1, 2, 3, 0, 1, 1, 2, 0, 3][(o.v * 3 + k * 7) % 10]; }

function chair(a, o, w, h) {
  const c = o.accent, m = w >> 1, seatY = h - 12, back = 9;
  if (o.dir === 's' && o.part === 'back') {
    a.part(4, 1, w - 8, seatY, b => { b.r(1, 0, w - 10, seatY, c[1]); b.r(0, 1, w - 8, seatY - 1, c[1]); b.r(2, 2, w - 12, seatY - 3, c[0]); b.r(1, 0, w - 10, 1, c[2]); });
    return;
  }
  a.shade(3, h - 4, w - 4, 5);
  a.line(m - 1, h - 5, 3, h - 3, metal[2], 2); a.line(m, h - 5, w - 5, h - 3, metal[1], 2); a.r(m - 1, h - 6, 2, 4, metal[2]);
  for (const x of [2, m - 1, w - 5]) { a.r(x, h - 3, 3, 2, plastic[0]); a.p(x, h - 3, plastic[2]); }
  a.r(m - 2, seatY + 3, 4, h - seatY - 8, metal[1]); a.r(m - 2, seatY + 3, 1, h - seatY - 8, metal[3]);
  a.r(m - 5, seatY + 3, 10, 1, metal[1]);
  a.box(3, seatY - 1, w - 6, 5, c, 1); a.r(4, seatY, w - 8, 1, c[2]);
  if (o.dir === 'n') a.part(4, seatY - back - 1, w - 8, back, b => {
    const W = w - 8;
    b.r(1, 0, W - 2, back, c[2]); b.r(0, 1, W, back - 2, c[2]); b.r(1, 0, W - 2, 1, c[4]); b.r(0, 1, 1, back - 3, c[3]);
    b.r(W - 1, 1, 1, back - 2, c[1]); b.r(1, back - 1, W - 2, 1, c[1]);
    b.r(2, 2, W - 4, back - 4, c[1]); for (let y = 2; y < back - 2; y++) for (let x = 2 + (y % 2); x < W - 2; x += 2) b.p(x, y, c[0]);
    b.r((W >> 1) - 1, back - 3, 2, 3, metal[2]); b.r((W >> 1) - 1, back - 3, 1, 3, metal[3]);
  });
  for (const x of [0, w - 5]) { a.box(x, seatY - 5, 5, 4, plastic, 2); a.r(x + 1, seatY - 4, 3, 1, plastic[3]); a.r(x + 1, seatY - 1, 3, 3, INK); a.r(x + 2, seatY - 1, 1, 2, metal[3]); }
}

function painting(l, x, y, w, h, o) {
  const c = o.accent, design = o.v % 3, all = cached(`painting|${design}|${c[2]}`, () => {
    const b = new Buffer(w, h), roll = dice(design + 211);
    if (design === 0) {
      b.r(0, 0, w, h, blue[2]); b.r(0, 8, w, 6, violet[3]); b.r(0, 13, w, 4, clay[3]); b.oval(19, 11, 4, 4, gold[4]);
      for (let i = 0; i < 16; i++) { b.r(8 - (i >> 1), 9 + i, i + 1, 1, violet[1]); b.r(8 - (i >> 1), 9 + i, (i >> 1) + 1, 1, violet[2]); b.r(22 - (i >> 1), 14 + Math.min(i, 9), Math.min(i, 9) + 1, 1, violet[0]); }
      b.r(7, 9, 2, 2, paper[4]); b.r(0, 21, w, 9, green[1]); for (let i = 0; i < 24; i++) b.r(roll(w), 22 + roll(8), 2, 1, green[i % 2 ? 3 : 0]);
    } else if (design === 1) {
      b.r(0, 0, w, h, paper[2]); b.r(0, 21, w, 9, wood[2]); b.r(0, 21, w, 1, wood[4]);
      b.r(9, 14, 10, 12, c[2]); b.r(9, 14, 2, 12, c[3]); b.r(16, 15, 3, 11, c[1]); b.r(8, 13, 12, 2, c[3]);
      for (const [i, j, k] of [[7, 8, red], [14, 4, clay], [21, 8, violet], [11, 9, gold], [17, 10, red]]) { b.line(14, 13, i, j, green[1]); b.oval(i, j, 2, 2, k[2]); b.p(i, j, k[4]); b.p(i - 1, j - 1, paper[4]); }
    } else {
      b.r(0, 0, w, h, violet[0]); b.oval(14, 13, 8, 9, clay[3]); b.r(9, 21, 11, 9, c[1]); b.r(11, 20, 6, 4, clay[2]); b.r(17, 8, 4, 10, clay[2]);
      b.oval(14, 6, 9, 4, wood[0]); b.r(5, 6, 3, 12, wood[0]); b.r(10, 12, 2, 2, INK); b.r(16, 12, 2, 2, INK); b.r(12, 17, 4, 1, red[1]); b.p(13, 15, clay[1]); b.r(8, 23, 12, 1, c[3]);
    }
    for (let i = 0; i < 40; i++) { const at = roll(b.data.length); if (at % w < w - 2) b.data[at + 1] = b.data[at]; }
    return b.canvas();
  });
  const done = o.on ? Math.min(h, Math.floor((o.t * 2) % (h + 12))) : 0;
  if (!o.on) { l.line(x + 5, y + 20, x + 13, y + 8, paper[2]); l.line(x + 13, y + 8, x + 22, y + 20, paper[2]); l.r(x + 3, y + 21, 22, 1, paper[2]); l.r(x + 18, y + 5, 4, 1, paper[2]); return; }
  if (done) l.g.drawImage(all, 0, 0, w, done, l.x + x, l.y + y, w, done);
  if (done && done < h) for (let i = 0; i < w; i += 3) { const d = 1 + ((i * 7 + done * 3) % 4), rows = Math.min(d, h - done); l.g.drawImage(all, i, done, Math.min(2, w - i), rows, l.x + x + i, l.y + y + done, Math.min(2, w - i), rows); }
}

function sky(hour) {
  const day = { town: [metal[2], metal[3], metal[4]], lamp: paper[4], shine: paper[4] }, night = { town: [GLASS[1], GLASS[2], GLASS[3]], lamp: gold[4], shine: GLASS[4] };
  if (hour >= 8 && hour < 16) return { name: 'day', bands: [blue[2], blue[3], blue[3], '#a3c9de'], ...day };
  if (hour >= 6 && hour < 8) return { name: 'dawn', bands: [blue[1], violet[2], red[3], clay[4]], ...day, town: [violet[0], violet[1], violet[2]], lamp: gold[4] };
  if (hour >= 16 && hour < 19) return { name: 'dusk', bands: [violet[0], violet[1], red[2], clay[3]], ...night, stars: null, town: [violet[0], '#3b2c5f', violet[1]] };
  return { name: 'night', bands: [blue[0], blue[0], '#24365a', '#2a4068'], ...night, stars: plastic[3] };
}

// Snow on half of the days of winter, rain on half of the days of spring and autumn.
function weather(now = new Date()) {
  const month = now.getMonth(), wet = hash(`${month}-${now.getDate()}`) % 2;
  if ((month === 11 || month < 2) && wet) return 'snow';
  return [2, 3, 9, 10].includes(month) && wet ? 'rain' : '';
}

function localHour() {
  const now = new Date();
  return now.getHours() + now.getMinutes() / 60;
}

// Besides the contract's opts: hour (0-24, local time by default) for wall-clock and wall-window; dir ('n' or 's') and part ('back') for chairs.
export function drawItem(g, name, x, y, opts = {}) {
  const item = ITEMS[name], art = ART[name];
  if (!item || !art) throw new Error(`Unknown furniture: ${name}`);
  const o = { t: 0, accent: plastic, screen: 'empty', on: false, hour: localHour(), dir: 'n', part: '', ...opts, v: hash(opts.seed ?? 0) % 120 };
  if (!SCREENS.includes(o.screen)) throw new Error(`Unknown screen state: ${o.screen}`);
  const left = Math.round(x - item.w / 2), top = Math.round(y) - item.h;
  const key = `${name}|${o.v}|${o.accent.join()}|${art.key ? art.key(o) : ''}`;
  const base = cached(key, () => {
    const b = new Buffer(item.w, item.h, PAD);
    art.base(b, o);
    b.outline();
    return b.canvas();
  });
  g.imageSmoothingEnabled = false;
  g.drawImage(base, left - PAD, top - PAD);
  if (art.live) art.live(new Live(g, left, top), o);
}
