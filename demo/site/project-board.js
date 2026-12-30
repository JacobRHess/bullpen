// The hired teams on the blackboard, above whatever else is being worked on.
import { RAMP } from './palette.js';
import { colourOf } from './project-badge.js';
import { agents, byNeed, calling, stateOf, tally } from './team-words.js';

const ROWS = 3, SQUARE = 3;

/**
 * Which lines a team gets when `room` lines are free under its title. `others` is true if one of them must be kept
 * for the other projects.
 */
export function linesFor(project, room, others) {
  const free = room - (others ? 1 : 0), all = Math.min(ROWS, Math.ceil(project.parts.length / 2));
  if (room < 1) return { goal: false, rows: 0, tally: false };
  if (free < 2 || (free < all && project.parts.length > free * 2)) return { goal: free > 1, rows: 0, tally: true };
  return { goal: free > all, rows: all, tally: false };
}

/** Writes the teams from `top` on. Returns how many lines under the first title it used. */
export function writeTeams(pen, projects, { left, right, top, line, title, scale, room, others }) {
  const y = (i) => top + line * (i + 0.5);
  const head = (p, at, size) => {
    pen.size(size);
    const wide = pen.text(agents(p.parts.length), right, at, colourOf(p.mark)[4], { right: true });
    pen.text(p.name, left, at, colourOf(p.mark)[3], { width: right - left - wide - line / 2 });
  };
  head(projects[0], top - title / 2, title);
  pen.size(line);
  if (projects.length > 1) {
    let used = 0;
    const say = (p) => { if (used < room) pen.text(tally(p.parts), left, y(used++), stateOf(byNeed(p.parts)[0]).color, { width: right - left }); };
    say(projects[0]);
    for (const p of projects.slice(1)) {
      if (used >= room) break;
      head(p, y(used++), line);
      say(p);
    }
    return used;
  }
  const [p] = projects, plan = linesFor(p, room, others);
  let used = 0;
  if (plan.goal) pen.text(p.goal, left, y(used++), RAMP.paper[2], { width: right - left });
  if (plan.tally) pen.text(tally(p.parts), left, y(used++), stateOf(byNeed(p.parts)[0]).color, { width: right - left });
  const parts = byNeed(p.parts), half = (right - left) / 2, side = SQUARE * scale;
  for (let i = 0; i < Math.min(parts.length, plan.rows * 2); i++) {
    const { short, color } = stateOf(parts[i]), x = left + (i % 2) * half, at = y(used + Math.floor(i / 2)), end = x + half - line / 2;
    pen.box(x, at - side / 2, side, side, color);
    // Half a state says nothing. If both do not fit, the role stands in the colour of the state.
    const { role } = parts[i], from = x + side + line * 0.35, gap = line * 0.4, both = pen.measure(role) + gap + pen.measure(short) <= end - from;
    const name = pen.text(both || !calling([parts[i]]).length ? role : `${role} !`, from, at, both ? RAMP.paper[4] : color, { width: end - from });
    if (both) pen.text(short, from + name + gap, at, color);
  }
  return used + plan.rows;
}
