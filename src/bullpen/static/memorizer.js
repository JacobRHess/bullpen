// The Memorizer: drop someone idle in and their session is filed as a transcript with a handoff.
import { INK, RAMP, SHADOW } from './palette.js';
import { make, place, put } from './dom.js';
import { ONLY_TO_LOOK, mayAct, post } from './post.js';
import { openHistory } from './history.js';
import { isStale } from './status.js';
import { Farewell, farewells } from './farewell.js';

const { metal, wood, gold, green, red, paper, teal } = RAMP;
const BRAIN = ['#6b2f52', '#a34f7c', '#d97fa6', '#f0a8c4', '#fbd3e0'];
const SAY_MS = 7000, LOST_MS = 10e3, WAIT_MS = 5000, TICK_MS = 250, AWAY_MS = 700, FLASH_MS = 450;
const MEETS = 'It is in a meeting. Wait until that is over, or stop it';
const BOUNCED = 'Thrown ones bounce off. To save and close one, let go of it over the Memorizer';
const TALKERS = new Set(['claude', 'codex', 'opencode']);
const RUNNING = new Set(['reading', 'writing']);
const WORDS = { reading: 'Saving the transcript', writing: 'Writing the handoff', saved: 'Saved', partly: 'Saved without a handoff', failed: 'Not saved' };

/** Why this one cannot be memorized now, or '' if it can. The server has the last word. */
export function refusal(w) {
  if (w.parent) return 'A chudling is memorized with its lead';
  if (w.place) return `Its session is on ${w.place}, and the Memorizer only takes sessions of this PC`;
  if (!TALKERS.has(w.kind)) return 'It keeps no session to memorize';
  if (w.state === 'waiting' && !isStale(w)) return 'It needs you. Answer it first';
  return w.state !== 'idle' || isStale(w) ? 'Still busy. Try again when it is idle' : '';
}

const memorize = (id) => post('api/memorize', { id });

/** Someone with `inside` set is in the machine and not drawn. With `bound` they are walking to it. */
const SCREECH_MS = 1300, SPAT_MS = 4000, GHOST_MS = 3200;
export class Memorizer {
  /** ways has sendTo(actor, point), out(actor), which throws someone back into the hall, changed(), and meets(id). */
  constructor(ways) { Object.assign(this, { ways, at: null, jobs: [], soon: [], timer: 0, ghosts: [], said: '', saidAt: -Infinity, flashAt: -Infinity, screechAt: -Infinity, asked: new Map() }); }

  /** Why not this one now, or ''. */
  why(w) { return refusal(w) || (this.ways.meets(w.id) ? MEETS : '') || (mayAct() ? '' : ONLY_TO_LOOK); }

  get front() { const { x, y, w, h } = this.at; return { x: x + w / 2, y: y + h + 12 }; }
  /** Whoever was saved and closed does not come out again. A ghost does. */
  bury(a) {
    this.ghosts.push({ colour: a.look.accent, at: performance.now() });
    this.flashAt = performance.now();
    this.ways.changed();
  }

  get running() { return this.jobs.find((j) => RUNNING.has(j.state)); }

  over(p) {
    if (!this.at) return false;
    const { x, y, w, h } = this.at;
    return p.x >= x - 4 && p.x < x + w + 4 && p.y >= y - 30 && p.y < y + h + 6;
  }

  /** From 1 to 0 while someone who was thrown in screeches. */
  screech(now) { return Math.max(0, 1 - (now - this.screechAt) / SCREECH_MS); }

  say(words) { this.said = words; this.saidAt = performance.now(); this.ways.changed(); }

  /** The words on the plate under the machine, or '' for none. */
  plate(now) {
    if (now - this.saidAt < SAY_MS) return this.said;
    const job = this.running;
    return job ? `${WORDS[job.state]}: ${job.name}` : '';
  }

  /** The same as dropping them in, for whoever does not drag. They walk here once the server has started. */
  async ask(w) {
    const why = this.why(w);
    if (why) { this.asked.set(w.id, why); return; }
    await this.send(w, null);
  }

  /** Nothing goes to the server until the user has had a few seconds to say no. */
  send(w, who) {
    return new Promise((settled) => {
      this.asked.set(w.id, 'It is saved and then closed. "Keep it" by the office stops that');
      const s = { id: w.id, name: w.name, who, at: performance.now() + WAIT_MS };
      // Without words it has begun.
      const end = (said) => { this.soon = this.soon.filter((x) => x !== s); this.asked.delete(s.id); if (said) this.say(said); this.show(); };
      s.stop = (said) => { end(said); if (who) this.leave(who); settled(); };
      s.go = async () => {
        end('');
        if (who) who.job = { n: null, since: performance.now() };
        try {
          const job = await memorize(s.id);
          if (who?.job) who.job = { n: job.n, since: performance.now() };
        } catch (error) {
          this.say(error.message);
          if (who) this.leave(who); else this.asked.set(s.id, error.message);
        }
        settled();
      };
      this.soon = [...this.soon, s];
      this.show();
    });
  }

  /** Counts down, and starts those whose time is up. */
  show() {
    clearTimeout(this.timer);
    for (const s of this.soon) if (performance.now() >= s.at) s.go();
    this.strip ??= new Farewell((line) => this.keep(line));
    this.strip.draw(farewells(this.soon, this.jobs, performance.now()));
    if (this.soon.length) this.timer = setTimeout(() => this.show(), TICK_MS);
  }

  /** The press on "Keep it". */
  async keep({ stop, job }) {
    if (stop) { stop('It stays. Nothing was saved'); return; }
    try {
      await post('api/memorize/keep', { n: job.n });
      job.keep = 'kept';
      this.say(`${job.name} stays open`);
      this.show();
    } catch (error) { this.say(error.message); }
  }

  /** For someone's brain view: whether they can be memorized now, and how the last time went. */
  about(w) {
    const job = this.jobs.findLast((j) => j.worker === w.id), busy = job && RUNNING.has(job.state);
    const told = job && `${WORDS[job.state]}${job.note ? `. ${job.note}` : ''}`;
    return { ready: !busy && !this.why(w) && !this.soon.some((s) => s.id === w.id), news: this.asked.get(w.id) ?? told ?? '' };
  }

  /** Someone was let go over the machine. False if they do not fit, and then they fall as usual. */
  drop(who) {
    const why = this.why(who.w);
    if (why) { this.say(why); who.offAt = performance.now(); return false; }
    this.enter(who);
    this.screechAt = performance.now();
    this.ways.screech();
    this.send(who.w, who);
    return true;
  }

  enter(a) {
    Object.assign(a, { inside: true, held: true, flying: false, bound: false, path: [], z: 0, daze: 0, ...this.front });
    this.flashAt = performance.now();
    this.ways.changed();
  }

  leave(a) {
    if (!a.inside) return;
    Object.assign(a, { inside: false, held: false, bound: false, job: null, spatAt: performance.now(), offAt: performance.now(), ...this.front });
    this.flashAt = performance.now();
    this.ways.out(a);
  }

  /** After each look around: brings in whoever is being memorized, and lets out whoever is done. */
  sync(at, jobs, actors, opening) {
    this.at = at;
    const before = this.jobs, same = (j) => (x) => x.n === j.n && x.at === j.at;
    const ended = opening ? [] : jobs.filter((j) => !RUNNING.has(j.state) && RUNNING.has((before.find(same(j)) ?? { state: 'reading' }).state));
    this.jobs = jobs;
    for (const s of this.soon) {
      const a = actors.find((x) => x.w.id === s.id && !x.leaving);
      if (!a) s.stop(`${s.name} has left by itself. Nothing was saved`);
      else if (this.why(a.w)) s.stop(`${s.name} stays. ${this.why(a.w)}`);
    }
    this.show();
    for (const j of ended) this.say(j.state === 'failed' ? `Not saved. ${j.note}` : j.closed ? `Saved and gone: ${j.name}` : j.state === 'saved' ? `Saved and still open: ${j.name}` : `${WORDS[j.state]}: ${j.name}`);
    for (const a of actors) {
      if (a.leaving || this.soon.some((s) => s.who === a)) continue;
      const job = jobs.findLast((j) => j.worker === a.w.id), busy = a.w.state !== 'idle', known = !a.job || jobs.some((j) => j.n === a.job.n && j.worker === a.w.id);
      if (a.inside) {
        const waiting = !known && performance.now() - a.job.since < LOST_MS;
        if (busy || !(waiting || (known && job && RUNNING.has(job.state)))) this.leave(a);
      } else if (job && RUNNING.has(job.state) && !busy) {
        if (opening) this.enter(a);
        else if (!a.held && !a.flying && !(a.daze > 0) && !a.bound) { a.bound = true; this.ways.sendTo(a, this.front); }
      } else if (a.bound) {
        a.bound = false;
        this.ways.sendTo(a, null);
      }
    }
  }

  /** Closing somebody has to be meant, so a throw never does it. Not again while they are still on their way off. */
  bounce(a) {
    const now = performance.now();
    if (now - (a.offAt ?? -Infinity) < AWAY_MS) return;
    a.offAt = now;
    Object.assign(a, { tx: a.tx * -0.6, ty: Math.abs(a.ty) * 0.6 + 60, vz: Math.max(a.vz, 40) });
    if (now - (a.spatAt ?? -Infinity) > SPAT_MS) this.say(BOUNCED);
  }

  /** Those who walk here by themselves climb in when they arrive. */
  step(actors) {
    for (const a of actors) {
      if (a.flying && this.over(a)) this.bounce(a);
      if (!a.bound) continue;
      if (a.held || a.flying || a.leaving) a.bound = false;
      else if (!a.path.length) this.enter(a);
    }
  }

  draw(g, t, lit) {
    const { x, y, w, h } = this.at;
    this.ghosts = this.ghosts.filter((o) => performance.now() - o.at < GHOST_MS);
    drawMachine(g, x + w / 2, y + h - 3, { t, lit, hum: Boolean(this.running), flash: performance.now() - this.flashAt < FLASH_MS });
    for (const o of this.ghosts) { drawGhost(g, x + w / 2, y + 6, (performance.now() - o.at) / GHOST_MS, o.colour); this.ways.changed(); }
  }
}

/** gone runs from 0 to 1 while it floats up and fades. */
function drawGhost(g, x, y, gone, colour) {
  const at = Math.round(x + Math.sin(gone * 14) * 6), top = Math.round(y - 8 - gone * 46);
  const r = (c, a, b, w, h) => { g.fillStyle = c; g.fillRect(at + a, top + b, w, h); };
  g.globalAlpha = Math.min(1, (1 - gone) * 1.6) * 0.9;
  r(colour[3], -7, -14, 14, 1); r(colour[3], -9, -12, 18, 12);
  r('#f3f7ff', -6, -13, 12, 2); r('#f3f7ff', -8, -11, 16, 11);
  for (const a of [-8, -2, 4]) r('#f3f7ff', a, 0, 4, 3);
  r(INK, -4, -8, 2, 3); r(INK, 3, -8, 2, 3); r(INK, -1, -3, 3, 2);
  r(gold[3], -5, -19, 10, 1); r(gold[3], -6, -18, 1, 1); r(gold[3], 5, -18, 1, 1); r(gold[2], -5, -17, 10, 1);
  g.globalAlpha = 1;
}

const HALF = [[14, 0], [20, 1], [24, 2], [27, 4], [29, 6], [30, 9]];
/** A brain in a glass dome on top of a filing cabinet. x is its middle, y its foot. 88 wide, 74 high. */
export function drawMachine(g, x, y, { t = 0, lit = false, hum = false, flash = false } = {}) {
  const r = (c, a, b, w, h) => { g.fillStyle = c; g.fillRect(Math.round(x) + a, Math.round(y) + b, w, h); };
  const shake = hum && Math.floor(t * 14) % 2 ? 1 : 0, beat = hum ? Math.floor(t * 5) % 2 : 0, glow = lit || flash;
  r(SHADOW, -42, -1, 88, 5);

  // Pipes from the dome into the drawers on both sides.
  for (const s of [-1, 1]) {
    const px = s < 0 ? -43 : 37;
    r(INK, px - 1, -45, 8, 34); r(metal[2], px, -44, 6, 32); r(metal[4], px, -44, 1, 32); r(metal[1], px + 4, -44, 2, 32);
    r(gold[1], px - 1, -30, 8, 3); r(gold[3], px - 1, -30, 8, 1);
    if (hum) r(teal[4], px + 2, -44 + (Math.floor(t * 22 + (s > 0 ? 9 : 0)) % 28), 2, 4);
  }

  // The cabinet: a worktop with a lamp on each end, over six drawers.
  r(INK, -37, -38, 74, 38); r(wood[1], -36, -37, 72, 36); r(wood[2], -36, -37, 70, 2); r(wood[0], 34, -35, 2, 34); r(wood[0], -36, -3, 72, 2);
  for (let i = 0; i < 6; i++) {
    const dx = -33 + (i % 3) * 23, dy = i < 3 ? -33 : -18, pulled = hum && Math.floor(t * 2.2) % 6 === i ? 2 : 0;
    r(INK, dx - 1, dy - 1, 21, 14);
    r(pulled ? wood[4] : wood[3], dx, dy + pulled, 19, 12 - pulled); r(wood[4], dx, dy + pulled, 19, 1); r(wood[1], dx, dy + 11, 19, 1);
    if (pulled) { r(paper[4], dx + 3, dy - 1, 6, 3); r(paper[2], dx + 10, dy, 5, 2); }
    r(paper[3], dx + 5, dy + 3 + pulled, 9, 3); r(paper[1], dx + 6, dy + 4 + pulled, 6, 1);
    r(gold[0], dx + 7, dy + 8, 5, 2); r(gold[3], dx + 7, dy + 8, 5, 1);
  }

  // The collar, with lights that run while it works.
  r(INK, -34, -46, 68, 9); r(metal[2], -33, -45, 66, 7); r(metal[4], -33, -45, 66, 1); r(metal[1], -33, -39, 66, 1);
  for (let i = 0; i < 7; i++) {
    const on = glow || (hum && (Math.floor(t * 8) + i) % 7 < 2);
    r(INK, -28 + i * 9, -43, 4, 4); r(on ? (hum ? gold[3] : green[4]) : i % 2 ? red[1] : green[1], -27 + i * 9, -42, 2, 2);
  }

  // The dome, cut in rows so that its edge is round.
  const edge = (row) => HALF[Math.min(HALF.length - 1, HALF.findLastIndex(([, from]) => from <= row))][0];
  for (let row = 0; row < 27; row++) {
    const half = edge(row), b = -73 + row;
    r(INK, -half - 1, b, half * 2 + 2, 1);
    if (row) r(glow ? '#3d8f86' : '#1f4a55', -half, b, half * 2, 1);
  }
  brain(r, shake, beat, glow);
  if (hum) for (let i = 0; i < 5; i++) { const up = (t * 13 + i * 5.3) % 22; r(teal[4], [-24, 22, -18, 25, 18][i], -48 - Math.floor(up), 2, 2); }
  r('#cfeef0', -22, -66, 2, 9); r('#cfeef0', -20, -69, 4, 2); r('#7fb9c0', 24, -56, 1, 6);
  if (flash) { g.globalAlpha = 0.45; for (let row = 1; row < 27; row++) { const half = edge(row); r('#fff6d6', -half, -73 + row, half * 2, 1); } g.globalAlpha = 1; }
}

function brain(r, shake, beat, glow) {
  const [dark, low, mid, high, shine] = glow ? [BRAIN[1], ...BRAIN.slice(2), '#ffffff'] : BRAIN, y = -67 + shake;
  const rows = [[7, 1], [12, 2], [15, 3], [17, 4], [18, 4], [18, 4], [17, 3], [13, 3]];
  let at = y - beat;
  r(dark, -3, at + 21, 6, 5); r(low, -2, at + 21, 3, 5);
  for (const [half, tall] of rows) {
    const h = Math.min(tall, 3);
    r(dark, -half - 1, at, half * 2 + 2, h); r(mid, -half, at, half * 2, h); r(low, half - 3, at, 3, h); r(high, -half, at, 3, h);
    at += h;
  }
  const top = y - beat;
  r(dark, -1, top, 1, 20);
  for (const [a, b, w] of [[-13, 5, 7], [-8, 9, 6], [-16, 12, 6], [-9, 15, 6], [4, 4, 6], [8, 8, 7], [3, 12, 6], [9, 15, 6]]) { r(low, a, b + top, w, 1); r(dark, a + w, b + top, 1, 3); r(high, a, b + top + 1, w - 1, 1); }
  r(shine, -10, top + 2, 4, 1); r(shine, 4, top + 2, 3, 1);
}

// The list ---------------------------------------------------------------------

const rows = new Map();
const EMPTY = 'Drag someone idle from their desk onto the Memorizer in the entrance hall. It saves the transcript, the original session and a handoff in the Bullpen Memories folder in your user folder, and then closes the agent. You have a few seconds to say no.';
const OLDER = 'Everything is in the Bullpen Memories folder in your user folder. This list starts afresh with Bullpen.';

/** Newest first. A row keeps its elements, so that its button does not lose the focus. */
export function listMemories(box, jobs) {
  const here = new Set(jobs.map((j) => `${j.n} ${j.at}`));
  for (const key of rows.keys()) if (!here.has(key)) rows.delete(key);
  if (!rows.foot) {
    rows.foot = make('small');
    rows.all = make('button', 'key', 'See everything it ever saved');
    rows.all.addEventListener('click', openHistory);
  }
  put(rows.foot, jobs.length ? OLDER : EMPTY);
  place(box, [...[...jobs].reverse().map((job) => {
    const key = `${job.n} ${job.at}`;
    let row = rows.get(key);
    if (!row) {
      const parts = { name: make('b'), state: make('span'), note: make('small'), open: make('button', 'key', 'Open folder') };
      parts.open.addEventListener('click', () => (mayAct() ? post('api/memorize/open', { n: job.n }) : Promise.reject(new Error(ONLY_TO_LOOK))).catch((error) => put(parts.note, error.message)));
      row = { ...parts, item: make('div', 'memory', parts.name, parts.state, parts.note, parts.open) };
      rows.set(key, row);
    }
    put(row.name, job.name);
    put(row.state, job.closed ? 'Saved and closed' : WORDS[job.state] ?? job.state);
    row.item.dataset.state = job.state;
    if (row.shown !== job.note) { row.shown = job.note; put(row.note, job.note ?? ''); }
    row.open.hidden = !job.folder;
    return row.item;
  }), rows.foot, rows.all]);
}
