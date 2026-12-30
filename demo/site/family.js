// Who reports to whom. Neither may hang if the parents ever form a ring.

/** Whom someone works for. A released helper works for the lead that it joined. */
export const bossOf = (w) => w.helps ?? w.parent;

/** Everyone below `id`, each lead before its own team. */
export function under(workers, id, seen = new Set([id])) {
  return workers.filter((w) => bossOf(w) === id && !seen.has(w.id)).flatMap((w) => {
    seen.add(w.id);
    return [w, ...under(workers, w.id, seen)];
  });
}

/** The lead at the top, or the last one present on the way there. */
export function topLead(workers, w) {
  const byId = new Map(workers.map((x) => [x.id, x])), seen = new Set();
  let top = w;
  while (byId.has(bossOf(top)) && !seen.has(top.id)) {
    seen.add(top.id);
    top = byId.get(bossOf(top));
  }
  return top;
}

const REACHED = /^(?:(?:claude|codex|opencode|ollama):|far:[^:]+:(?:ollama:|(?:claude|opencode)-desk$|(?:claude|codex|opencode)-desk:))/;

/** Whom a message for this one goes to: itself, its lead, or null if Bullpen has no way to reach it. */
export function hearer(w, workers) {
  if (w.parent === 'manager' || !workers.length) return null;
  const top = w.parent ? topLead(workers, w) : w;
  return (REACHED.test(top.id) || top.door) && !top.parent ? top : null;
}
