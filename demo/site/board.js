import { RAMP, STATUS } from './palette.js';
import { writeTeams } from './project-board.js';
import { gpuWords } from './status.js';
import { writeUsage } from './usage.js';

// Writing on the wall. It is drawn at the resolution of the screen, over the pixel art, so that it stays sharp.
const TITLE = 11, LINE = 9.5, SMALLEST = 11, FOOT = 13;
const agents = (n) => `${n} ${n === 1 ? 'agent' : 'agents'}`;

/** `pen` has size(px), text(words, x, y, color, {right, width}) and box(x, y, w, h, color), all in screen pixels. `at` turns art pixels into those. */
export function writeBoard(pen, { board: { x, y, w, h } }, { topics, usage, projects = [] }, at, scale, dpr) {
  const left = at.x(x + 10), right = at.x(x + w - 10), bottom = at.y(y + h - 11 - FOOT);
  const title = Math.round(TITLE * scale), hired = new Set(projects.map((p) => p.name));
  let line = title, top = at.y(y + 6);
  pen.size(line);
  if (!projects.length) pen.text('Working on now', left, top + line / 2, RAMP.gold[4]);
  top += line * 1.05;
  line = Math.round(Math.max(LINE * scale, SMALLEST * dpr));
  pen.size(line);
  if (FOOT * scale >= line) writeUsage(pen, usage, left, right, at.y(y + h - 11 - FOOT / 2), line);
  const live = (topics ?? []).filter((t) => t.active && !(t.project && hired.has(t.name)));
  let room = Math.max(1, Math.floor((bottom - top) / line));
  if (projects.length) {
    const used = writeTeams(pen, projects, { left, right, top, line, title, scale, room, others: live.length > 0 });
    pen.size(line);
    top += used * line;
    room -= used;
    if (room < 1 || (topics && !live.length)) return;
  }
  const say = (words, i, color, extra) => pen.text(words, left, top + line * (i + 0.5), color, extra);
  if (!topics) { say("Can't read the projects right now", 0, STATUS.waiting, { width: right - left }); return; }
  if (!live.length) { say('Nothing right now', 0, RAMP.paper[2]); return; }
  if (room === 1 && live.length > 1) { say(projects.length ? `and ${live.length} more` : `${live.length} under way`, 0, projects.length ? RAMP.plastic[3] : RAMP.paper[4]); return; }
  const shown = live.length > room ? room - 1 : live.length;
  live.slice(0, shown).forEach((t, i) => {
    const count = pen.text(agents(t.active), right, top + line * (i + 0.5), STATUS.working, { right: true });
    say(t.name, i, t.project ? RAMP.paper[4] : RAMP.blue[4], { width: right - left - count - line / 2 });
  });
  if (live.length > shown) say(`and ${live.length - shown} more`, shown, RAMP.plastic[3]);
}

export function writeGpu(pen, { x, y, w, h }, state, at, scale) {
  const line = Math.round(9 * scale), [load, memory] = gpuWords(state), width = Math.round((w - 10) * scale);
  pen.size(line);
  pen.text(load, at.x(x + 6), at.y(y + 5) + line / 2, state.gpu ? RAMP.teal[4] : RAMP.metal[3], { width });
  if (memory) pen.text(memory, at.x(x + 6), at.y(y + h - 18) + line / 2, RAMP.blue[4], { width });
}
