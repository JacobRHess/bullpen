// The council on the page: what the server says about it, and what is going on at the round table.
import { drawChamber, glowChamber, memberAt, mouthOf } from './council-art.js';
import { CouncilPanel } from './council-panel.js';
import { firsts, gist, isOut, isRunning, keepLost, latest, outfit, progress, readCouncils, stamp, wrap, wrongCouncils } from './council-words.js';
import { INK, RAMP, STATUS } from './palette.js';

const ASK = 'Ask several models one question. They vote, and one writes the verdict';
const BUSY_MS = 1500, QUIET_MS = 10e3, GIVE_UP_MS = 15e3;
const FLIGHT_MS = 1100, FALL_MS = 700, BANG_MS = 1400, SPEECH_MS = 6500, NEXT_MS = 3500, REPEAT_MS = 9000;
// The table is cleared when the last council has been over for this long.
const CLEAR_MS = 15 * 60e3, NEWS_MS = 12e3;
export class Council {
  /** `changed` asks for a new picture, `calm` says whether motion is unwanted. */
  constructor({ changed, calm }) {
    Object.assign(this, { changed, calm, at: null, data: null, trouble: '', topics: [], asked: false, speeches: [], flights: [], known: new Map(), ended: new Map(), told: '', turn: 0, bangAt: -Infinity, crownAt: -Infinity, newsAt: -Infinity, timer: 0, halted: null });
    this.panel = new CouncilPanel(this);
    this.button = document.getElementById('council');
    this.button.addEventListener('click', () => this.panel.open());
  }

  get table() {
    const c = this.data && latest(this.data.councils);
    if (!c || isRunning(c)) return c;
    return Date.now() - (c.ended ?? this.ended.get(c.id) ?? stamp(c)) < CLEAR_MS ? c : undefined;
  }

  get running() { return this.data?.councils.find(isRunning); }

  /** Frames a second it needs, or 0. */
  pace(now) {
    if (now - this.bangAt < BANG_MS || now - this.crownAt < FALL_MS || this.flights.length) return 20;
    return this.running || this.speech(now) ? 8 : 0;
  }

  // Asking the server -----------------------------------------------------------

  /** Looks now, and keeps looking while a council sits or the panel is open. */
  async poll() {
    clearTimeout(this.timer);
    const turn = ++this.turn;
    try {
      const { trouble, next } = await this.ask();
      if (turn !== this.turn) return;
      this.trouble = trouble;
      if (next) this.take(next);
    } finally {
      if (turn === this.turn) {
        const live = this.running;
        this.button.title = live ? `${progress(live)}. Click to watch` : ASK;
        this.button.classList.toggle('live', Boolean(live));
        this.panel.update();
        if (live || this.panel.isOpen) this.timer = setTimeout(() => this.poll(), BUSY_MS);
        else if (this.told === '') this.timer = setTimeout(() => this.poll(), QUIET_MS);
      }
    }
  }

  /** What the server says, or what is wrong. */
  async ask() {
    let r, text;
    try {
      r = await fetch('api/council', { signal: AbortSignal.timeout(GIVE_UP_MS) });
      text = await r.text();
    } catch (error) {
      if (!['TimeoutError', 'TypeError'].includes(error.name)) throw error;
      return { trouble: error.name === 'TimeoutError' ? 'The council is slow to answer. Still trying.' : 'Lost contact with the council. Still trying.' };
    }
    if (r.status === 404) return { trouble: 'This Bullpen has no council. Restart it to get the newest version.' };
    if (!r.ok) return { trouble: `The council cannot be reached. ${text || `HTTP ${r.status}`}` };
    const sent = (what) => ({ trouble: `The bullpen server sent ${what}. Restart it and reload this page.` });
    let raw;
    try { raw = JSON.parse(text); } catch { return sent('something that is not a council'); }
    const next = readCouncils(raw), wrong = wrongCouncils(next);
    return wrong ? sent(wrong) : { trouble: '', next };
  }

  /** What happened since the last look is played at the table. What was there before the page opened is not. */
  take(next) {
    const opening = !this.data, now = performance.now();
    if (!opening) next = keepLost(this.data.councils, next, Date.now());
    for (const c of next.councils) if (c.id === this.halted && isRunning(c)) c.stopping = true;
    this.data = next;
    for (const m of next.available) outfit(m.id);
    for (const c of next.councils) {
      for (const m of c.members) outfit(m.id);
      const seen = this.known.get(c.id), here = { answers: new Set(c.members.filter((m) => m.answer).map((m) => m.id)), votes: c.judgements.length, state: c.state };
      this.known.set(c.id, here);
      if (opening) continue;
      if (seen?.state !== c.state && !isRunning(c)) this.ended.set(c.id, Date.now());
      if (c !== this.table) continue;
      if (!seen) this.speeches = [];
      for (const m of c.members) if (m.answer && !seen?.answers.has(m.id)) this.say(m.id, m.answer, now);
      for (const j of c.judgements.slice(seen?.votes ?? 0)) {
        if (j.order.length) this.flights.push({ by: j.by, to: j.order[0], at: now + this.flights.length * 300 });
        if (j.why) this.say(j.by, j.why, now);
      }
      if (seen && seen.state !== c.state) {
        if (c.state === 'judging' || !isRunning(c)) this.speeches = this.speeches.filter((s) => s.at > now - NEXT_MS && s.at <= now);
        if (!isRunning(c)) this.newsAt = now;
        if (c.state === 'done') {
          this.bangAt = now;
          this.crownAt = now + BANG_MS;
          const best = c.members.find((m) => m.rank === 1);
          this.speeches = best?.answer ? [{ id: best.id, text: gist(best.answer), at: this.crownAt + FALL_MS }] : [];
        }
      }
    }
    if (this.table) this.changed();
  }

  say(id, text, now) { this.speeches.push({ id, text: gist(text), at: Math.max(now, (this.speeches.at(-1)?.at ?? -Infinity) + NEXT_MS) }); }

  /** Who is speaking now. While nothing new comes in, those who have answered repeat themselves now and then. */
  speech(now) {
    const current = this.speeches.findLast((s) => s.at <= now);
    if (current && now - current.at < SPEECH_MS) return current;
    const c = this.table, told = c?.state === 'answering' ? c.members.filter((m) => m.answer) : [];
    if (!told.length || now % REPEAT_MS > SPEECH_MS) return null;
    const m = told[Math.floor(now / REPEAT_MS) % told.length];
    return { id: m.id, text: gist(m.answer), at: 0 };
  }

  // The chamber -------------------------------------------------------------------

  /** `brief` is the council in api/state. With it the page asks for more only when something has changed, since every
      question about who is available may start a program. Without it the page has to look now and then. */
  sync(at, topics, brief) {
    this.at = at;
    this.topics = topics;
    const told = brief === undefined ? '' : JSON.stringify(brief && [brief.id, brief.state]);
    if (told === this.told && this.asked) return;
    this.told = told;
    this.asked = true;
    if (brief !== null) this.poll();
  }

  over(p) { return Boolean(this.at) && p.x >= this.at.x && p.x < this.at.x + this.at.w && p.y >= this.at.y - 11 && p.y < this.at.y + this.at.h; }

  /** The words for whatever is under the pointer. */
  title(p) {
    const c = this.table, m = c && c.members[memberAt(this.at, c.members.length, p)];
    return `${m ? m.name : 'Council'}\n${c ? `${progress(c)}. Click to read it` : 'Click to ask several models one question'}`;
  }

  scene(now) {
    const c = this.table;
    this.flights = this.flights.filter((f) => now - f.at < FLIGHT_MS && !this.calm());
    if (!c) return { members: [], lit: false, writing: false, bang: 0, flights: [] };
    const votes = firsts(c), number = (id) => c.members.findIndex((m) => m.id === id), voted = new Set(c.judgements.map((j) => j.by));
    for (const f of this.flights) votes.set(f.to, votes.get(f.to) - 1);
    const fall = Math.min(1, Math.max(0, (now - this.crownAt) / FALL_MS));
    const mood = (m) => {
      if (isOut(m)) return 'out';
      if (c.state === 'answering') return m.answer ? 'ready' : 'thinking';
      return c.state === 'judging' && !voted.has(m.id) ? 'judging' : 'sitting';
    };
    return {
      members: c.members.map((m) => ({ kind: m.kind, ...outfit(m.id), mood: mood(m), votes: votes.get(m.id) ?? 0, crown: c.state === 'done' && m.rank === 1 ? (this.calm() ? 1 : fall) : 0 })),
      lit: isRunning(c), writing: c.state === 'writing', bang: Math.min(1, Math.max(0, (now - this.bangAt) / BANG_MS)),
      flights: this.flights.filter((f) => f.at <= now).map((f) => ({ from: number(f.by), to: number(f.to), k: (now - f.at) / FLIGHT_MS })),
    };
  }

  draw(g, t) { drawChamber(g, this.at, this.scene(performance.now()), t); }

  glow(g, hour) { glowChamber(g, this.at, Boolean(this.running), hour < 6 || hour > 20 ? 0.9 : hour < 8 || hour > 17 ? 0.5 : 0.15); }

  /** The plate below the dais and the speech bubble, whose box it returns, at the resolution of the screen. */
  write(out, pen, at, s, dpr, lit) {
    const now = performance.now(), c = this.table, size = Math.round(Math.max(12 * dpr, Math.min(20 * dpr, 8 * s)));
    pen.size(size);
    const news = c && (isRunning(c) || now - this.newsAt < NEWS_MS);
    const words = news ? progress(c) : 'Council', pad = Math.round(size * 0.35), wide = Math.ceil(pen.measure(words)) + pad * 2;
    const left = Math.round(at.x(this.at.x + this.at.w / 2) - wide / 2), top = Math.round(at.y(this.at.y + this.at.h - 4) - size * 0.4);
    if (news || wide < this.at.w * s * 0.8) {
      out.fillStyle = news ? STATUS.working : RAMP.gold[1];
      out.fillRect(left - 1, top - 1, wide + 2, size + 2);
      out.fillStyle = INK;
      out.fillRect(left, top, wide, size);
      pen.text(words, left + pad, top + size / 2, news ? STATUS.working : lit ? RAMP.gold[4] : RAMP.paper[3]);
    }
  }

  // What a member says, or nothing while it would cover one of the boxes in taken. Returns its own box.
  speak(out, pen, at, s, dpr, taken) {
    const c = this.table, said = c && this.speech(performance.now()), size = Math.round(Math.max(12 * dpr, Math.min(20 * dpr, 8 * s)));
    pen.size(size);
    return said ? this.bubble(out, pen, at, s, size, c, said, taken) : null;
  }

  bubble(out, pen, at, s, size, c, said, taken) {
    const i = c.members.findIndex((m) => m.id === said.id), m = c.members[i], tip = m && mouthOf(this.at, c.members, i, c.state === 'done' && m.rank === 1);
    if (!tip) return null;
    const pad = Math.round(size * 0.45), line = Math.round(size * 0.92), most = Math.max(this.at.w * s * 0.9, size * 15);
    const rows = [pen.fit(m.name, most), ...wrap(said.text, most, pen.measure, 3)], wide = Math.ceil(Math.max(...rows.map(pen.measure))) + pad * 2, tall = rows.length * line + pad * 2;
    const x = Math.round(at.x(tip.x)), edge = Math.max(2, Math.round(s)), foot = Math.round(at.y(tip.y));
    const left = Math.round(Math.max(edge + 2, Math.min(out.canvas.width - wide - edge - 2, x - wide / 2))), top = Math.max(edge + 2, foot - tall - edge * 3);
    const whole = { x: left - edge, y: top - edge, w: wide + edge * 2, h: tall + edge * 6 };
    if (taken.some((b) => b.x < whole.x + whole.w && whole.x < b.x + b.w && b.y < whole.y + whole.h && whole.y < b.y + b.h)) return null;
    const box = (color, grow) => { out.fillStyle = color; out.fillRect(left - grow, top, wide + grow * 2, tall); out.fillRect(left, top - grow, wide, tall + grow * 2); };
    box(INK, edge);
    box(RAMP.paper[4], 0);
    for (let k = 0; k < 4; k++) { out.fillStyle = INK; out.fillRect(x - (4 - k) * edge, top + tall + k * edge, (8 - k * 2) * edge, edge); }
    for (let k = 0; k < 3; k++) { out.fillStyle = RAMP.paper[4]; out.fillRect(x - (3 - k) * edge, top + tall + k * edge, (6 - k * 2) * edge, edge); }
    rows.forEach((row, n) => pen.text(row, left + pad, top + pad + line * (n + 0.5), n ? INK : outfit(m.id).robe[1]));
    return whole;
  }
}
