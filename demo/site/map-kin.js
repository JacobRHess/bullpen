// Who is on the family map: everybody the office reports, and for a while those who have ended.
import { bossOf } from './family.js';
import { ago, isStale, lookOf, statusText } from './status.js';

export const STUMP_MS = 150e3, MOST_STUMPS = 24;
// After a longer silence than this between two reports nobody knows when things happened.
export const GAP_MS = 30e3;

export function tokenWords(n) {
  if (!n) return '';
  return n < 1000 ? `${n} tokens` : n < 999_500 ? `${Math.round(n / 1000)}k tokens` : `${(n / 1e6).toFixed(1)}M tokens`;
}

/** What a plate says: the name, what it does now, and how long and how much. */
export function plateWords({ w, ended, lastSeen }, now) {
  const tokens = tokenWords(w.context), look = lookOf(w, now);
  if (ended) return [w.name, lastSeen ? `Ended, last seen ${ago(lastSeen, now)} ago` : `Ended ${ago(ended, now)} ago`, tokens];
  const since = (w.parent && w.detail.started) || w.since, busy = !isStale(w) && ['working', 'holding', 'waiting'].includes(look);
  return [w.name, statusText(w, now), [busy && since ? `for ${ago(since, now)}` : '', tokens].filter(Boolean).join(', ')];
}

export class Kin {
  constructor() { this.nodes = new Map(); this.told = new Map(); this.last = null; }

  /**
   * Takes in what the office just reported. `reports` are those of the released helpers.
   * Returns what happened since the last time: [{kind: 'start' or 'report', from, to}].
   */
  observe(workers, reports, now) {
    const news = [], { last } = this, missed = last !== null && now - last > GAP_MS, here = new Set(workers.map((w) => w.id)), known = this.nodes;
    for (const w of workers) {
      const old = known.get(w.id);
      if (last !== null && (!old || old.ended)) news.push({ kind: 'start', to: w.id });
      known.set(w.id, { id: w.id, w, ended: null, boss: null });
    }
    const outcome = new Map(reports.map((r) => [r.id, r]));
    for (const n of known.values()) {
      if (here.has(n.id) || n.ended) continue;
      n.ended = now;
      if (missed) n.lastSeen = last;
      // Someone who had long been silent, or a helper that was called back, did not report. Nor did anybody who went
      // together with the one they work for: that is how it looks when a session is closed.
      const helper = outcome.get(n.id), reported = n.id.startsWith('crew:') ? helper?.state === 'done' : n.w.state === 'working' && !isStale(n.w);
      if (reported && here.has(n.boss)) news.push({ kind: 'report', from: n.id });
    }
    // A helper that goes on looking reports after every round.
    for (const r of reports) {
      if (this.told.has(r.id) && this.told.get(r.id) !== r.say && here.has(r.id)) news.push({ kind: 'report', from: r.id });
      this.told.set(r.id, r.say);
    }
    for (const id of this.told.keys()) if (!outcome.has(id)) this.told.delete(id);
    for (const r of here) if (r.startsWith('crew:') && !this.told.has(r)) this.told.set(r, null);
    this.join();
    this.clear(now);
    this.last = now;
    if (missed) return [];
    return news.map((n) => (n.kind === 'start' ? { ...n, from: known.get(n.to).boss } : { ...n, to: known.get(n.from)?.boss })).filter((n) => n.from && n.to);
  }

  join() {
    for (const n of this.nodes.values()) {
      const boss = bossOf(n.w);
      n.boss = this.nodes.has(boss) && boss !== n.id ? boss : null;
    }
    // Parents that form a ring would leave nobody in the middle.
    for (const n of this.nodes.values()) {
      const seen = new Set([n.id]);
      for (let at = n; at.boss !== null; at = this.nodes.get(at.boss)) {
        if (seen.has(at.boss)) { at.boss = null; break; }
        seen.add(at.boss);
      }
    }
  }

  // Stumps go when their time is up or when there are too many, but never from under somebody else.
  clear(now) {
    const stumps = [...this.nodes.values()].filter((n) => n.ended).sort((a, b) => b.ended - a.ended), old = new Set(stumps.filter((n, i) => i >= MOST_STUMPS || now - n.ended > STUMP_MS).map((n) => n.id));
    for (let again = true; again;) {
      again = false;
      const needed = new Set([...this.nodes.values()].map((n) => n.boss));
      for (const id of old) if (!needed.has(id)) { this.nodes.delete(id); old.delete(id); again = true; }
    }
    for (const n of this.nodes.values()) if (n.ended && n.boss === null && bossOf(n.w)) this.nodes.delete(n.id);
    this.join();
  }

  top(id) {
    let n = this.nodes.get(id);
    while (n && n.boss !== null) n = this.nodes.get(n.boss);
    return n?.id ?? null;
  }

  depth(id) {
    let steps = 0;
    for (let n = this.nodes.get(id); n.boss !== null; n = this.nodes.get(n.boss)) steps++;
    return steps;
  }

  /** The family of the one at the top, or everybody for null. */
  family(top) { return [...this.nodes.values()].filter((n) => top === null || this.top(n.id) === top); }
}
