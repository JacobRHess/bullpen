// The mark of a hired team: a pennant on each main agent and on its name plate, and the way they come in together.
import { INK, RAMP } from './palette.js';

// By the project's `mark`. Not the colours of teams.js, which say who leads which chudlings.
const COLOURS = [RAMP.gold, RAMP.teal];
const FLAG = ['##...', '####.', '#####', '####.', '##...', '#....'];
export const BADGE = { w: FLAG[0].length, h: FLAG.length };
export const colourOf = (mark) => COLOURS[mark % COLOURS.length];

// The middle of the pennant, in art pixels from the feet. Low enough to leave the eyes free.
const CHEST = { s: { x: 7, y: 11 }, e: { x: -4, y: 12 }, w: { x: 4, y: 12 }, n: { x: 0, y: 21 } };

/** The rectangles of the pennant, outline first: [colour, x, y, w, h]. Its outline goes one pixel beyond BADGE. */
export function pennant(mark) {
  const ramp = colourOf(mark), cells = FLAG.flatMap((row, y) => [...row].flatMap((c, x) => (c === '#' ? [[x, y]] : [])));
  return [...cells.map(([x, y]) => [INK, x - 1, y - 1, 3, 3]), ...cells.map(([x, y]) => [ramp[y === 0 ? 4 : y < 4 ? 3 : 2], x, y, 1, 1])];
}

const drawn = new Map();
function picture(mark) {
  const key = mark % COLOURS.length;
  if (!drawn.has(key)) {
    const c = document.createElement('canvas'), g = c.getContext('2d');
    c.width = BADGE.w + 2;
    c.height = BADGE.h + 2;
    for (const [color, x, y, w, h] of pennant(mark)) { g.fillStyle = color; g.fillRect(x + 1, y + 1, w, h); }
    drawn.set(key, c);
  }
  return drawn.get(key);
}

/** On the chest, or on the back of someone who is seen from behind. x and footY are the middle and the feet. */
export function drawBadge(g, project, dir, x, footY) {
  const at = CHEST[dir], c = picture(project.mark);
  g.drawImage(c, Math.round(x + at.x - c.width / 2), Math.round(footY - at.y - c.height / 2));
}

/** The same flag on a name plate, at the resolution of the screen. */
export function drawFlag(out, project, x, y, tall) {
  const c = picture(project.mark), wide = Math.round((tall * c.width) / c.height);
  out.imageSmoothingEnabled = false;
  out.drawImage(c, x, y, wide, tall);
  return wide;
}

export const TOGETHER_MS = 12e3;
// These have no window that could still bring somebody in. While the team is opening, one that has not started is about to.
const NOBODY_COMES = ['at_door', 'not_started', 'failed', 'closed', 'stopped'];

/** Keeps those who arrive for one project outside until all that were started are there, or the first has waited long enough. */
export class Arrivals {
  constructor() { this.since = new Map(); }

  /** outside: worker id to project id of whoever stands at the door. Returns the groups that may come in, in the order of their parts. */
  admit(projects, outside, now) {
    const groups = [];
    for (const p of projects) {
      const place = (id) => p.parts.findIndex((x) => x.worker === id);
      const here = [...outside].filter(([, project]) => project === p.id).map(([id]) => id).sort((a, b) => place(a) - place(b));
      if (!here.length) { this.since.delete(p.id); continue; }
      if (!this.since.has(p.id)) this.since.set(p.id, now);
      const missing = p.parts.some((x) => !x.worker && (!NOBODY_COMES.includes(x.state) || (p.opening && x.state === 'not_started')));
      if (missing && now - this.since.get(p.id) < TOGETHER_MS) continue;
      this.since.delete(p.id);
      groups.push(here);
    }
    return groups;
  }
}
