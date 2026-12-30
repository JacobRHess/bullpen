// The Mind: the latest steps of one agent as a trail of nodes at the top of its brain, the newest one glowing.
import { make, put } from './dom.js';
import { INK, RAMP } from './palette.js';
import { ICON, NAMES, drawIcon } from './thought-icons.js';
import { letters, unmarked } from './words.js';

const U = 2, NODE = 40, STEP = 48, PHONE_STEP = 45, SPARK_MS = 90, EDGE = 12;
// Heights of neighbouring nodes, in screen pixels. A step keeps its height while the trail moves on.
const WAVE = [6, -7, 2, -4, 8, -2];
const RINGS = { think: RAMP.violet, say: RAMP.plastic, told: RAMP.blue, failed: RAMP.red, found: RAMP.gold, ask: RAMP.gold, test: RAMP.teal, edit: RAMP.clay };
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const count = new WeakMap();

// Cut first, because a step can be long and only two lines of it show.
const brief = (text) => { const line = letters(unmarked((text ?? '').slice(0, 1000).replace(/\s+/g, ' ').trim())); return line.length > 240 ? `${line.slice(0, 239).join('').trimEnd()}…` : line.join(''); };
/** What a step is called, and its first words. */
export function describe(step) {
  if (step.kind === 'did' || step.kind === 'made') return [`${step.title}${step.outcome && !step.running ? `, ${step.outcome}` : ''}`, ''];
  return [step.kind === 'thought' && step.text ? 'Thought' : NAMES[step.kind === 'thought' ? 'think' : step.kind === 'said' ? 'say' : step.sort], brief(step.text)];
}

function medal(sort, now) {
  const c = make('canvas'), size = NODE / U;
  c.width = c.height = size;
  const g = c.getContext('2d'), ramp = RINGS[sort] ?? RAMP.metal, mid = (size - 1) / 2;
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const d = Math.hypot(x - mid, y - mid);
    if (d > 10) continue;
    g.fillStyle = d > 9 ? INK : d > 7.9 ? (now ? RAMP.gold[4] : y < mid ? ramp[3] : ramp[2]) : ramp[0];
    g.fillRect(x, y, 1, 1);
  }
  drawIcon(g, sort, Math.floor((size - ICON) / 2), Math.floor((size - ICON) / 2));
  return c;
}

export class Mind {
  /** `jump(key)` shows a step in the feed. */
  constructor(jump) {
    this.jump = jump;
    this.path = make('canvas', 'path');
    this.path.setAttribute('aria-hidden', 'true');
    this.trail = make('div', 'trail', this.path);
    this.title = make('b');
    this.words = make('span');
    this.box = make('section', 'mind', this.trail, make('p', '', this.title, this.words));
    this.box.setAttribute('aria-label', 'Mind, the latest steps');
    this.nodes = new Map();
    this.steps = [];
    this.live = false;
    this.clear();
    new ResizeObserver(() => this.lay()).observe(this.trail);
    const tick = () => { if (this.live && !calm.matches && !document.hidden && !this.box.hidden && this.box.isConnected && this.spots.length) this.draw(); setTimeout(tick, SPARK_MS); };
    tick();
  }

  clear() {
    for (const n of this.nodes.values()) n.remove();
    this.nodes.clear();
    this.steps = [];
    this.spots = [];
    this.box.hidden = true;
  }

  /** `steps` are {key, step} as the feed shows them, oldest first. `live` is whether the last one is going on now. */
  show(steps, live) {
    this.steps = steps.filter(({ step }) => step?.sort).map((s, i, all) => ({ ...s, now: live && i === all.length - 1 }));
    this.live = live;
    this.box.hidden = !this.steps.length;
    this.lay();
  }

  lay() {
    const wide = this.trail.clientWidth, high = this.trail.clientHeight;
    if (!wide || !this.steps.length) return;
    const step = wide < 420 ? PHONE_STEP : STEP, most = Math.max(2, Math.floor((wide - 2 * EDGE) / step)), shown = this.steps.slice(-most), keep = new Set(shown.map((s) => s.key));
    const active = this.trail.contains(document.activeElement);
    for (const [key, n] of this.nodes) if (!keep.has(key)) { n.remove(); this.nodes.delete(key); }
    const first = !this.nodes.size;
    this.spots = shown.map((s, i) => {
      const known = this.nodes.get(s.key), looks = `${s.step.sort}|${s.now}`, n = known ?? make('button', 'node'), at = this.steps.length - shown.length + i;
      if (!known) {
        // Counted once, so that a node does not hop when an older one drops off.
        count.set(n, (this.nodes.size ? this.height : at) + 1);
        this.height = count.get(n);
        n.addEventListener('click', () => this.jump(s.key));
        for (const type of ['pointerenter', 'focus']) n.addEventListener(type, () => { this.over = s.key; this.caption(); });
        for (const type of ['pointerleave', 'blur']) n.addEventListener(type, () => { this.over = null; this.caption(); });
        this.nodes.set(s.key, n);
        n.style.left = `${wide - EDGE - NODE + (first ? 0 : step)}px`;
      }
      if (n.looks !== looks) { n.replaceChildren(medal(s.step.sort, s.now)); n.classList.toggle('now', s.now); n.looks = looks; }
      const [title, words] = describe(s.step);
      n.setAttribute('aria-label', `${s.now ? 'Now: ' : ''}${title}${words ? `: ${words}` : ''}`);
      const x = EDGE + (most - shown.length + i) * ((wide - 2 * EDGE - NODE) / Math.max(1, most - 1)), y = Math.round((high - NODE) / 2 + (WAVE[count.get(n) % WAVE.length] * (high - NODE)) / 32);
      n.style.top = `${y}px`;
      if (first) n.style.left = `${x}px`; else requestAnimationFrame(() => { n.style.left = `${x}px`; });
      return { x: x + NODE / 2, y: y + NODE / 2, mused: s.step.mused !== undefined, now: s.now };
    });
    // In order for the keyboard, too.
    shown.forEach((s, i) => { const n = this.nodes.get(s.key); if (this.trail.children[i + 1] !== n) this.trail.insertBefore(n, this.trail.children[i + 1] ?? null); });
    if (active && !this.trail.contains(document.activeElement)) this.nodes.get(shown.at(-1).key).focus({ preventScroll: true });
    this.path.width = Math.ceil(wide / U);
    this.path.height = high / U;
    this.draw();
    this.caption();
  }

  caption() {
    const s = this.steps.find((x) => x.key === this.over) ?? this.steps.at(-1);
    if (!s) return;
    const [title, words] = describe(s.step);
    put(this.title, `${s !== this.steps.at(-1) ? 'Earlier' : s.now && (s.step.running || !s.step.at) ? 'Now' : 'Latest'}: ${title}`);
    put(this.words, words);
    this.box.style.setProperty('--ring', (RINGS[s.step.sort] ?? RAMP.metal)[4]);
  }

  // Dots from node to node, a violet bead where a private thought came first, and sparks running up to the present.
  draw() {
    const g = this.path.getContext('2d'), t = performance.now() / 1000, { spots } = this;
    g.clearRect(0, 0, this.path.width, this.path.height);
    const dot = (x, y, size, colour) => {
      const a = Math.round(x / U - size / 2), b = Math.round(y / U - size / 2);
      g.fillStyle = INK; g.fillRect(a - 1, b - 1, size + 2, size + 2);
      g.fillStyle = colour; g.fillRect(a, b, size, size);
    };
    const line = [];
    spots.forEach((p, i) => {
      const from = spots[i - 1] ?? { x: -10, y: p.y };
      for (let k = 0; k < 6; k++) line.push([from.x + ((p.x - from.x) * k) / 6, from.y + ((p.y - from.y) * k) / 6]);
    });
    for (const [x, y] of line) dot(x, y, 1, RAMP.plastic[3]);
    spots.forEach((p, i) => { if (i && p.mused) dot((spots[i - 1].x + p.x) / 2, (spots[i - 1].y + p.y) / 2, 3, RAMP.violet[3]); });
    if (!this.live || calm.matches) return;
    for (const lead of [0, 0.5]) {
      const at = Math.floor(((t * 0.35 + lead) % 1) * line.length);
      for (let k = 0; k < 4; k++) if (line[at - k]) dot(...line[at - k], k ? 1 : 2, RAMP.gold[4 - k]);
    }
    const last = spots.at(-1), pulse = 11 + (Math.floor(t * 3) % 3);
    g.fillStyle = RAMP.gold[pulse === 13 ? 0 : 1];
    for (let a = 0; a < 40; a++) g.fillRect(Math.round(last.x / U + Math.cos((a / 20) * Math.PI) * pulse - 0.5), Math.round(last.y / U + Math.sin((a / 20) * Math.PI) * pulse - 0.5), 1, 1);
  }
}
