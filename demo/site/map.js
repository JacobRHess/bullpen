// The family map: one agent, everybody under it and what goes on between them, or the whole office at once.
import { INK, RAMP, STATUS } from './palette.js';
import { CHAR_FOOT, drawCharacter } from './characters.js';
import { CHUDLING, chudlingPicture } from './chudlings.js';
import { drawBubble } from './effects.js';
import { dressed } from './teams.js';
import { isStale, lookOf } from './status.js';
import { make, put } from './dom.js';
import { cutTo, makeLens } from './lens.js';
import { Chart, edges } from './map-layout.js';
import { ropePaths } from './map-ropes.js';
import { Kin, plateWords } from './map-kin.js';
import { ISLES, TILE, drawDots, drawIsle, drawRope, drawSea, drawStump } from './map-art.js';

// Art pixels. `foot` is where someone stands and `plate` where the name plate begins, both from the middle of the box.
const LEAD = { w: 142, h: 102, foot: -5, plate: 17 }, KID = { w: 114, h: 72, foot: -10, plate: 5 };
const TOP_BAR = 60, LOW_BAR = 62, EDGE = 10, GROUND_EDGE = 30;
const RUN = 190, SHORTEST_RUN_S = 0.6, IN_TURN_S = 0.14, ALL_OUT_S = 2, LATE_MS = 6000;
const EASE = 7, ZOOM_STEP = 1.25, DRAG_PX = 6, PAN = 60;
const FPS = { moving: 40, live: 10, still: 1 };
const MIN_TEXT = 12, MAX_TEXT = 20, LINE = 0.9;
const POSES = { working: 'walk', waiting: 'raise' };

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const ratio = () => window.devicePixelRatio || 1;
const calm = matchMedia('(prefers-reduced-motion: reduce)');

export class FamilyMap {
  /** `onPick(id)` is a click on somebody, `live()` gives {now, offline}, `report(where, error)` tells of a fault. */
  constructor(host, { onPick, onToggle, live, report }) {
    Object.assign(this, { host, onPick, onToggle, live, report });
    this.kin = new Kin();
    this.chart = new Chart();
    this.pulses = [];
    this.top = this.focus = this.picked = this.hovered = null;
    this.isOpen = false;
    this.camera = { x: 0, y: 0, scale: 1 };
    this.goal = { x: 0, y: 0, scale: 1 };
    this.fit = true;
    this.lens = makeLens();
    this.low = document.createElement('canvas');
    this.g = this.low.getContext('2d');
    this.ground = document.createElement('canvas');
    this.words = new Map();
    this.build();
    this.listen();
  }

  build() {
    const sign = (id) => document.querySelector(`#${id} svg`).cloneNode(true);
    const button = (label, title, act) => { const b = make('button', 'key', label); b.title = title; b.addEventListener('click', act); return b; };
    this.canvas = make('canvas');
    this.canvas.tabIndex = 0;
    this.canvas.setAttribute('role', 'application');
    this.canvas.setAttribute('aria-label', 'Family map. The arrow keys go from one agent to the next, Enter opens its brain, Escape goes back to the office.');
    this.out = this.canvas.getContext('2d');
    this.back = button('Back to the office', 'Close the map', () => this.close());
    this.scope = button('Whole office', '', () => this.show(this.top === null ? this.kin.top(this.family) : null));
    this.caption = make('p', 'caption');
    this.said = make('p', 'unseen');
    this.said.setAttribute('aria-live', 'polite');
    const zoom = make('div', 'steps', button(sign('zoom-out'), 'Zoom out', () => this.zoom(1 / ZOOM_STEP)), button(sign('zoom-in'), 'Zoom in', () => this.zoom(ZOOM_STEP)), button('Fit', 'Show everybody and tidy the map up', () => this.tidy()));
    zoom.setAttribute('role', 'group');
    zoom.setAttribute('aria-label', 'Zoom the map');
    zoom.children[0].setAttribute('aria-label', 'Zoom out');
    zoom.children[1].setAttribute('aria-label', 'Zoom in');
    this.box = make('section', '', this.canvas, make('div', 'ribbon', this.back, this.scope, this.caption), zoom, this.said);
    this.box.id = 'map';
    this.box.hidden = true;
    this.box.setAttribute('aria-label', 'Family map');
    this.host.append(this.box);
    new ResizeObserver(() => { this.dirty = true; }).observe(this.box);
  }

  // Opening and closing ------------------------------------------------------

  /** Shows the family of `id`, or the whole office without one. */
  open(id = null) {
    // Somebody who is gone has no family to show, which is not the same as asking for everybody.
    const top = id && (this.kin.top(id) ?? id);
    if (this.isOpen) { this.show(top, id); return; }
    this.opener = document.activeElement;
    this.isOpen = true;
    this.box.hidden = false;
    document.body.classList.add('mapping');
    this.pulses = [];
    this.show(top, id);
    this.canvas.focus({ preventScroll: true });
    this.onToggle(true);
    this.last = performance.now();
    requestAnimationFrame((ms) => this.frame(ms));
  }

  show(top, focus = top) {
    this.top = top;
    if (top) this.family = top;
    this.focus = focus;
    this.scope.hidden = top === null && !this.kin.nodes.has(this.family);
    put(this.scope, top === null ? 'One family' : 'Whole office');
    this.tidy();
    Object.assign(this.camera, this.goal);
  }

  close() {
    if (!this.isOpen) return;
    this.isOpen = false;
    this.box.hidden = true;
    document.body.classList.remove('mapping');
    this.onToggle(false);
    const back = this.opener?.getClientRects().length ? this.opener : document.getElementById('office');
    back.focus({ preventScroll: true });
  }

  // Lays everybody out afresh. While it is open, new ones are only ever added.
  tidy() {
    this.chart = new Chart();
    this.fit = true;
    this.settle();
  }

  /** What a click on somebody in the office does: whom to read from now on, and whether their family has a map to show. */
  clicked(id, reading) {
    const team = this.kin.nodes.has(id) && this.kin.family(this.kin.top(id)).length > 1;
    // A second click closes the brain, but after the way back from the map it leads to the map again.
    return { read: id === reading && !team ? null : id, team };
  }

  // What the office reports --------------------------------------------------

  observe(workers, reports) {
    const now = performance.now(), news = this.kin.observe(workers, reports, Date.now());
    if (!this.isOpen) return;
    if (!calm.matches) {
      const gap = Math.min(IN_TURN_S, ALL_OUT_S / news.length) * 1000;
      news.forEach((n, i) => this.pulses.push({ ...n, at: now + i * gap }));
      // One that was started by a newcomer waits until that one is there.
      for (const p of this.pulses) p.after ??= p.kind === 'start' ? this.pulses.find((q) => q.kind === 'start' && q.to === p.from && q !== p) ?? null : null;
    }
    this.settle();
  }

  // Someone whose own map this is may join a lead. The map goes on with that lead's family and slides over from here.
  joinLead() {
    const id = this.top, top = id && this.kin.top(id);
    if (!top || top === id) return;
    const before = this.chart.at.get(id);
    this.top = this.family = top;
    this.chart = new Chart();
    this.fit = true;
    this.place();
    const after = this.chart.at.get(id);
    this.camera.x += after.x - before.x;
    this.camera.y += after.y - before.y;
  }

  place() {
    this.members = this.kin.family(this.top).map((n) => {
      const depth = this.kin.depth(n.id), kind = depth ? KID : LEAD, team = this.teamOf(n);
      return Object.assign(n, { depth, kind, team, isle: !depth ? ISLES.lead : depth === 1 ? ISLES.kid : ISLES.tiny });
    });
    const { w, h } = this.space();
    this.chart.arrange(this.members.map((n) => ({ id: n.id, boss: n.boss, w: n.kind.w, h: n.kind.h })), w / h);
  }

  tie() {
    const ties = this.members.filter((n) => n.boss !== null).map((n) => ({ id: n.id, boss: n.boss, from: this.stand(this.kin.nodes.get(n.boss)), to: this.stand(n) }));
    const key = JSON.stringify([[...this.chart.at], ties]);
    if (key === this.tied) return;
    this.paths = ropePaths(this.chart.at, ties);
    this.tied = key;
  }

  settle() {
    this.joinLead();
    this.pulses = this.pulses.filter((p) => this.kin.nodes.has(p.from) && this.kin.nodes.has(p.to));
    if (this.top !== null && !this.kin.nodes.has(this.top)) { this.members = []; this.chart = new Chart(); } else this.place();
    if (!this.chart.at.has(this.focus)) this.focus = this.members[0]?.id ?? null;
    if (!this.chart.at.has(this.hovered)) this.hovered = null;
    this.tie();
    this.marks = '';
    this.describe();
    this.dirty = true;
  }

  // A stump keeps the colour it had while its lead was at work.
  teamOf(n) {
    if (n.ended && n.team) return n.team;
    const top = this.kin.nodes.get(this.kin.top(n.id));
    return top.ended && top.team ? top.team : dressed(top.id).accent;
  }

  describe() {
    const here = this.members.filter((n) => !n.ended), busy = here.filter((n) => n.w.state === 'working' && !isStale(n.w)).length;
    const lead = this.kin.nodes.get(this.top), team = here.filter((n) => n.id !== this.top).length;
    let words = `The whole office, ${here.length} here`;
    if (this.top !== null) words = !lead ? 'This family has left the office' : lead.ended ? `${lead.w.name} has left the office` : `${lead.w.name}, ${team ? `${team} chudling${team === 1 ? '' : 's'}` : 'no chudlings right now'}`;
    put(this.caption, `${words}${busy ? `, ${busy} working` : ''}${this.live().offline ? '. Office closed' : ''}${this.fault ? `. The map failed to draw: ${this.fault}` : ''}`);
    this.caption.title = this.caption.textContent;
  }

  /** Someone was picked anywhere on the page. */
  follow(id) {
    this.picked = id;
    this.dirty = true;
    if (!this.isOpen || !id) return;
    if (!this.chart.at.has(id)) { if (this.kin.nodes.has(id)) this.show(this.kin.top(id), id); return; }
    this.focus = id;
    this.bring(id);
  }

  // Camera -------------------------------------------------------------------

  space() {
    const w = this.box.clientWidth || 800, h = this.box.clientHeight || 600;
    return { w: Math.max(80, w - EDGE * 2), h: Math.max(60, h - this.topBar() - LOW_BAR) };
  }

  topBar() { return Math.max(TOP_BAR, this.back.parentElement.offsetHeight + 12); }

  // The point of the map in the middle of the window, for a point that should be in the middle of the free space.
  shift(scale) { return ((LOW_BAR - this.topBar()) / 2 / scale) * ratio(); }

  aim() {
    if (this.fit) {
      const all = edges(this.chart.at.values()), { w, h } = this.space(), k = ratio();
      let scale = Math.min((w * k) / Math.max(1, all.w), (h * k) / Math.max(1, all.h), 3 * k);
      const least = 0.6 * k;
      if (scale > 1) scale = Math.floor(scale * 4) / 4;
      // Too many for this window: rather some of them readable, with the lead in the middle.
      const lead = scale < least && this.top !== null && this.chart.at.get(this.top);
      scale = Math.max(scale, least);
      Object.assign(this.goal, { scale, x: lead ? lead.x : all.x, y: (lead ? lead.y : all.y) + this.shift(scale) });
    }
    const all = edges(this.chart.at.values());
    this.goal.x = clamp(this.goal.x, all.x - all.w / 2, all.x + all.w / 2);
    this.goal.y = clamp(this.goal.y, all.y - all.h / 2 - 60, all.y + all.h / 2 + 60);
  }

  /** `at` is the place on the screen that stays where it is, else the middle. */
  zoom(by, at) {
    this.aim();
    const { goal } = this, scale = clamp(goal.scale * by, 0.3 * ratio(), 6 * ratio()), next = scale > 1 ? Math.round(scale * 4) / 4 : scale, k = goal.scale / next;
    // Where the map is heading, not where it is: a quick wheel turns again while it still moves.
    const p = at ? this.toMap(at, goal) : { x: goal.x, y: goal.y - this.shift(goal.scale) };
    this.fit = false;
    Object.assign(goal, at ? { scale: next, x: p.x + (goal.x - p.x) * k, y: p.y + (goal.y - p.y) * k } : { scale: next, x: p.x, y: p.y + this.shift(next) });
    this.dirty = true;
  }

  pan(dx, dy) {
    this.fit = false;
    this.goal.x += dx;
    this.goal.y += dy;
    this.dirty = true;
  }

  // Moves only if they are out of sight, and only as far as needed.
  bring(id) {
    this.resize();
    this.aim();
    const b = this.chart.at.get(id), { goal } = this, { w, h } = this.space(), k = ratio() / goal.scale, y = goal.y - this.shift(goal.scale);
    const reach = (at, size, mid, space) => clamp(mid, at + size / 2 - space / 2, Math.max(at + size / 2 - space / 2, at - size / 2 + space / 2));
    const to = { x: reach(b.x, b.w, goal.x, w * k), y: reach(b.y, b.h, y, h * k) };
    if (Math.abs(to.x - goal.x) > 0.5 || Math.abs(to.y - y) > 0.5) this.pan(to.x - goal.x, to.y - y);
  }

  corner(c = this.camera) { return { x: Math.round(c.x - this.canvas.width / c.scale / 2), y: Math.round(c.y - this.canvas.height / c.scale / 2) }; }

  toMap(e, c = this.camera) {
    const box = this.canvas.getBoundingClientRect(), from = this.corner(c), k = ratio() / c.scale;
    return { x: from.x + (e.clientX - box.left) * k, y: from.y + (e.clientY - box.top) * k };
  }

  resize() {
    const w = Math.round(this.box.clientWidth * ratio()), h = Math.round(this.box.clientHeight * ratio());
    if (!w || !h || (this.canvas.width === w && this.canvas.height === h)) return;
    this.canvas.width = w;
    this.canvas.height = h;
    this.dirty = true;
    if (this.sized && this.picked && this.chart.at.has(this.picked) && !this.fit) this.bring(this.picked);
    this.sized = true;
  }

  // Drawing ------------------------------------------------------------------

  stand(n) { const b = this.chart.at.get(n.id); return { x: b.x, y: b.y + n.kind.foot }; }

  // How far each messenger is, from 0 to 1. Below 0 it has not set off.
  run(now) {
    for (const p of this.pulses) {
      const path = this.paths.get(p.kind === 'start' ? p.to : p.from), long = path ? Math.max(SHORTEST_RUN_S, path.length / RUN) * 1000 : 1;
      const from = Math.max(p.at, p.after?.ends ?? 0);
      p.ends = from + long;
      p.far = (now - from) / long;
    }
    this.pulses = this.pulses.filter((p) => p.far < 1 && now - p.at < LATE_MS);
    return new Map(this.pulses.filter((p) => p.kind === 'start').map((p) => [p.to, Math.max(0, p.far)]));
  }

  moving() {
    const { camera: c, goal: o } = this;
    return this.pulses.length > 0 || Math.abs(c.scale - o.scale) > 0.001 || Math.abs(c.x - o.x) > 0.2 || Math.abs(c.y - o.y) > 0.2;
  }

  frame(ms) {
    if (!this.isOpen) return;
    requestAnimationFrame((next) => this.frame(next));
    const still = calm.matches || this.live().offline, since = ms - this.last;
    const fps = this.dirty || (this.moving() && !still) ? FPS.moving : still ? FPS.still : FPS.live;
    if (since < 1000 / fps - 4) return;
    this.last = ms;
    this.dirty = false;
    if (this.closed !== this.live().offline) { this.closed = this.live().offline; this.describe(); }
    try {
      this.resize();
      this.aim();
      const { camera: c, goal: o } = this, f = still || !this.moving() ? 1 : 1 - Math.exp((-EASE * Math.min(100, since)) / 1000);
      for (const key of ['x', 'y', 'scale']) c[key] += (o[key] - c[key]) * f;
      if (!this.moving()) Object.assign(c, o);
      this.draw(ms, still ? 0 : ms / 1000);
      if (this.fault) { this.fault = ''; this.describe(); }
    } catch (error) {
      this.fault = error.message;
      this.report('Drawing the family map', error);
      this.describe();
    }
  }

  // Ropes and islands stay as they are until somebody comes, goes or changes, so they are drawn once.
  drawGround(coming) {
    const key = this.members.map((n) => { const b = this.chart.at.get(n.id); return `${n.id}|${b.x}|${b.y}|${Boolean(n.ended)}|${n.boss}|${n.team[2]}|${coming.has(n.id)}`; }).join();
    if (key === this.marks) return;
    this.marks = key;
    const all = edges(this.chart.at.values()), x = Math.floor(all.x - all.w / 2) - GROUND_EDGE, y = Math.floor(all.y - all.h / 2) - GROUND_EDGE;
    Object.assign(this.ground, { width: Math.ceil(all.w) + GROUND_EDGE * 2, height: Math.ceil(all.h) + GROUND_EDGE * 2 });
    this.origin = { x, y };
    const g = this.ground.getContext('2d'), there = this.members.filter((n) => !coming.has(n.id));
    g.translate(-x, -y);
    for (const n of [...there].sort((a, b) => Boolean(b.ended) - Boolean(a.ended))) if (this.paths.has(n.id)) drawRope(g, this.paths.get(n.id), n.team, { ended: Boolean(n.ended) });
    for (const n of there) { const at = this.stand(n); drawIsle(g, at.x, at.y - 2, n.isle, Boolean(n.ended)); }
  }

  draw(ms, t) {
    const { g, low, out, canvas, camera } = this, s = camera.scale, w = Math.ceil(canvas.width / s) + 1, h = Math.ceil(canvas.height / s) + 1;
    if (low.width !== w || low.height !== h) { low.width = w; low.height = h; }
    const from = this.corner(), coming = this.run(ms), now = this.live().now;
    this.drawGround(coming);
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalAlpha = 1;
    g.imageSmoothingEnabled = false;
    this.sea ??= drawSea();
    const tile = this.sea[Math.floor(t / 1.4) % 2], start = (v) => -(((v % TILE) + TILE) % TILE);
    for (let y = start(from.y); y < h; y += TILE) for (let x = start(from.x); x < w; x += TILE) g.drawImage(tile, x, y);
    g.translate(-from.x, -from.y);
    if (this.members.length) g.drawImage(this.ground, this.origin.x, this.origin.y);
    for (const p of this.pulses) {
      const path = this.paths.get(p.kind === 'start' ? p.to : p.from), n = this.kin.nodes.get(p.kind === 'start' ? p.to : p.from);
      if (!path || p.far < 0) continue;
      if (p.kind === 'start') drawRope(g, path, n.team, { upTo: p.far });
      drawDots(g, path, p.kind === 'start' ? p.far : 1 - p.far, n.team, p.kind === 'report');
    }
    const seen = this.members.filter((n) => { const b = this.chart.at.get(n.id); return !coming.has(n.id) && b.x + b.w > from.x && b.x - b.w < from.x + w && b.y + b.h > from.y && b.y - b.h < from.y + h; });
    // The islands near a growing rope belong on top of it.
    if (coming.size) for (const n of seen) { const at = this.stand(n); drawIsle(g, at.x, at.y - 2, n.isle, Boolean(n.ended)); }
    for (const n of [...seen].sort((a, b) => this.stand(a).y - this.stand(b).y)) this.drawSomeone(n, t, now);

    out.setTransform(1, 0, 0, 1, 0, 0);
    out.globalAlpha = 1;
    this.lens(out, low, w, h, s);
    out.textBaseline = 'middle';
    out.textAlign = 'left';
    const marked = (n) => n.id === this.picked || n.id === this.hovered || (n.id === this.focus && this.canvas.matches(':focus-visible'));
    for (const n of seen.filter((x) => !marked(x))) this.drawPlate(n, from, now, false);
    for (const n of seen.filter(marked)) this.drawPlate(n, from, now, true);
    if (this.live().offline) { out.fillStyle = 'rgba(11, 8, 16, 0.55)'; out.fillRect(0, 0, canvas.width, canvas.height); }
  }

  drawSomeone(n, t, now) {
    const { g } = this, { x, y } = this.stand(n), { w } = n, look = lookOf(w, now), phase = (x * 7 + y * 3) % 10, stale = isStale(w), beat = stale ? 0 : t;
    if (n.ended) { drawStump(g, x, y, !n.depth, n.team); return; }
    g.globalAlpha = stale ? 0.5 : 1;
    let top;
    if (n.depth) {
      const busy = look === 'working' && !stale, step = busy ? Math.floor(beat * 5 + phase) % 2 : 0, shut = ['idle', 'asleep'].includes(look) || stale || (busy && Math.floor(beat * 2 + phase) % 13 === 0);
      g.drawImage(chudlingPicture(n.id, n.team, n.depth > 1, { step, eyes: shut ? 'shut' : 'open', hat: w.doing }), x - CHUDLING / 2, y - CHUDLING + 2 - step);
      top = y - (n.depth > 1 ? 15 : 21);
    } else {
      drawCharacter(g, { kind: w.kind, look: dressed(w.id), dir: 's', pose: POSES[look] ?? 'stand', frame: Math.floor(beat * (look === 'waiting' ? 3 : 4) + phase) }, x, y);
      top = y - CHAR_FOOT + 8;
    }
    g.globalAlpha = 1;
    if (!stale && ['waiting', 'done', 'asleep'].includes(look)) drawBubble(g, look, x + (n.depth ? 15 : 25), top + 8, t);
  }

  drawPlate(n, from, now, marked) {
    const { out } = this, s = this.camera.scale, k = ratio(), b = this.chart.at.get(n.id), color = n.ended ? '#b9a79d' : STATUS[n.w.state];
    const size = Math.round(clamp(8 * s, MIN_TEXT * k, MAX_TEXT * k)), edge = Math.max(1, Math.round(s)), pad = edge * 3, all = plateWords(n, now).filter(Boolean);
    const room = (b.h / 2 - n.kind.plate) * s - edge * 4, count = marked ? all.length : Math.min(all.length, Math.max(1, Math.floor(room / (size * LINE))));
    const lines = all.slice(0, count), font = `${size}px VT323, monospace`;
    if (out.font !== font) out.font = font;
    const wide = Math.round(b.w * s), measure = (text) => out.measureText(text).width;
    let shown, width;
    if (marked) {
      width = clamp(Math.ceil(Math.max(...lines.map(measure))) + pad * 2 + edge, 0, Math.min(this.canvas.width - 8, Math.max(wide * 1.6, 300 * k)));
      shown = lines.map((text) => cutTo(text, width - pad * 2 - edge, measure));
    } else {
      shown = lines.map((text) => this.cut(text, size, wide - pad * 2 - edge, measure));
      width = Math.min(wide, Math.ceil(Math.max(size * 3, ...shown.map(measure))) + pad * 2 + edge);
    }
    const height = Math.round(lines.length * size * LINE + edge * 4);
    const left = Math.round((b.x - from.x) * s - width / 2), top = Math.round((b.y + n.kind.plate - from.y) * s);
    const x = marked ? clamp(left, 4, Math.max(4, this.canvas.width - width - 4)) : left;
    out.globalAlpha = n.ended && !marked ? 0.85 : isStale(n.w) ? 0.6 : 1;
    out.fillStyle = marked ? RAMP.paper[4] : n.w.state === 'waiting' && !n.ended ? color : n.team[n.ended ? 0 : 1];
    out.fillRect(x, top, width, height);
    out.fillStyle = n.id === this.picked ? '#3a2d42' : INK;
    out.fillRect(x + edge, top + edge, width - edge * 2, height - edge * 2);
    out.fillStyle = color;
    out.fillRect(x + edge, top + edge, edge, height - edge * 2);
    shown.forEach((text, i) => {
      out.fillStyle = i === 0 ? RAMP.paper[n.ended ? 1 : 4] : i === 1 ? color : '#c3aebf';
      out.fillText(text, x + pad + edge, Math.round(top + edge * 2 + size * LINE * (i + 0.5)));
    });
    out.globalAlpha = 1;
  }

  cut(text, size, width, measure) {
    const key = `${size}|${width}|${text}`;
    if (!this.words.has(key)) {
      if (this.words.size > 2000) this.words.clear();
      this.words.set(key, cutTo(text, width, measure));
    }
    return this.words.get(key);
  }

  // Pointer and keys ---------------------------------------------------------

  hit(e) {
    const p = this.toMap(e);
    return this.members.find((n) => { const b = this.chart.at.get(n.id); return Math.abs(p.x - b.x) <= b.w / 2 && Math.abs(p.y - b.y) <= b.h / 2; })?.id ?? null;
  }

  pick(id) {
    const n = this.kin.nodes.get(id);
    this.focus = id;
    this.dirty = true;
    if (n.ended) { put(this.said, plateWords(n, this.live().now).join(', ')); return; }
    this.onPick(id);
  }

  goTo(id) {
    if (!id) return;
    this.focus = id;
    this.bring(id);
    const n = this.kin.nodes.get(id), boss = this.kin.nodes.get(n.boss);
    put(this.said, [...plateWords(n, this.live().now).filter(Boolean), boss ? `works for ${boss.w.name}` : ''].filter(Boolean).join(', '));
    this.dirty = true;
  }

  listen() {
    const { canvas } = this, fingers = new Map();
    let drag = null, spread = 0, wheel = 0;
    const gap = () => { const [a, b] = [...fingers.values()]; return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY); };
    const hover = (id) => { if (id !== this.hovered) { this.hovered = id; this.dirty = true; } canvas.style.cursor = id ? 'pointer' : 'grab'; };
    canvas.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      canvas.setPointerCapture(e.pointerId);
      fingers.set(e.pointerId, e);
      drag = { x: e.clientX, y: e.clientY, moved: fingers.size > 1 };
      if (fingers.size === 2) spread = gap();
    });
    canvas.addEventListener('pointermove', (e) => {
      if (!fingers.has(e.pointerId)) { if (e.pointerType === 'mouse') hover(this.hit(e)); return; }
      fingers.set(e.pointerId, e);
      if (fingers.size === 2) {
        const now = gap(), [a, b] = [...fingers.values()];
        if (now > spread * ZOOM_STEP || now < spread / ZOOM_STEP) { this.zoom(now > spread ? ZOOM_STEP : 1 / ZOOM_STEP, { clientX: (a.clientX + b.clientX) / 2, clientY: (a.clientY + b.clientY) / 2 }); spread = now; }
        return;
      }
      if (fingers.size !== 1) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y, k = ratio() / this.camera.scale;
      if (!drag.moved && Math.hypot(dx, dy) < DRAG_PX) return;
      drag = { x: e.clientX, y: e.clientY, moved: true };
      canvas.style.cursor = 'grabbing';
      this.pan(-dx * k, -dy * k);
      // The map has to stay under the pointer.
      this.aim();
      Object.assign(this.camera, { x: this.goal.x, y: this.goal.y });
    });
    const up = (e) => {
      if (!fingers.delete(e.pointerId)) return;
      const click = !drag.moved && e.type === 'pointerup' && !fingers.size;
      if (fingers.size) { const [f] = fingers.values(); drag = { x: f.clientX, y: f.clientY, moved: true }; return; }
      const id = this.hit(e);
      if (e.pointerType === 'mouse') hover(id);
      if (click && id) this.pick(id);
    };
    canvas.addEventListener('pointerup', up);
    canvas.addEventListener('pointercancel', up);
    canvas.addEventListener('pointerleave', () => { if (!fingers.size) hover(null); });
    canvas.addEventListener('wheel', (e) => {
      e.preventDefault();
      const delta = e.deltaY * [1, 33, 400][e.deltaMode];
      if (Math.sign(delta) !== Math.sign(wheel)) wheel = 0;
      wheel += delta;
      if (Math.abs(wheel) < 60) return;
      this.zoom(wheel < 0 ? ZOOM_STEP : 1 / ZOOM_STEP, e);
      wheel = 0;
    }, { passive: false });
    canvas.addEventListener('keydown', (e) => {
      if (e.ctrlKey || e.altKey || e.metaKey) return;
      const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (way && e.shiftKey) this.pan(way[0] * PAN, way[1] * PAN);
      else if (way) this.goTo(this.focus && this.chart.next(this.focus, ...way));
      else if (e.key === 'Home') this.goTo(this.top ?? this.members[0]?.id);
      else if ((e.key === 'Enter' || e.key === ' ') && this.focus) this.pick(this.focus);
      else if (e.key === '+' || e.key === '=') this.zoom(ZOOM_STEP);
      else if (e.key === '-') this.zoom(1 / ZOOM_STEP);
      else if (e.key === '0') this.tidy();
      else return;
      e.preventDefault();
    });
    for (const type of ['focus', 'blur']) canvas.addEventListener(type, () => { this.dirty = true; });
    // The first Escape closes an open brain, which the staff list sees to. This listener has to come before it.
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && this.isOpen && !this.picked) { e.stopPropagation(); this.close(); } }, { capture: true });
  }
}
