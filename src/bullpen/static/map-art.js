// The sea, islands, ropes and stumps of the family map.
import { INK, RAMP } from './palette.js';
import { WITHERED } from './chudlings.js';

const { blue, green, paper, wood } = RAMP;
const SEA = ['#17213a', '#1d2a48', '#26375c'];
export const TILE = 96;

export const ISLES = { lead: { a: 42, b: 15 }, kid: { a: 25, b: 10 }, tiny: { a: 19, b: 8 } };

const canvasOf = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')]; };
const brush = (g) => (c, x, y, w, h) => { g.fillStyle = c; g.fillRect(x, y, w, h); };

/** Two squares of open water that repeat in every direction. */
export function drawSea() {
  return [0, 1].map((beat) => {
    const [c, g] = canvasOf(TILE, TILE), r = brush(g);
    r(SEA[0], 0, 0, TILE, TILE);
    for (const [x, y, w] of [[8, 10, 7], [52, 22, 9], [28, 45, 8], [74, 58, 7], [12, 74, 9], [58, 86, 6]]) {
      const at = x + beat * 2;
      r(SEA[2], at, y, w, 1); r(SEA[1], at - 2, y + 1, 3, 1); r(SEA[1], at + w - 1, y + 1, 3, 1);
    }
    return c;
  });
}

function blob(r, cx, cy, a, b, color, drop = 0) {
  for (let y = -b; y <= b; y++) {
    const half = Math.round((a * Math.sqrt(1 - (y / (b + 0.5)) ** 2)) / 2) * 2;
    if (half > 0) r(color, cx - half, cy + y + drop, half * 2, 1);
  }
}

/** An island with its middle at x, y. On a withered one nothing grows any more. */
export function drawIsle(g, x, y, { a, b }, withered) {
  const r = brush(g), sand = withered ? WITHERED : paper, grass = withered ? [WITHERED[0], WITHERED[1], WITHERED[1], WITHERED[2]] : green;
  g.globalAlpha = withered ? 0.6 : 1;
  blob(r, x, y, a + 4, b + 3, SEA[1], 2);
  blob(r, x, y, a + 2, b + 1, withered ? SEA[2] : blue[1], 2);
  blob(r, x, y, a, b, wood[0], 3); blob(r, x, y, a, b, sand[0], 1); blob(r, x, y, a, b, sand[2]);
  blob(r, x, y - 1, a - 4, b - 2, grass[1]); blob(r, x, y - 2, a - 5, b - 3, grass[2]);
  for (let i = 0; i < a / 2; i++) {
    const u = ((i * 37) % 100) / 100 - 0.5, v = ((i * 61) % 100) / 100 - 0.5;
    if (u * u + v * v > 0.2) continue;
    const px = Math.round(x + u * (a - 6) * 1.8), py = Math.round(y - 2 + v * (b - 4) * 1.8);
    r(grass[3], px, py, 1, 2); r(grass[1], px + 1, py + 1, 1, 1);
  }
  g.globalAlpha = 1;
}

/** What is left of someone who has ended: a cut trunk with its rings. x is the middle, y the foot. */
export function drawStump(g, x, y, big, team) {
  const r = brush(g), a = big ? 11 : 7, b = big ? 4 : 3, h = big ? 11 : 7, top = y - h;
  g.globalAlpha = 0.85;
  for (const [dx, w] of [[-a - 3, 5], [a - 2, 5], [-2, 5]]) { r(INK, x + dx - 1, y - 2, w + 2, 5); r(WITHERED[1], x + dx, y - 1, w, 3); }
  blob(r, x, y - 1, a + 1, b + 1, INK); r(INK, x - a - 1, top, a * 2 + 2, h);
  blob(r, x, y - 1, a, b, WITHERED[1]); r(WITHERED[1], x - a, top, a * 2, h);
  r(WITHERED[2], x - a, top, 2, h); r(WITHERED[0], x + a - 3, top, 3, h); r(WITHERED[0], x - 2, top + b + 1, 1, h - b); r(WITHERED[0], x + 2, top + b + 2, 1, h - b - 2);
  blob(r, x, top, a + 1, b + 1, INK); blob(r, x, top, a, b, WITHERED[3]); blob(r, x, top, a - 2, b - 1, WITHERED[2]); blob(r, x, top, a - 4, b - 2, WITHERED[4]);
  // One dry leaf in the colour of its team.
  r(INK, x + a - 1, top - 4, 6, 5); r(team[1], x + a, top - 3, 4, 3); r(team[2], x + a, top - 3, 3, 1);
  g.globalAlpha = 1;
}

/** `upTo` is the share of the rope that is there already. */
export function drawRope(g, path, team, { ended = false, upTo = 1 } = {}) {
  const r = brush(g), end = Math.floor(path.length * upTo), ramp = ended ? WITHERED : team;
  g.globalAlpha = ended ? 0.45 : 1;
  const there = (i) => !ended || i % 14 < 9;
  for (let i = 0; i < end; i += 2) if (there(i)) r('#121a2e', path[i].x - 2, path[i].y + 4, 4, 2);
  for (let i = 0; i < end; i++) if (there(i)) r(INK, path[i].x - 2, path[i].y - 2, 5, 5);
  for (let i = 0; i < end; i++) if (there(i)) { const { x, y } = path[i]; r(ramp[i % 8 < 4 ? 2 : 3], x - 1, y - 1, 3, 2); r(ramp[1], x - 1, y + 1, 3, 1); }
  g.globalAlpha = 1;
}

/** A messenger on a rope. `far` runs from 0 to 1. */
export function drawDots(g, path, far, team, home) {
  const r = brush(g);
  [0, 1, 2].forEach((i) => {
    const at = Math.round((path.length - 1) * far) - i * 10;
    if (at < 0) return;
    const { x, y } = path[at], half = 3 - i;
    r(INK, x - half - 1, y - half - 2, half * 2 + 3, half * 2 + 3);
    r(home ? RAMP.gold[4] : team[4], x - half, y - half - 1, half * 2 + 1, half * 2 + 1);
    if (!i) r(home ? RAMP.gold[2] : team[2], x - 1, y + 1, 4, 1);
  });
}
