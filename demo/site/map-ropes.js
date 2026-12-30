// The way each rope takes on the family map. A rope never runs under anybody but the two it joins: under a third one it
// would look as if it began there. No drawing.

const CLEAR = 4, ROUND = 8, SHARED = 60;

/** Does the line from p to q pass through the box, or through the inner `share` of it? Its edge may be brushed. */
export function through(p, q, b, share = 1) {
  const halfW = (b.w / 2) * share, halfH = (b.h / 2) * share;
  if (Math.max(p.x, q.x) <= b.x - halfW || Math.min(p.x, q.x) >= b.x + halfW || Math.max(p.y, q.y) <= b.y - halfH || Math.min(p.y, q.y) >= b.y + halfH) return false;
  // It does if the corners are not all on the same side of the line.
  const dx = q.x - p.x, dy = q.y - p.y, at = dx * (b.y - p.y) - dy * (b.x - p.x);
  return Math.abs(at) < Math.abs(dx) * halfH + Math.abs(dy) * halfW;
}

const far = (p, q) => Math.hypot(q.x - p.x, q.y - p.y);

/** The points along a rope, one for every pixel of its length. Between two it hangs a little, past others it is taut. */
export function ropePath(...stops) {
  const path = [];
  if (stops.length === 2) {
    const [from, to] = stops, long = far(from, to), sag = Math.min(16, long * 0.09), steps = Math.max(1, Math.ceil(long));
    for (let i = 0; i <= steps; i++) {
      const f = i / steps;
      path.push({ x: Math.round(from.x + (to.x - from.x) * f), y: Math.round(from.y + (to.y - from.y) * f + Math.sin(f * Math.PI) * sag) });
    }
    return path;
  }
  const add = (n, at) => { for (let i = 0; i < n; i++) { const p = at(i / n); path.push({ x: Math.round(p.x), y: Math.round(p.y) }); } };
  const line = (p, q) => add(Math.ceil(far(p, q)), (f) => ({ x: p.x + (q.x - p.x) * f, y: p.y + (q.y - p.y) * f }));
  const towards = (p, q, by) => { const f = by / (far(p, q) || 1); return { x: p.x + (q.x - p.x) * f, y: p.y + (q.y - p.y) * f }; };
  let at = stops[0];
  for (let i = 1; i < stops.length - 1; i++) {
    const corner = stops[i], by = Math.min(ROUND, far(corner, stops[i - 1]) / 2, far(corner, stops[i + 1]) / 2), into = towards(corner, stops[i - 1], by), out = towards(corner, stops[i + 1], by);
    line(at, into);
    add(Math.ceil(by * 2), (f) => ({ x: into.x * (1 - f) ** 2 + 2 * corner.x * f * (1 - f) + out.x * f * f, y: into.y * (1 - f) ** 2 + 2 * corner.y * f * (1 - f) + out.y * f * f }));
    at = out;
  }
  line(at, stops.at(-1));
  path.push({ x: Math.round(stops.at(-1).x), y: Math.round(stops.at(-1).y) });
  return path;
}

const inside = (p, b) => Math.abs(p.x - b.x) < b.w / 2 && Math.abs(p.y - b.y) < b.h / 2;

/** Does this drawn rope run through somebody other than the two it joins? */
export const blocked = (path, boxes, a, b) => [...boxes].some(([id, box]) => id !== a && id !== b && path.some((p) => inside(p, box)));

/**
 * boxes: Map of id to {x, y, w, h}, which leave more than CLEAR between them. ties: [{id, boss, from, to}], ends inside their boxes.
 * Returns a Map of id to its path: straight if nobody is in the way, else round the corners of whoever is.
 */
export function ropePaths(boxes, ties) {
  const paths = new Map(), bent = new Map();
  for (const t of ties) {
    const path = ropePath(t.from, t.to);
    if (blocked(path, boxes, t.id, t.boss)) bent.set(t.boss, [...(bent.get(t.boss) ?? []), t]); else paths.set(t.id, path);
  }
  if (!bent.size) return paths;
  const all = [...boxes], corners = all.flatMap(([, b]) => [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => ({ sx, sy, x: b.x + sx * (b.w / 2 + CLEAR), y: b.y + sy * (b.h / 2 + CLEAR), owner: null })));
  const free = (p, q, but) => all.every(([id, b]) => id === but || !through(p, q, b));
  // A taut rope turns at a corner only if it would run past it both ways.
  const taut = (c, p) => (p.x - c.x) * c.sx * (p.y - c.y) * c.sy <= 0;
  const seen = new Map(), from = (c) => {
    if (!seen.has(c)) seen.set(c, corners.filter((d) => d !== c && taut(c, d) && taut(d, c) && free(c, d)));
    return seen.get(c);
  };
  for (const [boss, team] of bent) {
    const [{ from: start }] = team, long = new Map(), before = new Map(), done = new Set(), best = new Map(team.map((t) => [t, { long: Infinity }]));
    // Two teams on one rope could not be told apart.
    const price = (p, c) => far(p, c) + (c.owner !== null && c.owner !== boss ? SHARED : 0);
    for (const c of corners) if (taut(c, start) && free(start, c, boss)) long.set(c, price(start, c));
    for (;;) {
      let c = null;
      for (const [d, l] of long) if (!done.has(d) && (c === null || l < long.get(c))) c = d;
      if (c === null || long.get(c) >= Math.max(...[...best.values()].map((b) => b.long))) break;
      done.add(c);
      for (const t of team) {
        const l = long.get(c) + far(c, t.to);
        if (l < best.get(t).long && taut(c, t.to) && free(c, t.to, t.id)) best.set(t, { long: l, last: c });
      }
      for (const d of from(c)) {
        const l = long.get(c) + price(c, d);
        if (l < (long.get(d) ?? Infinity)) { long.set(d, l); before.set(d, c); }
      }
    }
    for (const [t, { last }] of best) {
      if (!last) throw new Error(`No way for the rope from ${boss} to ${t.id}`);
      const stops = [t.to];
      for (let c = last; c; c = before.get(c)) { stops.unshift(c); c.owner ??= boss; }
      paths.set(t.id, ropePath(t.from, ...stops));
    }
  }
  return paths;
}
