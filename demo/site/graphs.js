// The Computers window: how busy they are and were, and what runs on them (control.js). Asked for only while it is open.
import { ControlView } from './control.js';
import { make, put } from './dom.js';
import { LINES, RAMP } from './palette.js';

const RANGES = [[900, '15 min'], [3600, '1 hour'], [21600, '6 hours'], [86400, '24 hours']];
// In the order of the figures that the server sends. The last two have a size too.
const FIGURES = [['CPU'], ['GPU'], ['Memory', 'ram'], ['GPU memory', 'vram']];
const POLL_MS = 5000, LEFT = 46, RIGHT = 12, TOP = 10, BOTTOM = 26;
const box = globalThis.document?.getElementById('graphs');
let seconds = 3600, data = null, hover = null, asked = 0, timer = 0, body, trouble, computers, lines, tip, spoken, plots, control, past;

const colour = (i) => LINES[i] ?? RAMP.plastic[3];
const percent = (v) => (v === null ? '?' : `${Math.round(v)}%`);
const gb = (bytes) => { const v = bytes / 2 ** 30; return v.toFixed(v < 10 ? 1 : 0); };
export const size = (c, i, v) => { const total = c.totals[FIGURES[i][1]]; return total && v !== null ? `${gb((total * v) / 100)} of ${gb(total)} GB` : ''; };
const clock = (at) => new Date(at * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

/** A bare time would make days of silence look like hours. */
export function since(at, now) {
  const then = new Date(at * 1000);
  return then.toDateString() === new Date(now * 1000).toDateString() ? clock(at) : `${then.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}, ${clock(at)}`;
}

/** The stretches of one line. A stretch of time without a reading ends it, so nobody is shown a guess. */
export function stretches(points, i, every) {
  const out = [];
  let last = null;
  for (const p of points) {
    if (p[i + 1] === null) { last = null; continue; }
    // The shortest ones hold a single reading, and that can fall just past the edge.
    if (last === null || p[0] - last > Math.max(every * 1.5, 12)) out.push([]);
    out.at(-1).push([p[0], p[i + 1]]);
    last = p[0];
  }
  return out;
}

export function nearest(points, at, every) {
  let best = null;
  for (const p of points) if (!best || Math.abs(p[0] - at) < Math.abs(best[0] - at)) best = p;
  return best && Math.abs(best[0] - at) <= Math.max(every, 6) ? best : null;
}

function draw(node, tag, attributes, text) {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
  if (text) e.textContent = text;
  node.push(e);
}

function drawPlot({ svg }, i) {
  const wide = svg.clientWidth - LEFT - RIGHT, high = svg.clientHeight - TOP - BOTTOM, from = data.at - data.seconds, out = [];
  const x = (at) => LEFT + (Math.max(0, at - from) / data.seconds) * wide, y = (v) => TOP + (1 - v / 100) * high;
  for (const v of [0, 50, 100]) {
    draw(out, 'line', { x1: LEFT, x2: LEFT + wide, y1: y(v), y2: y(v), class: v ? 'rule' : 'foot' });
    draw(out, 'text', { x: LEFT - 8, y: y(v) + 5, 'text-anchor': 'end' }, `${v}%`);
  }
  for (const [part, anchor] of [[0, 'start'], [0.5, 'middle'], [1, 'end']]) draw(out, 'text', { x: LEFT + part * wide, y: TOP + high + 20, 'text-anchor': anchor }, part === 1 ? 'Now' : clock(from + part * data.seconds));
  if (hover) draw(out, 'line', { x1: LEFT + hover.part * wide, x2: LEFT + hover.part * wide, y1: TOP, y2: TOP + high, class: 'cross' });
  const dots = [];
  data.computers.forEach((c, n) => {
    for (const run of stretches(c.points, i, data.every)) {
      const path = run.map(([at, v]) => `${x(at).toFixed(1)},${y(v).toFixed(1)}`).join('L');
      draw(out, 'path', { d: `M${path}${run.length === 1 ? 'h2' : ''}`, stroke: colour(n) });
    }
    const p = hover ? nearest(c.points, from + hover.part * data.seconds, data.every) : c.now && [data.at, ...c.now];
    if (p && p[i + 1] !== null) draw(dots, 'rect', { x: x(p[0]) - 5, y: y(p[i + 1]) - 5, width: 10, height: 10, fill: colour(n) });
  });
  svg.replaceChildren(...out, ...dots);
}

const stroke = (n) => { const s = make('i', 'stroke'); s.style.setProperty('--line', colour(n)); return s; };

function drawTip() {
  tip.hidden = !hover;
  if (!hover) return;
  const at = data.at - data.seconds * (1 - hover.part);
  tip.replaceChildren(make('div', '', clock(at)), ...data.computers.map((c, n) => {
    const p = nearest(c.points, at, data.every), v = p ? p[hover.i + 1] : null;
    return make('div', '', stroke(n), make('b', '', v === null ? 'No reading' : percent(v)), make('small', '', [c.name, size(c, hover.i, v)].filter(Boolean).join(', ')));
  }));
  tip.style.left = `${Math.max(6, hover.x + 16 + tip.offsetWidth > innerWidth ? hover.x - tip.offsetWidth - 16 : hover.x + 16)}px`;
  tip.style.top = `${Math.max(6, Math.min(innerHeight - tip.offsetHeight - 6, hover.y + 14))}px`;
}

function redraw() {
  if (!data || !box.open || past.hidden) return;
  plots.forEach(drawPlot);
  drawTip();
}

function computer(c, n) {
  const off = c.last ? `No reading since ${since(c.last, data.at)}` : 'No reading yet';
  const card = make('section', 'computer', make('h3', '', c.name), make('small', c.now ? '' : 'off', c.now ? 'Now' : off), make('div', 'figures', ...FIGURES.map(([name], i) => {
    const v = c.now ? c.now[i] : null, bar = make('div', 'bar', make('i'));
    bar.firstChild.style.width = `${v ?? 0}%`;
    const past = c.average[i] === null ? '' : `Average ${percent(c.average[i])}, peak ${percent(c.peak[i])}`;
    return make('div', '', make('small', '', name), make('b', '', percent(v)), bar, make('small', '', size(c, i, v)), make('small', '', past));
  })));
  card.style.setProperty('--line', colour(n));
  return card;
}

function show() {
  computers.replaceChildren(...data.computers.map(computer));
  lines.replaceChildren(...data.computers.map((c, n) => make('span', '', stroke(n), c.name)), ...(data.every < 60 ? [] : [make('small', '', `Each point on a line is the average of ${data.every === 60 ? 'a minute' : `${data.every / 60} minutes`}.`)]));
  redraw();
}

async function ask() {
  clearTimeout(timer);
  const mine = ++asked;
  try {
    const r = await fetch(`api/load?seconds=${seconds}`, { signal: AbortSignal.timeout(20e3) });
    if (!r.ok) throw new Error(`The server answered ${r.status}.`);
    const found = await r.json();
    if (mine !== asked) return;
    data = found;
    put(trouble, '');
    for (const part of [body, past]) part.classList.remove('stale');
    show();
  } catch (error) {
    if (mine !== asked) return;
    put(trouble, error instanceof TypeError || error.name === 'TimeoutError' ? 'The bullpen server does not answer.' : error.message);
    for (const part of [body, past]) part.classList.add('stale');
  }
  if (box.open) timer = setTimeout(ask, POLL_MS);
}

const leave = () => { hover = null; redraw(); };

function plot([name], i) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [k, v] of Object.entries({ role: 'img', tabindex: 0, 'aria-label': `${name} over time. The averages and peaks are above.` })) svg.setAttribute(k, v);
  const point = (e) => {
    const at = svg.getBoundingClientRect(), part = (e.clientX - at.left - LEFT) / (at.width - LEFT - RIGHT);
    hover = { i, part: Math.max(0, Math.min(1, part)), x: e.clientX, y: e.clientY };
    redraw();
  };
  svg.addEventListener('pointerdown', point);
  svg.addEventListener('pointermove', point);
  // A finger that lifts leaves too, and what it pointed at is to be read then.
  svg.addEventListener('pointerleave', (e) => { if (e.pointerType !== 'touch') leave(); });
  svg.addEventListener('blur', leave);
  svg.addEventListener('keydown', (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step || !data) return;
    e.preventDefault();
    const at = svg.getBoundingClientRect(), part = Math.max(0, Math.min(1, (hover?.part ?? 1) + (step * data.every) / data.seconds));
    hover = { i, part, x: at.left + LEFT + part * (at.width - LEFT - RIGHT), y: at.top + 30 };
    redraw();
    put(spoken, [...tip.children].map((row) => [...row.children].map((x) => x.textContent).filter(Boolean).join(' ') || row.textContent).join('. '));
  });
  const note = name === 'GPU memory' ? make('small', '', ' A chip without memory of its own uses the main memory') : '';
  return { svg, card: make('section', 'plot', make('h4', '', name, note), svg) };
}

function build() {
  if (plots) return;
  const title = make('h2', '', 'Computers');
  title.id = 'graphs-title';
  const ranges = RANGES.map(([value, words]) => {
    const b = make('button', 'key', words);
    b.type = 'button';
    b.setAttribute('aria-pressed', String(value === seconds));
    b.addEventListener('click', () => {
      seconds = value;
      hover = null;
      for (const other of ranges) other.setAttribute('aria-pressed', String(other === b));
      for (const part of [body, past]) part.classList.add('stale');
      ask();
    });
    return b;
  });
  const shut = make('button', 'key', 'Close');
  shut.type = 'button';
  shut.addEventListener('click', () => box.close());
  [trouble, computers, lines, tip, spoken] = [make('p', 'trouble'), make('div', 'computers'), make('div', 'lines'), make('div', 'tip'), make('div', 'unseen')];
  spoken.setAttribute('role', 'status');
  trouble.setAttribute('role', 'status');
  tip.hidden = true;
  plots = FIGURES.map(plot);
  control = new ControlView();
  past = make('div', 'graphs-past', make('div', 'ranges', ...ranges), lines, make('div', 'plots', ...plots.map((p) => p.card)));
  past.hidden = true;
  box.classList.add('runs-shown');
  const parts = [['What runs', control.node], ['Graphs', past]].map(([words, node]) => {
    const b = make('button', 'key', words);
    b.type = 'button';
    b.setAttribute('aria-pressed', String(!node.hidden));
    b.addEventListener('click', () => {
      hover = null;
      box.classList.toggle('runs-shown', node !== past);
      for (const [other, its] of parts) { its.hidden = its !== node; other.setAttribute('aria-pressed', String(its === node)); }
      if (node === past) control.stop(); else control.start();
      redraw();
    });
    return [b, node];
  });
  body = make('div', '', computers);
  box.append(make('header', '', title, ...parts.map(([b]) => b), shut), trouble, body, control.node, past, tip, spoken);
  box.addEventListener('click', (e) => { if (e.target === box) box.close(); });
  box.addEventListener('close', () => { clearTimeout(timer); asked += 1; hover = null; control.stop(); });
  box.addEventListener('scroll', () => { if (hover) leave(); });
  box.addEventListener('pointerdown', (e) => { if (hover && !e.target.closest('.plot svg')) leave(); });
  addEventListener('resize', redraw);
}

export function openGraphs() {
  build();
  if (data) for (const part of [body, past]) part.classList.add('stale');
  if (!box.open) box.showModal();
  if (past.hidden) control.start();
  ask();
}
