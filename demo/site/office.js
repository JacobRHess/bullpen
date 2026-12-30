import { DEPARTMENTS, INK, RAMP, SHADOW, STATUS, nameFar } from './palette.js';
import { CHAR_H, CHAR_W, drawCharacter, lookFor } from './characters.js';
import { ITEMS, drawItem } from './furniture.js';
import { findRoute, isSeated, planOffice } from './layout.js';
import { drawBuilding, roomDecor, signRect } from './rooms.js';
import { drawBubble, drawLight } from './effects.js';
import { jobWords, portrait, screech, updatePanel } from './panel.js';
import { Swarm, carry, chudlingPicture, drawNest, isLoose, lift, toss, tumble } from './chudlings.js';
import { besideLead, crateAt, drawCrate, drawNote, noteAt, spotsAt } from './chudling-life.js';
import { writeBoard, writeGpu } from './board.js';
import { dealColours, dressed } from './teams.js';
import { topLead } from './family.js';
import { findsOf, handedIn, jobsOf, listFinds, openFinds } from './finds.js';
import { showClosed } from './closed.js';
import { allow, mayAct, openActing, post } from './post.js';
import { wanted } from './answer.js';
import { atRest, releaser } from './release.js';
import { isStale, lookOf, lostWords, statusText } from './status.js';
import { claimed } from './brain.js';
import { draftFor, hasDraft, mailFor, movedTo, offerFinds, openOffers, withMail } from './talk.js';
import { TalkBubbles } from './talk-bubbles.js';
import { FrontDesk, LABELS, closePanels } from './front-desk.js';
import { Memorizer } from './memorizer.js';
import { openGraphs } from './graphs.js';
import { openLocals } from './locals.js';
import { TableStrip } from './table.js';
import { openHistory } from './history.js';
import { Thoughts } from './thoughts.js';
import { offerPhone } from './phone.js';
import { Snack } from './snack.js';
import { MeetingSpot, inMeeting } from './meeting.js';
import { hang } from './strips.js';
import { Council } from './council.js';
import { FamilyMap } from './map.js';
import { Wall } from './wall.js';
import { cutTo, makeLens } from './lens.js';
import { make } from './dom.js';
import { Arrivals, drawBadge, drawFlag } from './project-badge.js';
import { hasTeams, lastTeams, updateTeams, watchTeams } from './team.js';
import { readable } from './manager.js';
import { Letters, MailAsks, lettersAt, mailKey, openMail } from './mail.js';

// Behind another window only the number in the title is seen, and that can wait.
const POLL_MS = 2000, HIDDEN_POLL_MS = 10e3, POLL_TIMEOUT_MS = 15e3;
const WALK_SPEED = 85, LONGEST_WALK_S = 7;
// People who set off together do so one after another.
const QUEUE_S = 0.25, LONGEST_QUEUE_S = 3;
// An office that has emptied is laid out afresh only once nobody has come, gone or walked for this long.
const TIDY_AFTER_MS = 15e3;
const DOUBLE_CLICK_MS = 400, DOUBLE_CLICK_PX = 8;
const FPS = { walking: 20, busy: 10, quiet: 4, still: 1 / 30 };
// A screen shows a frame a little early or late.
const EARLY_MS = 6;
const SERVICES = new Set([...DEPARTMENTS.models.kinds, ...DEPARTMENTS.images.kinds]);
const MIN_TEXT = 12, MAX_TEXT = 20;
// Name plates let someone who walks past show through.
const PASSING = 0.3;
const HEAD_TOP = 34;
const STALE = 0.5;
// How fast somebody moves in the office, in its own pixels a second, to be thrown and not dropped.
const THROWN = 250;
const LIFT_PX = 6, RELEASE_MS = 4000, RELEASE_TIMEOUT_MS = 40_000, NOTE_MS = 15e3;
const FIT_WASTE = 1.15;
const ZOOM_BAR = 60;
// From style.css: the list beside the office, and the share of a phone screen that the office gets.
const LIST_PX = 350, PHONE_PX = 800, PHONE_OFFICE = 0.42;

const canvas = document.getElementById('office'), out = readable(canvas.getContext('2d'));
const low = document.createElement('canvas'), g = low.getContext('2d');
const enlarge = makeLens();
const calm = matchMedia('(prefers-reduced-motion: reduce)');

let state = null, offline = false, closed = false, trouble = '', reason = '', selected = null, hovered = null, pointed = null;
let plan = null, decor = [], stirredAt = 0;
let dirty = true, frozenAt = null, shape = '';
const actors = new Map(), swarm = new Swarm(), arrivals = new Arrivals(), letters = new Letters();
const faults = new Map();
// `away` is set while the view has left "fit" only to show the selected person.
const camera = { mode: 'fit', room: null, scale: 1, x: 0, y: 0, away: false };

// Messages to a subagent go to its lead, so that is where they are shown to arrive.
function headOf(id) {
  const w = state?.workers.find((x) => x.id === id), a = w && actors.get(topLead(state.workers, w).id);
  return a && !a.leaving ? { x: a.x, y: a.y - (a.z || 0) - HEAD_TOP - 6 - (atSeat(a) && !isService(a.w) ? tuck() : 0) } : null;
}
const deskLetters = lettersAt(() => state, withMail, mailFor), mailAsks = new MailAsks(document.getElementById('need'));
// Your words show over everybody who gets them, an answer over the one who gave it.
const talkBubbles = new TalkBubbles({
  spots: (id, who) => { const c = who === 'you' && swarm.all.get(id), head = headOf(id); return [...(c && !c.inside ? [{ x: c.x, y: c.y - (c.z || 0) - 24 }] : []), ...(head ? [head] : [])]; },
  redraw: () => { dirty = true; },
  ...deskLetters,
});
addEventListener('bullpen-mail', () => { dirty = true; if (state) refreshPanel(); });
addEventListener('bullpen-show', (e) => { if (state?.workers.some((w) => w.id === e.detail.id)) { select(e.detail.id, true); if (e.detail.finds) openOffers(); } });
const frontDesk = new FrontDesk({ at: () => plan.hall.manager, head: headOf, token: claimed, redraw: () => { dirty = true; } });
const meet = new MeetingSpot({ hall: () => plan.hall, workers: () => state?.workers ?? [], token: claimed, open: () => visit('meeting'), redraw: () => { dirty = true; if (plan) callToTable(); } });
const snack = new Snack({
  at: () => ({ x: plan.hall.yard.x + 62, y: plan.hall.yard.y + 100 }),
  // Nobody who works leaves a desk for it: only idle workers, and chudlings that run about the hall anyway.
  guests: () => [
    ...[...actors.values()].filter((a) => !a.leaving && !a.inside && !isLoose(a) && !(a.daze > 0) && !isService(a.w) && !isStale(a.w) && lookOf(a.w, clock()) === 'idle' && !meet.place(a.w.id) && a.w.id !== selected && (snack.place(a.w.id) || (atSeat(a) && !frontDesk.look(a.w.id, headOf(a.w.id))))).map((a) => ({ id: a.w.id, x: a.x, y: a.y, still: !a.path.length })),
    ...swarm.free().filter((c) => !homeOf(c.w)).map((c) => ({ id: c.w.id, x: c.x, y: c.y, still: !c.path.length })),
  ],
  called(runners) {
    callToTable();
    for (const { id } of runners) {
      const c = swarm.all.get(id), spot = snack.place(id);
      if (c) swarm.go(c, [...through(c, spot).slice(0, -1), spot]);
    }
  },
  felt(id, left, kind) { const c = swarm.all.get(id); if (c) c.mood = { kind, left }; },
});
// Everybody's own place is their desk, except during a meeting or at the doughnut.
const awayAt = (id) => meet.place(id) ?? snack.place(id);
const placeOf = (id) => awayAt(id) ?? plan.seats[id];

// A fault in one drawing must not stop the others, and must not go unseen either.
function report(where, error) {
  const message = `${where}: ${error.message}`;
  if (!faults.has(message)) console.error(where, error);
  faults.set(message, performance.now());
  dirty = true;
}

function attempt(where, job) {
  try { return job(); } catch (error) { report(where, error); return undefined; }
}

const thoughts = new Thoughts(() => { dirty = true; });
document.getElementById('zoom').append(thoughts.button());
// The family map lies over the office, which goes on underneath without being drawn.
const map = new FamilyMap(canvas.parentElement, {
  onPick: (id) => select(id === selected ? null : id, false),
  onToggle: () => { hovered = null; dirty = true; },
  live: () => ({ now: clock(), offline }),
  report,
});
const wall = new Wall(canvas.parentElement, {
  portrait, news: mailFor, draft: draftFor,
  onPick: (id) => select(id === selected ? null : id, false),
  onToggle: () => { hovered = null; dirty = true; },
});
const covered = () => map.isOpen || wall.isOpen;
document.getElementById('wall-key').addEventListener('click', () => { if (wall.isOpen) { wall.close(); return; } if (map.isOpen) map.close(); wall.open(); });
const mapKey = (title, id) => {
  const b = make('button', 'key', 'Map');
  b.title = title;
  b.addEventListener('click', () => { wall.close(); map.open(id()); });
  return b;
};
document.getElementById('zoom').append(mapKey('Show who works for whom, for the whole office', () => null), mailKey());
document.querySelector('#brain .menu .file').before(mapKey('Show it and its chudlings on a map', () => selected));

// What a worker shows --------------------------------------------------------

const clock = () => (offline && state ? state.at : Date.now());

const SEATED = {
  working: { dir: 'n', pose: 'type', beat: 6 },
  holding: { dir: 'n', pose: 'sit', beat: 0.5 },
  waiting: { dir: 's', pose: 'raise', beat: 3 },
  done: { dir: 's', pose: 'sit', beat: 0.8 },
  idle: { dir: 's', pose: 'lean', beat: 0.5 },
  asleep: { dir: 'n', pose: 'asleep', beat: 0.5 },
  open: { dir: 'n', pose: 'sit', beat: 0 },
};
const isService = (w) => SERVICES.has(w.kind);

// People ---------------------------------------------------------------------

const roomHolding = (p, at) => p.rooms.find((r) => at.x >= r.x && at.x < r.x + r.w && at.y >= r.y && at.y < r.y + r.h);

function sendTo(a, goal) {
  a.goal = goal;
  const path = attempt('Finding a way through the office', () => findRoute(plan, { x: a.x, y: a.y }, goal));
  if (!path?.length || calm.matches) {
    a.path = [];
    a.wait = 0;
    a.x = goal.x; a.y = goal.y;
    return;
  }
  let length = 0, at = a;
  for (const p of path) { length += Math.hypot(p.x - at.x, p.y - at.y); at = p; }
  a.path = path;
  a.speed = Math.max(WALK_SPEED, length / LONGEST_WALK_S) * (0.88 + (a.look.seed % 25) / 100);
}

const queued = (n) => Math.min(LONGEST_QUEUE_S, n * QUEUE_S);
// Someone on their way in is not seen until it is their turn.
const unseen = (a) => a.inside || (a.wait > 0 && !a.leaving);

const memorizer = new Memorizer({
  sendTo: (a, point) => sendTo(a, point ?? placeOf(a.w.id)),
  out(a) {
    stirredAt = performance.now();
    throwOff(a, between(-50, 50), 90);
  },
  changed: () => { dirty = true; },
  meets: inMeeting,
  screech,
});

const talkStrip = new TableStrip(() => openLocals({ table: true }));
const council = new Council({ changed: () => { dirty = true; }, calm: () => calm.matches });

// Everybody still walking out keeps their desk until they are gone, so the building never
// reshapes under someone's feet because of a departure.
function sync(workers) {
  nameFar(workers);
  for (const { worker: id, closed } of state.memories) {
    if (!closed || !actors.has(id) || workers.some((w) => w.id === id)) continue;
    memorizer.bury(actors.get(id));
    actors.delete(id);
  }
  dealColours(workers);
  attempt('Updating the family map', () => map.observe(workers, state.crew ?? []));
  const staff = workers.filter(isSeated), present = new Set(staff.map((w) => w.id));
  const leaving = [...actors.values()].filter((a) => !present.has(a.w.id));
  const before = plan, opening = !plan;
  const arriving = staff.filter((w) => !actors.has(w.id)), freshLeavers = leaving.filter((a) => !a.leaving);
  if (arriving.length || freshLeavers.length) stirredAt = performance.now();
  const tidy = !leaving.length && performance.now() - stirredAt > TIDY_AFTER_MS;
  plan = planOffice([...staff, ...leaving.map((a) => a.w)], before, { tidy });
  const changed = plan !== before;
  decor = roomDecor(plan);

  if (changed && before) {
    for (const a of actors.values()) {
      const seat = placeOf(a.w.id);
      if (isLoose(a) || a.daze > 0) { a.goal = seat; continue; }
      const old = roomHolding(before, a), now = old && plan.rooms.find((r) => r.id === old.id);
      if (now) { a.x += now.anchor.x - old.anchor.x; a.y += now.anchor.y - old.anchor.y; }
      if (!a.path.length && a.x === seat.x && a.y === seat.y) { a.goal = seat; continue; }
      sendTo(a, a.leaving ? plan.entrance : seat);
    }
  }
  for (const w of staff) {
    const seat = placeOf(w.id);
    let a = actors.get(w.id);
    if (a) {
      a.w = w;
      if (a.leaving) { a.leaving = false; a.wait = 0; sendTo(a, seat); }
      continue;
    }
    const start = opening ? seat : plan.entrance;
    a = { w, look: dressed(w.id), x: start.x, y: start.y, dir: 's', path: [], goal: seat, walked: 0, leaving: false, wait: opening ? 0 : queued(arriving.indexOf(w)) };
    actors.set(w.id, a);
    if (!opening) sendTo(a, seat);
    if (w.project && a.path.length) a.wait = Infinity;
  }
  callToTable();
  comeTogether();
  freshLeavers.forEach((a, n) => {
    a.leaving = true;
    a.held = a.flying = a.inside = false;
    a.z = 0;
    a.wait = queued(n);
    sendTo(a, plan.entrance);
  });
  swarm.sync(workers.filter((w) => !isSeated(w)), {
    yard: plan.hall.yard, bounds: bounds(), nest: mouth(), ways, first: opening, still: calm.matches, moved: changed, reports: handedIn(state.crew),
    colourOf: (w) => dressed(topLead(workers, w).id).accent,
  });
  council.sync(plan.hall.council, state.topics ?? [], state.council);
  talkStrip.sync(state.table, mayAct());
  memorizer.sync(plan.hall.memorizer, state.memories, [...actors.values()], opening);
  if (hovered && !workers.some((w) => w.id === hovered)) hovered = null;
  if (camera.mode === 'room' && !plan.rooms.some((r) => r.id === camera.room)) camera.mode = 'fit';
}

// To the table when a meeting begins, and back when it is over.
function callToTable() {
  swarm.keepOffFrom(meet.floor);
  for (const a of actors.values()) {
    if (a.leaving || isLoose(a) || a.daze > 0) continue;
    const to = placeOf(a.w.id);
    if (to && (a.goal.x !== to.x || a.goal.y !== to.y)) { a.wait = 0; sendTo(a, to); }
  }
}

// The main agents of one project come in as one line, in step.
function comeTogether() {
  const outside = new Map([...actors].filter(([, a]) => a.wait === Infinity));
  for (const group of arrivals.admit(state.projects ?? [], new Map([...outside].map(([id, a]) => [id, a.w.project?.id])), performance.now())) {
    const line = group.map((id) => outside.get(id)), speed = Math.max(...line.map((a) => a.speed));
    line.forEach((a, n) => { a.wait = queued(n + 1); a.speed = speed; outside.delete(a.w.id); });
  }
  // The mark is still on them, but their project is over.
  for (const a of outside.values()) if (!(state.projects ?? []).some((p) => p.id === a.w.project?.id)) a.wait = 0;
}

// Where chudlings run --------------------------------------------------------

const between = (a, b) => a + Math.random() * (b - a);
const bounds = () => ({ x0: 14, x1: plan.w - 14, y0: 40, y1: plan.h - 6 });
const mouth = () => ({ x: plan.hall.nest.x, y: plan.hall.nest.y + 6 });
const inYard = () => { const { x, y, w, h } = plan.hall.yard; return { x: between(x + 16, x + w - 16), y: between(y + 22, y + h - 4) }; };
const beside = (seat) => ({ x: seat.x + between(-30, 30), y: seat.label.y + seat.label.h + 5 });

// Their way through a list of places. They do not all run in the same line.
function through(...places) {
  return places.slice(1).flatMap((to, i) => findRoute(plan, places[i], to).slice(1)).map((p) => ({ x: p.x + between(-4, 4), y: p.y + between(-4, 4) }));
}

const leadSeat = (w) => plan.seats[topLead([...state.workers, w], w).id];

// A released helper stays at the desk of the lead it joined. The others gather in the hall.
const ROWS_RUN = 2;
const homeOf = (w) => w.helps && plan.seats[w.helps];
const restAt = (w) => { const seat = homeOf(w); return seat ? { x: seat.x, y: seat.label.y + seat.label.h + 7 } : inYard(); };

const ways = {
  home: (w) => { const seat = homeOf(w); return seat ? spotsAt(seat) : null; },
  leadAt(w) {
    const id = topLead([...state.workers, w], w).id, seat = plan.seats[id];
    return seat ? { id, x: seat.x, y: seat.y - 26 } : null;
  },
  toLead(c) {
    const seat = leadSeat(c.w);
    if (!seat) return [];
    const at = besideLead(seat, Math.floor(c.phase));
    return [...through(c, at).slice(0, -1), at];
  },
  routeOut(w) {
    const seat = leadSeat(w);
    if (!homeOf(w)) return through(mouth(), ...(seat ? [beside(seat)] : []), restAt(w));
    // A helper races around the office before it attaches itself to its agent.
    const rows = [...plan.rows].sort(() => Math.random() - 0.5).slice(0, ROWS_RUN);
    const run = rows.flatMap((r, i) => [r.x1, r.x2].sort((a, b) => (i % 2 ? b - a : a - b)).map((x) => ({ x, y: r.y })));
    return through(mouth(), inYard(), ...run, beside(homeOf(w)), restAt(w));
  },
  routeBack: (c) => through(c, restAt(c.w)),
  toward: (c, boss) => through(c, boss),
  // Somewhere to be: mostly their lead's desk, otherwise the blackboard, the racks or a row of desks.
  errand(c) {
    const { board } = plan.hall, racks = Object.values(plan.seats).filter((s) => s.item !== 'desk'), pick = Math.random(), seat = leadSeat(c.w);
    // It only stretches its legs: the desk it helps at is where one looks for it.
    if (homeOf(c.w)) return through(c, beside(seat), restAt(c.w));
    const row = plan.rows[Math.floor(Math.random() * plan.rows.length)];
    const to = pick < 0.4 && seat ? beside(seat)
      : pick < 0.6 ? { x: between(board.x + 10, board.x + board.w - 10), y: between(plan.hall.wallH + 24, plan.hall.yard.y) }
      : pick < 0.72 && racks.length ? beside(racks[Math.floor(Math.random() * racks.length)])
      : { x: between(row.x1, row.x2), y: row.y };
    return through(c, to, restAt(c.w));
  },
};

// Past every row of desks: the upper rooms from left to right, then the lower ones back again.
function lap() {
  const rows = plan.rooms.map((r) => r.id).sort((a, b) => order(a) - order(b)).flatMap((id) => plan.rows.filter((r) => r.room === id));
  const ends = rows.flatMap((r, i) => (i % 2 ? [{ x: r.x2, y: r.y }, { x: r.x1, y: r.y }] : [{ x: r.x1, y: r.y }, { x: r.x2, y: r.y }]));
  return through(inYard(), ...ends, inYard());
}
function order(id) {
  const r = plan.rooms.find((x) => x.id === id);
  return r.y ? plan.w * 2 - r.x : r.x;
}

function walk(a, dt) {
  let left = a.speed * dt;
  while (left > 0 && a.path.length) {
    const to = a.path[0], dx = to.x - a.x, dy = to.y - a.y, far = Math.hypot(dx, dy);
    if (far > 0.01) a.dir = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 'e' : 'w') : dy > 0 ? 's' : 'n';
    const go = Math.min(left, far);
    if (go === far) { a.x = to.x; a.y = to.y; a.path.shift(); } else { a.x += (dx / far) * go; a.y += (dy / far) * go; }
    a.walked += go;
    left -= go;
  }
}

addEventListener('bullpen-crew', () => { swarm.gate = Math.max(swarm.gate, 4); dirty = true; });

function movePeople(dt) {
  let gone = false;
  for (const [id, a] of actors) {
    if (tumble(a, dt, bounds(), () => sendTo(a, a.leaving ? plan.entrance : placeOf(id)))) { stirredAt = performance.now(); continue; }
    if (a.path.length) {
      stirredAt = performance.now();
      if (a.wait > 0) a.wait -= dt; else walk(a, dt);
    }
    if (a.leaving && !a.path.length) { actors.delete(id); gone = true; }
  }
  memorizer.step(actors.values());
  if (!calm.matches) snack.step(dt);
  if (gone) sync(state.workers);
  swarm.step(dt, performance.now() / 1000, new Set([selected, hovered]));
}

// Camera ---------------------------------------------------------------------
// camera.x and camera.y are the world point in the middle of the view. A strip below the building is
// left free for the zoom buttons.

// The size of the view while no brain is open. Opening one must not zoom the office.
const full = { w: 0, h: 0 };
const reading = () => document.body.classList.contains('thinking');
const ratio = () => window.devicePixelRatio || 1;
const maxScale = () => Math.max(6, Math.round(5 * ratio()));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// Whole numbers keep the pixels square. The exceptions are a view that would not fit at 1, and one
// where rounding down would leave much of the window empty and the people too small to see.
function scaleFor(w, h) {
  const margin = 12 * ratio(), s = Math.min((full.w - margin) / w, (full.h - margin - ZOOM_BAR * ratio()) / h, maxScale());
  return s < 1 || s / Math.floor(s) > FIT_WASTE ? s : Math.floor(s);
}

function aim() {
  const fit = scaleFor(plan.w, plan.h);
  if (camera.mode === 'free' && camera.scale <= fit && !reading()) camera.mode = 'fit';
  if (camera.mode === 'fit') Object.assign(camera, { scale: fit, x: plan.w / 2, y: plan.h / 2 });
  if (camera.mode === 'room') {
    const r = plan.rooms.find((x) => x.id === camera.room);
    Object.assign(camera, { scale: Math.max(fit, scaleFor(r.w, r.h)), x: r.x + r.w / 2, y: r.y + r.h / 2 });
  }
  const halfW = canvas.width / camera.scale / 2, halfH = canvas.height / camera.scale / 2;
  const tall = plan.h + (ZOOM_BAR * ratio()) / camera.scale;
  // Beside an open brain the building stays where it is.
  const beside = reading() ? Math.max(0, (full.w / camera.scale - plan.w) / 2) : 0;
  if (plan.w > halfW * 2) camera.x = clamp(camera.x, halfW - beside, plan.w - halfW + beside);
  else camera.x = reading() ? clamp(camera.x, plan.w - halfW, halfW) : plan.w / 2;
  camera.y = tall <= halfH * 2 ? tall / 2 : clamp(camera.y, halfH, tall - halfH);
}

const corner = () => ({
  x: Math.round(camera.x - canvas.width / camera.scale / 2),
  y: Math.round(camera.y - canvas.height / camera.scale / 2),
});

function toWorld(e) {
  const box = canvas.getBoundingClientRect(), from = corner();
  return {
    x: from.x + ((e.clientX - box.left) / box.width) * canvas.width / camera.scale,
    y: from.y + ((e.clientY - box.top) / box.height) * canvas.height / camera.scale,
  };
}

function zoom(steps, at = { x: camera.x, y: camera.y }) {
  if (!plan || !steps) return;
  const s = steps > 0 ? Math.floor(camera.scale) + steps : Math.ceil(camera.scale) + steps;
  const scale = clamp(s, scaleFor(plan.w, plan.h), maxScale());
  if (scale === camera.scale) return;
  const k = camera.scale / scale;
  Object.assign(camera, { mode: 'free', away: false, scale, x: at.x + (camera.x - at.x) * k, y: at.y + (camera.y - at.y) * k });
  aim();
  dirty = true;
}

function frameRoom(id) {
  if (!plan) return;
  const again = camera.mode === 'room' && camera.room === id;
  Object.assign(camera, { mode: again ? 'fit' : 'room', room: id, away: false });
  aim();
  dirty = true;
}

// Moves the view only if the person is out of sight, and only as far as needed.
function showWorker(id) {
  const seat = plan.seats[id], c = swarm.all.get(id);
  if (!seat && !c) return;
  const box = seat ? { x: seat.label.x - 8, y: seat.itemY - 90, w: seat.label.w + 16, h: seat.label.y + seat.label.h + 100 - seat.itemY } : { x: c.x - 60, y: c.y - 40, w: 120, h: 80 };
  const scale = camera.scale < ratio() * 0.7 ? Math.max(1, Math.round(ratio())) : camera.scale, w = canvas.width / scale, h = canvas.height / scale;
  const from = { x: camera.x - w / 2, y: camera.y - h / 2 }, bring = (at, size, start, space) => (size > space ? at + (size - space) / 2 : clamp(start, at + size - space, at));
  const x = bring(box.x, box.w, from.x, w), y = bring(box.y, box.h, from.y, h);
  if (scale === camera.scale && x === from.x && y === from.y) return;
  Object.assign(camera, { away: camera.away || camera.mode === 'fit', mode: 'free', scale, x: x + w / 2, y: y + h / 2 });
  aim();
}

function resize() {
  const box = canvas.parentElement, w = Math.round(box.clientWidth * ratio()), h = Math.round(box.clientHeight * ratio());
  if (!w || !h || (canvas.width === w && canvas.height === h)) return;
  const open = reading(), wide = innerWidth > PHONE_PX, left = camera.x - canvas.width / camera.scale / 2, top = camera.y - canvas.height / camera.scale / 2;
  if (!open) Object.assign(full, { w, h });
  else if (!full.w || shape !== `${innerWidth}x${innerHeight}`) Object.assign(full, wide ? { w: Math.round((innerWidth - LIST_PX) * ratio()), h } : { w, h: Math.round(innerHeight * PHONE_OFFICE * ratio()) });
  shape = `${innerWidth}x${innerHeight}`;
  canvas.width = w;
  canvas.height = h;
  if (plan && open) {
    if (camera.mode === 'fit') Object.assign(camera, { mode: 'free', away: true });
    if (camera.mode === 'free') Object.assign(camera, { x: left + w / camera.scale / 2, y: top + h / camera.scale / 2 });
    aim();
    showWorker(selected);
  }
  dirty = true;
}

// Drawing --------------------------------------------------------------------

// Someone who holds has nothing running on the screen, only the window they work in.
const screenOf = (look) => (look === 'holding' ? 'open' : look);

const loadNow = () => (state.gpu ? state.gpu.util / 100 : null);

function drawSeat({ w, leaving }, seat, t) {
  const { accent } = DEPARTMENTS[seat.room];
  const on = !leaving && !isStale(w) && (w.state === 'working' || w.state === 'waiting' || w.state === 'open');
  drawItem(g, seat.item, seat.itemX, seat.itemY, { t: isStale(w) || (isService(w) && w.state !== 'working') ? 0 : t, load: loadNow(), accent, seed: w.id, screen: leaving || isStale(w) ? 'empty' : screenOf(lookOf(w, clock())), on });
}

// Seated people are pulled in towards the desk; a sleeper leans on it.
const tuck = (look) => 8 + (look === 'asleep' ? 9 : 0);

// Seen from behind, the chair sits low enough to leave the head and shoulders in view. Its feet
// go under the name plate.
function drawChair(seat, dir, accent) {
  const y = seat.y - tuck();
  if (dir === 's') drawItem(g, 'chair', seat.x, y + 1, { accent, dir, part: 'back' });
  drawItem(g, 'chair', seat.x, y + 11, { accent, dir });
}

function drawPerson(a, seat, t) {
  const who = { kind: a.w.kind, look: a.look };
  if (isLoose(a) || a.daze > 0) {
    const up = Math.round(a.z || 0);
    if (up) { g.fillStyle = SHADOW; g.fillRect(Math.round(a.x) - 12, Math.round(a.y) - 2, 24, 4); }
    drawCharacter(g, { ...who, dir: 's', pose: a.daze > 0 ? 'stand' : 'walk', frame: Math.floor(t * 14) % 4 }, a.x, a.y - up);
    if (a.daze > 0) drawStars(a, t);
    return;
  }
  if (a.path.length || a.leaving) {
    drawCharacter(g, { ...who, dir: a.dir, pose: a.wait > 0 ? 'stand' : 'walk', frame: Math.floor(a.walked / 7) % 4 }, a.x, a.y);
    if (a.w.project) drawBadge(g, a.w.project, a.dir, a.x, a.y);
    return;
  }
  const table = awayAt(a.w.id);
  if (table) {
    drawCharacter(g, { ...who, dir: table.dir, pose: 'stand', frame: 0 }, a.x, a.y);
    return;
  }
  const heard = frontDesk.look(a.w.id, headOf(a.w.id));
  if (heard) {
    drawCharacter(g, { ...who, dir: heard.dir, pose: 'stand', frame: 0 }, a.x, a.y - tuck() - heard.lift);
    return;
  }
  const look = lookOf(a.w, clock());
  if (isService(a.w)) {
    drawCharacter(g, { ...who, dir: a.w.state === 'working' ? seat.dir : 's', pose: 'stand', frame: 0 }, a.x, a.y);
    return;
  }
  const { dir, pose, beat } = SEATED[look];
  const frame = Math.floor(t * beat + (a.look.seed % 16) / 8) % 2;
  if (dir === 's') drawChair(seat, 's', a.look.accent);
  drawCharacter(g, { ...who, dir, pose, frame }, a.x, a.y - tuck(look));
  if (a.w.project && look !== 'asleep') drawBadge(g, a.w.project, dir, a.x, a.y - tuck(look));
  if (dir === 'n') drawChair(seat, 'n', a.look.accent);
}

const stands = (a) => !a.path.length && !a.leaving && !isLoose(a) && !(a.daze > 0);
const atSeat = (a) => stands(a) && !awayAt(a.w.id);
const atTable = (id) => { const a = actors.get(id); return a && stands(a) && meet.place(id) ? { x: a.x, y: a.y - HEAD_TOP - 8 } : null; };

// Going round the head of someone who has just landed.
function drawStars(a, t) {
  for (let i = 0; i < 3; i++) {
    const turn = t * 6 + i * 2.1, x = Math.round(a.x + Math.cos(turn) * 15), y = Math.round(a.y - HEAD_TOP - 5 + Math.sin(turn) * 4);
    g.fillStyle = INK; g.fillRect(x - 1, y - 1, 5, 5);
    g.fillStyle = RAMP.gold[3]; g.fillRect(x, y, 3, 3);
  }
}

// Corner marks around the desk, person and name plate of whoever is selected.
function drawCorners(seat) {
  const { w, h } = ITEMS[seat.item], { label } = seat;
  const x0 = Math.min(seat.itemX - w / 2, label.x) - 5, x1 = Math.max(seat.itemX + w / 2, label.x + label.w) + 5;
  const y0 = seat.itemY - h - 5, y1 = label.y + label.h + 5;
  for (const [color, grow] of [[INK, 1], [RAMP.paper[4], 0]]) {
    g.fillStyle = color;
    for (const x of [x0, x1 - 10]) for (const y of [y0, y1 - 2]) g.fillRect(x - grow, y - grow, 10 + grow * 2, 2 + grow * 2);
    for (const x of [x0, x1 - 2]) for (const y of [y0, y1 - 10]) g.fillRect(x - grow, y - grow, 2 + grow * 2, 10 + grow * 2);
  }
}

function drawMarks(a, t) {
  if (unseen(a)) return;
  const seat = plan.seats[a.w.id], here = atSeat(a), sits = here && !isService(a.w);
  const top = Math.round(a.y - (a.z || 0)) - HEAD_TOP - (sits ? tuck() : 0), x = Math.round(a.x);
  if (here && !isStale(a.w)) {
    const look = lookOf(a.w, clock());
    if (look === 'done' || (look === 'waiting' && !thoughts.shows(a.w.id))) drawBubble(g, look, x + 25, top + 6, t);
    if (look === 'asleep') drawBubble(g, look, seat.itemX + 25, seat.itemY - ITEMS[seat.item].h + 8, t);
  }
  if (stands(a)) snack.drawOver(g, a.w.id, x, top, 22, t);
  if (a.w.id !== selected && a.w.id !== hovered) return;
  if (a.w.id === selected && here) drawCorners(seat);
  drawPointer(x, top - 12 - (Math.floor(t * 3) % 2));
}

function drawPointer(x, y) {
  g.fillStyle = INK;
  g.fillRect(x - 6, y - 1, 12, 5); g.fillRect(x - 4, y + 3, 8, 3); g.fillRect(x - 2, y + 5, 4, 3);
  g.fillStyle = RAMP.paper[4];
  g.fillRect(x - 5, y, 10, 3); g.fillRect(x - 3, y + 3, 6, 2); g.fillRect(x - 1, y + 5, 2, 2);
}

function drawWorld(t) {
  const from = corner(), right = from.x + low.width, bottom = from.y + low.height;
  const seen = (x, y, w, h) => x + w / 2 + 40 > from.x && x - w / 2 - 40 < right && y + 20 > from.y && y - h - 40 < bottom;
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.globalAlpha = 1;
  g.globalCompositeOperation = 'source-over';
  g.imageSmoothingEnabled = false;
  g.fillStyle = INK;
  g.fillRect(0, 0, low.width, low.height);
  g.translate(-from.x, -from.y);
  attempt('Drawing the building', () => drawBuilding(g, plan));

  const things = [];
  const add = (depth, where, job) => things.push({ depth, where, job });
  for (const d of decor) {
    const { w, h } = ITEMS[d.name];
    if (seen(d.x, d.y, w, h)) add(d.name === 'rug' || ITEMS[d.name].flat ? -1 : d.y, `Drawing ${d.name}`, () => drawItem(g, d.name, d.x, d.y, { ...d.opts, t, gpu: state.gpu, load: loadNow() }));
  }
  const { nest } = plan.hall;
  if (seen(nest.x, nest.y, 92, 44)) add(nest.y, 'Drawing the nest', () => drawNest(g, nest.x, nest.y, swarm.gate, t));
  add(-1, 'Drawing the rug of the meeting', () => meet.drawFloor(g, pointed === 'meeting'));
  add(meet.at.y + 7, 'Drawing the meeting table', () => meet.drawTable(g));
  const { x: snackX, y: snackY } = snack.at();
  if (seen(snackX, snackY, 40, 30)) add(snackY, 'Drawing the doughnut', () => snack.drawTable(g));
  const front = plan.hall.manager;
  if (seen(front.x + front.w / 2, front.y + front.h, front.w, front.h)) add(front.y + 58, 'Drawing the manager', () => frontDesk.draw(g));
  const filer = plan.hall.memorizer;
  if (seen(filer.x + filer.w / 2, filer.y + filer.h, filer.w, 80)) add(filer.y + filer.h - 3, 'Drawing the Memorizer', () => memorizer.draw(g, t, Boolean(drag?.moved && grab && !memorizer.why(grab.who.w) && memorizer.over(grab))));
  const chamber = plan.hall.council;
  if (seen(chamber.x + chamber.w / 2, chamber.y + chamber.h, chamber.w, chamber.h)) add(chamber.y + chamber.h - 8, 'Drawing the council', () => council.draw(g, t));
  for (const c of swarm.all.values()) if (seen(c.x, c.y, 24, 24)) add(swarm.depth(c), 'Drawing a chudling', () => { swarm.draw(g, c, t); if (snack.place(c.w.id)) snack.drawOver(g, c.w.id, Math.round(c.x), Math.round(c.y) - 22, 15, t); });
  for (const a of actors.values()) attempt('Drawing someone', () => {
    const seat = plan.seats[a.w.id], { w, h } = ITEMS[seat.item];
    if (seen(seat.itemX, seat.itemY, w, h)) add(seat.itemY, `Drawing ${seat.item}`, () => drawSeat(a, seat, t));
    const found = seat.item === 'desk' && findsOf(a.w.id);
    if (found && seen(seat.itemX, seat.itemY, w, h)) add(seat.itemY + 0.2, 'Drawing a count', () => drawNote(g, seat, found, swarm.papers.landed.get(a.w.id) ?? 0));
    const jobs = seat.item === 'desk' && jobsOf(a.w.id);
    if (jobs && seen(seat.itemX, seat.itemY, w, h)) add(seat.itemY + 0.2, 'Drawing finished jobs', () => drawCrate(g, seat, jobs, swarm.papers.landed.get(a.w.id) ?? 0));
    const away = !atSeat(a);
    if (away && !isService(a.w) && seen(seat.x, seat.y, 30, 30)) add(seat.y, 'Drawing a chair', () => drawChair(seat, 'n', a.look.accent));
    if (!unseen(a) && seen(a.x, a.y, CHAR_W, CHAR_H)) add(isLoose(a) ? Infinity : a.y, `Drawing a ${a.w.kind} worker`, () => {
      g.globalAlpha = isStale(a.w) ? STALE : 1;
      drawPerson(a, seat, isStale(a.w) ? 0 : t);
      g.globalAlpha = 1;
    });
  });
  things.sort((a, b) => (a.depth === b.depth ? 0 : a.depth - b.depth));
  for (const { where, job } of things) attempt(where, job);

  const now = new Date();
  attempt('Drawing papers', () => swarm.papers.draw(g));
  attempt('Drawing the light', () => drawLight(g, plan, state.workers, t, now.getHours() + now.getMinutes() / 60));
  attempt('Lighting the council', () => council.glow(g, now.getHours() + now.getMinutes() / 60));
  for (const a of actors.values()) if (seen(a.x, a.y, CHAR_W, CHAR_H)) attempt('Drawing a bubble', () => drawMarks(a, t));
  attempt('Drawing the messages', () => {
    for (const a of actors.values()) { const at = headOf(a.w.id), heard = at && frontDesk.look(a.w.id, at); if (heard) frontDesk.drawLook(g, a.x, at.y, heard); }
    meet.drawWaiting(g, atTable, t);
    frontDesk.drawMessages(g);
    letters.draw(g, headOf, performance.now(), calm.matches);
  });
  for (const c of swarm.all.values()) if (!c.leaving && !c.inside) attempt('Drawing a bubble', () => {
    const x = Math.round(c.x), y = Math.round(c.y - (c.z || 0));
    if (c.w.state === 'waiting' && !isStale(c.w)) drawBubble(g, 'waiting', x + 15, y - 14, t);
    if (c.w.id === selected || c.w.id === hovered) drawPointer(x, y - (c.w.state === 'waiting' ? 50 : 32) - (Math.floor(t * 3) % 2));
  });
}

// Text is drawn at screen resolution so it stays sharp and readable.
const fitted = new Map();
let fontNow = '';
function setFont(size) {
  const font = `${size}px VT323, monospace`;
  if (font !== fontNow) { out.font = font; fontNow = font; }
}

function shorten(text, size, width) {
  const key = `${size}|${width}|${text}`;
  if (fitted.has(key)) return fitted.get(key);
  const s = cutTo(text, width, (words) => out.measureText(words).width);
  if (fitted.size > 3000) fitted.clear();
  fitted.set(key, s);
  return s;
}

// Whoever can be seen, with a place for a bubble over the head.
function drawThoughts(from, dpr) {
  const people = [
    ...[...actors.values()].filter((a) => !a.leaving && !unseen(a) && !meet.place(a.w.id) && !talkBubbles.shown.has(a.w.id)).map((a) => ({ w: a.w, x: a.x, top: a.y - (a.z || 0) - HEAD_TOP - (atSeat(a) && !isService(a.w) ? tuck() : 0), low: plan.seats[a.w.id].label.y + 30 })),
    ...[...swarm.all.values()].filter((c) => !c.leaving && !c.inside).map((c) => ({ w: c.w, x: c.x, top: c.y - (c.z || 0) - (c.tiny ? 13 : 20), low: c.y + 32 })),
  ];
  const { board, manager, memorizer, council: chamber } = plan.hall;
  const avoid = [{ ...board, weight: 3 }, { ...manager, h: manager.h + 22, weight: 2 }, { ...memorizer, y: memorizer.y - 34, h: memorizer.h + 34 }, { ...chamber, weight: council.running ? 3 : 1 }, ...plan.rooms.map(signRect), ...Object.values(plan.seats).flatMap(({ label, x, y }) => [label, { x: x - 12, y: y - 44, w: 24, h: 30, weight: 2 }])];
  thoughts.draw(out, people, { from, s: camera.scale, dpr, looked: [hovered, selected], avoid, taken: spoken, still: offline, calm: calm.matches, now: clock(), foot: ZOOM_BAR * dpr });
}

function sharedStart(a, b) {
  let n = 0;
  while (n < a.length && a[n] === b[n]) n++;
  return n;
}

// Names are cut at the end, which is where the names of teammates tend to differ. If the cut makes two of them
// look the same, what they share goes instead: `cutFrom(name, at)` shows the name from there on.
function tellApart(name, others, cut, cutFrom) {
  const plain = cut(name), rivals = others.filter((o) => o !== name && cut(o) === plain);
  if (!rivals.length) return plain;
  const same = Math.max(...rivals.map((o) => sharedStart(name, o)));
  const word = name.lastIndexOf(' ', same - 1) + 1, byWord = cutFrom(name, word);
  return rivals.some((o) => cutFrom(o, word) === byWord) ? cutFrom(name, same) : byWord;
}

const plates = new Map();
function plateLines(w, others, { size, space, lines }) {
  const status = statusText(w, clock()), key = [size, space, lines, status, plate(w), ...others].join('|');
  if (plates.has(key)) return plates.get(key);
  let found;
  const line = (text) => shorten(text, size, space), name = tellApart(plate(w), others, line, (text, at) => line(`…${text.slice(at)}`));
  found = lines === 2 ? { text: [name, line(status)], named: 1 } : { text: [name], named: 0 };
  if (plates.size > 2000) plates.clear();
  plates.set(key, found);
  return found;
}

function drawLabel(w, { x, y, w: wide, h }, others, passers, from, dpr) {
  const s = camera.scale, picked = w.id === selected || w.id === hovered;
  const size = Math.round(clamp(8 * s, MIN_TEXT * dpr, MAX_TEXT * dpr));
  const room = h * s;
  const lines = room >= size * 1.85 ? 2 : room >= size * 0.9 ? 1 : 0;
  if (!lines && !picked) return;
  const edge = Math.max(1, Math.round(s)), pad = edge * 2;
  const count = Math.max(1, lines);
  let left = Math.round((x - from.x) * s), width = Math.round(wide * s);
  const top = Math.round((y - from.y) * s);
  if (picked) {
    setFont(size);
    const words = [plate(w), ...(count === 2 ? [statusText(w, clock())] : [])].map((text) => out.measureText(text).width);
    const full = Math.min(canvas.width, width * 2, Math.max(width, Math.ceil(Math.max(...words)) + pad * 2 + edge + (w.project ? size : 0)));
    left = clamp(left - Math.round((full - width) / 2), 0, canvas.width - full);
    width = full;
  }
  if (left > canvas.width || top > canvas.height || left + width < 0 || top + size * 2 < 0) return;
  const height = Math.round(count * size * 0.9 + edge * 2), color = STATUS[w.state];
  const passed = !picked && passers.some((a) => a.x + 14 > x && a.x - 14 < x + wide && a.y > y && a.y - a.tall < y + height / s);
  out.globalAlpha = passed ? PASSING : isStale(w) ? STALE : 1;
  out.fillStyle = picked ? RAMP.paper[4] : w.state === 'waiting' ? color : RAMP.plastic[0];
  out.fillRect(left, top, width, height);
  out.fillStyle = INK;
  out.fillRect(left + edge, top + edge, width - edge * 2, height - edge * 2);
  out.fillStyle = color;
  out.fillRect(left + edge, top + edge, edge, height - edge * 2);
  setFont(size);
  const flag = w.project ? drawFlag(out, w.project, left + pad + edge, top + edge, Math.round(size * 0.9)) + edge : 0;
  const { text, named } = plateLines(w, others, { size, space: width - pad * 2 - edge - flag, lines: count });
  text.forEach((line, i) => {
    out.fillStyle = named === 1 && i === 0 ? RAMP.paper[3] : color;
    out.fillText(line, left + pad + edge + (i ? 0 : flag), Math.round(top + edge + size * 0.9 * (i + 0.5)));
  });
  out.globalAlpha = 1;
}

// What stands at the front desk is called, under it and lit up while the pointer is there.
function drawFrontNames(from, dpr) {
  const s = camera.scale, size = Math.round(clamp(8 * s, MIN_TEXT * dpr, MAX_TEXT * dpr));
  setFont(size);
  let left = Infinity;
  for (const what of ['manager', 'speaker', 'meeting']) {
    const { x: middle, y: foot } = what === 'meeting' ? { x: meet.at.x, y: meet.at.y + 30 } : { x: frontDesk.spot(what).x, y: plan.hall.manager.y + 60 };
    const wide = Math.ceil(out.measureText(LABELS[what]).width) + size * 0.6, x = Math.round((middle - from.x) * s - wide / 2);
    const y = Math.round((foot - from.y) * s) + (what === 'speaker' && x + wide > left ? size + 2 : 0);
    if (wide > 70 * s) continue;
    left = x;
    out.fillStyle = INK;
    out.fillRect(x, y, wide, size);
    out.fillStyle = pointed === what ? RAMP.gold[4] : RAMP.paper[3];
    out.fillText(LABELS[what], Math.round(x + size * 0.3), Math.round(y + size / 2));
  }
}

function banner(lines, y, dpr, fill, ink) {
  const size = Math.round(20 * dpr), pad = Math.round(8 * dpr), limit = canvas.width - pad * 4;
  setFont(size);
  const shown = lines.map((l) => shorten(l, size, limit)), wide = Math.ceil(Math.max(...shown.map((l) => out.measureText(l).width))) + pad * 2;
  const left = Math.round((canvas.width - wide) / 2), tall = size * lines.length + pad * 2;
  out.fillStyle = RAMP.paper[4];
  out.fillRect(left - 2, y - 2, wide + 4, tall + 4);
  out.fillStyle = fill;
  out.fillRect(left, y, wide, tall);
  out.fillStyle = ink;
  shown.forEach((l, i) => out.fillText(l, left + pad, Math.round(y + pad + size * (i + 0.5))));
}

function draw(t) {
  const dpr = ratio();
  fontNow = '';
  out.setTransform(1, 0, 0, 1, 0, 0);
  out.textBaseline = 'middle';
  out.textAlign = 'left';
  out.fillStyle = INK;
  out.fillRect(0, 0, canvas.width, canvas.height);
  if (plan) {
    aim();
    const s = camera.scale, w = Math.ceil(canvas.width / s) + 1, h = Math.ceil(canvas.height / s) + 1;
    if (low.width !== w || low.height !== h) { low.width = w; low.height = h; }
    drawWorld(t);
    enlarge(out, low, w, h, s);
    const from = corner(), now = state.workers.filter((x) => plan.seats[x.id]);
    attempt('Writing on the wall', () => writeWalls(from, dpr));
    const picked = (x) => x.id === selected || x.id === hovered, circles = new Map(), circleOf = (x) => plan.seats[x.id].room;
    for (const x of now) circles.set(circleOf(x), [...(circles.get(circleOf(x)) ?? []), x.name]);
    const passers = [
      ...[...actors.values()].filter((a) => !atSeat(a) && !a.inside && !(a.wait > 0)).map((a) => ({ x: a.x, y: a.y - (a.z || 0), tall: HEAD_TOP })),
      ...[...swarm.all.values()].filter((c) => !c.inside && !c.perch).map((c) => ({ x: c.x, y: c.y - (c.z || 0), tall: 20 })),
    ];
    attempt('Naming the manager', () => drawFrontNames(from, dpr));
    for (const x of [...now.filter((x) => !picked(x)), ...now.filter(picked)]) attempt('Drawing a name plate', () => drawLabel(x, plan.seats[x.id].label, circles.get(circleOf(x)), passers, from, dpr));
    for (const c of swarm.all.values()) if (picked(c.w) && !c.inside && !c.leaving) attempt('Drawing a name plate', () => drawLabel(c.w, { x: c.x - 46, y: c.y + 5, w: 92, h: 24 }, [], [], from, dpr));
    attempt('Drawing the thoughts', () => drawThoughts(from, dpr));
  }
  if (plan) attempt('Drawing what they say', () => { const box = meet.speak(out, { pen, head: atTable, s: camera.scale, size: Math.round(clamp(9 * camera.scale, 14 * dpr, 22 * dpr)), toScreen: (p) => { const from = corner(); return { x: (p.x - from.x) * camera.scale, y: (p.y - from.y) * camera.scale }; }, bounds: { w: canvas.width } }); if (box) speaking.push(box); });
  if (plan) attempt('Drawing what was said', () => {
    const from = corner(), s = camera.scale;
    attempt('Speaking at the council', () => { const box = council.speak(out, pen, { x: (x) => (x - from.x) * s, y: (y) => (y - from.y) * s }, s, dpr, speaking); if (box) speaking.push(box); });
    talkBubbles.draw(out, { at: { x: (x) => (x - from.x) * s, y: (y) => (y - from.y) * s }, s, dpr, setFont });
    speaking.push(...talkBubbles.boxes);
    spoken = speaking;
    speaking = [];
  });
  if (offline) {
    out.fillStyle = 'rgba(11, 8, 16, 0.62)';
    out.fillRect(0, 0, canvas.width, canvas.height);
    if (!closed) banner(plan ? ['Office closed', reason] : [reason], Math.round(canvas.height / 2 - 28 * dpr), dpr, INK, STATUS.waiting);
  }
}

function drawFaults() {
  if (!faults.size || covered()) return;
  out.setTransform(1, 0, 0, 1, 0, 0);
  out.globalAlpha = 1;
  banner(['Something in the office failed to draw', ...[...faults.keys()].slice(-2)], Math.round(10 * ratio()), ratio(), RAMP.red[0], RAMP.paper[4]);
}

const pen = {
  size: setFont,
  measure: (words) => out.measureText(words).width,
  fit: (words, width) => shorten(words, parseInt(fontNow, 10), width),
  box(x, y, w, h, color) { out.fillStyle = color; out.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h)); },
  text(words, x, y, color, { right = false, width = 0 } = {}) {
    const shown = width ? shorten(words, parseInt(fontNow, 10), width) : words, wide = out.measureText(shown).width;
    out.fillStyle = color;
    out.fillText(shown, Math.round(right ? x - wide : x), Math.round(y));
    return wide;
  },
};

// Where somebody speaks. The thoughts keep off those places, as they were in the picture before.
let spoken = [], speaking = [];
function writeWalls(from, dpr) {
  const s = camera.scale, at = { x: (x) => (x - from.x) * s, y: (y) => (y - from.y) * s };
  writeBoard(pen, plan.hall, state, at, s, dpr);
  attempt('Writing at the council', () => council.write(out, pen, at, s, dpr, pointed === 'council'));
  writeMachine(at, s, dpr);
  writeScreech(at, s, dpr);
  const screen = decor.find((d) => d.name === 'gpu-screen'), size = ITEMS['gpu-screen'];
  if (screen) writeGpu(pen, { x: screen.x - size.w / 2, y: screen.y - size.h, w: size.w, h: size.h }, state, at, s);
}

function writeScreech(at, s, dpr) {
  const left = memorizer.screech(performance.now());
  if (!left) return;
  dirty = true;
  const { x, y, w } = plan.hall.memorizer, size = Math.round(clamp(20 * s, 26 * dpr, 60 * dpr)), words = `${'A'.repeat(4 + Math.floor((1 - left) * 8))}!`;
  setFont(size);
  const jolt = calm.matches ? () => 0 : () => between(-size / 9, size / 9), wide = out.measureText(words).width;
  const px = clamp(at.x(x + w / 2) - wide / 2, 4, canvas.width - wide - 4) + jolt(), py = Math.max(size, at.y(y - 4)) + jolt();
  out.fillStyle = INK;
  for (const [dx, dy] of [[-1, 0], [1, 0], [0, -1], [0, 1], [1, 1]]) out.fillText(words, px + dx * size / 12, py + dy * size / 12);
  out.fillStyle = RAMP.gold[4] ?? RAMP.gold[3];
  out.fillText(words, px, py);
}

// What the Memorizer is doing or has to say, on a plate under it.
function writeMachine(at, s, dpr) {
  const words = memorizer.plate(performance.now());
  if (!words) return;
  const size = Math.round(clamp(9 * s, 15 * dpr, 22 * dpr)), pad = Math.round(size * 0.4), { x, y, w, h } = plan.hall.memorizer;
  setFont(size);
  const shown = shorten(words, size, Math.min(canvas.width - pad * 4, size * 26)), wide = Math.ceil(out.measureText(shown).width) + pad * 2, tall = size + pad;
  const left = Math.round(clamp(at.x(x + w / 2) - wide / 2, 2, canvas.width - wide - 2)), top = Math.round(at.y(y + h) + pad + size * 2.5);
  out.fillStyle = RAMP.gold[3];
  out.fillRect(left - 2, top - 2, wide + 4, tall + 4);
  out.fillStyle = INK;
  out.fillRect(left, top, wide, tall);
  out.fillStyle = RAMP.paper[4];
  out.fillText(shown, left + pad, Math.round(top + tall / 2));
}

// Pointer and keys -----------------------------------------------------------

let lastRead = null;
function select(id, fromPanel) {
  lastRead = selected ?? lastRead;
  selected = id ?? null;
  if (selected) closePanels();
  if (fromPanel && selected && plan) showWorker(selected);
  if (!selected && camera.away) fitAll();
  dirty = true;
  refreshPanel();
  map.follow(selected);
}

function refreshPanel() {
  attempt('Updating the staff list', () => updatePanel(state, { selected, offline, trouble, onSelect: (id) => select(id, true), onFrameRoom: frameRoom, home: () => (map.isOpen ? map.canvas : wall.card(lastRead)), memorizer, redraw: refreshPanel, mailFor: deskLetters.mailFor, mailAsks }));
  attempt('Updating the wall of screens', () => wall.sync(state, selected, offline));
}

// Whoever stands at this point of the office, themselves and not their desk: a chudling or a grown-up.
function someoneAt(p) {
  const little = swarm.at(p.x, p.y);
  if (little) return little;
  return [...actors.values()].filter((a) => !a.leaving && !unseen(a)).sort((a, b) => b.y - a.y).find((a) => {
    const feet = a.y - (a.z || 0);
    return Math.abs(p.x - a.x) < 17 && p.y < feet && p.y >= feet - HEAD_TOP - 12;
  });
}

const bubbleAt = (p) => { const from = corner(); return thoughts.at((p.x - from.x) * camera.scale, (p.y - from.y) * camera.scale); };

function hit(p) {
  if (!plan) return {};
  const thinker = bubbleAt(p);
  if (thinker) return { worker: thinker };
  const inside = (r) => p.x >= r.x && p.x < r.x + r.w && p.y >= r.y && p.y < r.y + r.h, someone = someoneAt(p);
  if (someone) return { worker: someone.w.id, body: true };
  const front = frontDesk.hit(p.x, p.y) ?? meet.hit(p.x, p.y) ?? (council.over(p) ? 'council' : null);
  if (front) return { front };
  if (memorizer.over(p)) return { machine: true };
  const deskOf = (count, where) => [...actors.values()].find((a) => count(a.w.id) && inside(where(plan.seats[a.w.id], count(a.w.id))))?.w.id;
  const crate = deskOf(jobsOf, crateAt), note = crate ?? deskOf(findsOf, noteAt);
  if (note) return { note, crate };
  const desk = [...actors.values()].filter((a) => !a.leaving).find((a) => {
    const seat = plan.seats[a.w.id], { w, h } = ITEMS[seat.item];
    return inside(seat.label) || inside({ x: seat.itemX - w / 2, y: seat.itemY - h, w, h });
  });
  if (desk) return { worker: desk.w.id };
  if (hasTeams() && inside(plan.hall.board)) return { team: true };
  const room = plan.rooms.find((r) => inside(signRect(r)));
  return room ? { room: room.id } : {};
}

/** What stands on the desk. The user can give a local model a name of its own. */
const plate = (w) => (w.nick ? `${w.nick}, ${w.name}` : w.name);

function point(what) { if (what !== pointed) { pointed = what; dirty = true; } }

function hover(e) {
  const at = e ? hit(toWorld(e)) : {}, id = at.worker ?? null;
  canvas.style.cursor = drag?.moved ? 'grabbing' : at.body ? 'grab' : id || at.room || at.front || at.machine || at.note || at.team ? 'pointer' : camera.mode === 'fit' ? 'default' : 'grab';
  const w = id && state.workers.find((x) => x.id === id);
  canvas.title = w ? [w.name, w.detail.role, statusText(w, clock())].filter(Boolean).join('\n') : at.room ? `Show ${DEPARTMENTS[at.room].name}` : at.front === 'council' ? council.title(toWorld(e)) : at.crate ? `Its chudlings: ${jobWords(jobsOf(at.crate))}\nClick to look at it and give it to its agent` : at.note ? `Findings from its chudlings: ${findsOf(at.note)}\nClick to read them` : at.machine ? 'Memorizer\nDrop someone idle in here. Click to see everything it ever saved' : at.team ? 'Show the team' : LABELS[at.front] ?? '';
  point(at.front ?? null);
  if (id !== hovered) { hovered = id; dirty = true; }
}

let lastPick = { at: -Infinity, x: 0, y: 0 };
// The first click of a double click can move the view, so the second one would land on somebody else.
function isSecondClick(e) {
  const near = Math.hypot(e.clientX - lastPick.x, e.clientY - lastPick.y) < DOUBLE_CLICK_PX;
  return near && performance.now() - lastPick.at < DOUBLE_CLICK_MS;
}

// The manager, the loudspeaker or the crew's panel. The worker is one who was dropped there: it is picked, and nothing is sent.
const note = document.getElementById('desk-note');
let noteTimer = 0;
async function visit(what, worker, text) {
  if (what === 'team' && selected) select(null, false);
  const why = what === 'council' ? `${worker.name} cannot sit on the council. That is made of models, not of your agents. For a talk between agents, drop them on the meeting table.` : await frontDesk.open(what, worker, state?.workers, text);
  note.hidden = !why;
  note.textContent = why;
  clearTimeout(noteTimer);
  if (worker && why) noteTimer = setTimeout(() => { note.hidden = true; }, NOTE_MS);
}
document.getElementById('graphs-key').addEventListener('click', openGraphs);
for (const [id, what] of [['ask-manager', 'manager'], ['loudspeaker', 'speaker'], ['crew', 'crew'], ['meeting', 'meeting'], ['new-project', 'new project'], ['team-key', 'team']]) document.getElementById(id).addEventListener('click', () => visit(what));
addEventListener('bullpen-pick', (e) => { if (state?.workers.some((w) => w.id === e.detail.id)) select(e.detail.id, true); });
addEventListener('bullpen-ask', (e) => visit(e.detail.what, e.detail.worker, e.detail.text));
const actKey = document.getElementById('open-acting');
actKey.addEventListener('click', async () => { actKey.disabled = true; note.hidden = false; note.textContent = await openActing(''); actKey.disabled = false; });
claimed.then((token) => { actKey.hidden = Boolean(token); if (token) { allow(token); offerPhone().catch((e) => report('Asking about phones', e)); watchTeams(token); if (['manager', 'speaker', 'meeting', 'crew', 'new project'].includes(wanted)) visit(wanted); else if (wanted === 'mail') openMail(); } document.getElementById('crew').hidden = !token; refreshPanel(); }, (e) => { note.hidden = false; note.textContent = `This page cannot send messages. ${e.message}`; });

const fingers = new Map();
let drag = null, pinch = 0, wheel = 0;
const spread = () => { const [a, b] = [...fingers.values()]; return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY); };

canvas.addEventListener('pointerdown', (e) => {
  if (!plan || (e.pointerType === 'mouse' && e.button !== 0)) return;
  canvas.setPointerCapture(e.pointerId);
  fingers.set(e.pointerId, e);
  if (fingers.size > 1) letGo(e);
  const p = toWorld(e), who = fingers.size === 1 && !offline ? someoneAt(p) : null;
  if (who) grab = { who, x: p.x, y: p.y, at: e.timeStamp, vx: 0, vy: 0 };
  drag = { x: e.clientX, y: e.clientY, cx: camera.x, cy: camera.y, moved: fingers.size > 1 };
  if (fingers.size === 2) pinch = spread();
});

canvas.addEventListener('pointermove', (e) => {
  if (!plan) return;
  if (!fingers.has(e.pointerId)) { if (e.pointerType === 'mouse') hover(e); return; }
  fingers.set(e.pointerId, e);
  if (fingers.size === 2) {
    const now = spread(), [a, b] = [...fingers.values()];
    if (now > pinch * 1.25 || now < pinch / 1.25) {
      zoom(now > pinch ? 1 : -1, toWorld({ clientX: (a.clientX + b.clientX) / 2, clientY: (a.clientY + b.clientY) / 2 }));
      pinch = now;
    }
    return;
  }
  const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
  if (!drag.moved && Math.hypot(dx, dy) < LIFT_PX) return;
  if (grab) { pull(e); return; }
  drag.moved = true;
  if (camera.mode === 'fit') return;
  camera.mode = 'free';
  camera.away = false;
  camera.x = drag.cx - (dx * ratio()) / camera.scale;
  camera.y = drag.cy - (dy * ratio()) / camera.scale;
  aim();
  canvas.style.cursor = 'grabbing';
  dirty = true;
});

// Picking someone up. They follow the pointer, and fly off if it was still moving when it let go.
let grab = null;
function pull(e) {
  const p = toWorld(e), dt = Math.max(1, e.timeStamp - grab.at) / 1000;
  if (!drag.moved) { drag.moved = true; lift(grab.who); }
  grab.vx = grab.vx * 0.6 + ((p.x - grab.x) / dt) * 0.4;
  grab.vy = grab.vy * 0.6 + ((p.y - grab.y) / dt) * 0.4;
  Object.assign(grab, { x: p.x, y: p.y, at: e.timeStamp });
  carry(grab.who, p.x, p.y + (grab.who.look ? 24 : 10));
  point(frontDesk.hit(p.x, p.y) ?? meet.hit(p.x, p.y) ?? (council.over(p) ? 'council' : null));
  stirredAt = performance.now();
  canvas.style.cursor = 'grabbing';
}

// Without motion a grown-up is simply back at their desk.
function throwOff(who, vx, vy) {
  if (!calm.matches || !who.look) { toss(who, vx, vy); return; }
  who.held = false;
  sendTo(who, placeOf(who.w.id));
}

function letGo(e) {
  if (!grab) return;
  const desk = grab.who.held && e.type === 'pointerup' ? pointed : null, still = desk || e.timeStamp - grab.at > 90;
  const { who } = grab, { vx, vy } = still ? { vx: 0, vy: 0 } : grab, dropped = who.held && e.type === 'pointerup' && !offline && memorizer.over(grab) && Math.hypot(vx, vy) < THROWN;
  point(null);
  grab = null;
  if (desk) visit(desk, who.w);
  if (dropped) { if (!memorizer.drop(who)) throwOff(who, between(-60, 60), 170); } else if (who.held) throwOff(who, vx, vy);
}

function release(e) {
  if (!fingers.delete(e.pointerId)) return;
  letGo(e);
  const still = drag && !drag.moved && e.type === 'pointerup';
  if (fingers.size) {
    const [f] = fingers.values();
    drag = { x: f.clientX, y: f.clientY, cx: camera.x, cy: camera.y, moved: true };
    return;
  }
  drag = null;
  if (!still || isSecondClick(e)) return;
  const at = hit(toWorld(e));
  if (at.room || at.worker || at.front) lastPick = { at: performance.now(), x: e.clientX, y: e.clientY };
  if (at.front === 'council') council.panel.open();
  else if (at.front) visit(at.front);
  else if (at.machine) openHistory();
  else if (at.team) visit('team');
  else if (at.note) { select(at.note, false); if (!openOffers()) { select(null, false); openFinds(at.note); } }
  else if (at.room) frameRoom(at.room);
  else if (at.worker) {
    const { read, team } = map.clicked(at.worker, selected);
    select(read, false);
    if (team) map.open(read);
  }
  if (e.pointerType === 'mouse') hover(e);
}
canvas.addEventListener('pointerup', release);
canvas.addEventListener('pointercancel', release);
canvas.addEventListener('pointerleave', () => { if (!fingers.size) hover(null); });

canvas.addEventListener('wheel', (e) => {
  e.preventDefault();
  const delta = e.deltaY * [1, 33, 400][e.deltaMode];
  if (Math.sign(delta) !== Math.sign(wheel)) wheel = 0;
  wheel += delta;
  if (Math.abs(wheel) < 60) return;
  zoom(wheel < 0 ? 1 : -1, toWorld(e));
  wheel = 0;
}, { passive: false });

function fitAll() { camera.mode = 'fit'; camera.away = false; dirty = true; }

canvas.tabIndex = 0;
canvas.addEventListener('keydown', (e) => {
  if (!plan || e.ctrlKey || e.altKey || e.metaKey) return;
  const pan = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
  if (pan && camera.mode !== 'fit') {
    Object.assign(camera, { mode: 'free', away: false, x: camera.x + pan[0] * 48, y: camera.y + pan[1] * 48 });
    aim();
    dirty = true;
  } else if (e.key === '+' || e.key === '=') zoom(1);
  else if (e.key === '-') zoom(-1);
  else if (e.key === '0') fitAll();
  else return;
  e.preventDefault();
});

document.getElementById('zoom-in').addEventListener('click', () => zoom(1));
document.getElementById('zoom-out').addEventListener('click', () => zoom(-1));
document.getElementById('zoom-fit').addEventListener('click', fitAll);

const gate = document.getElementById('release'), [gateWords, gatePrice] = gate.children;
gate.prepend(chudlingPicture('crew:', RAMP.green));
const terms = Object.fromEntries(['each', 'usd', 'most', 'doers', 'doer'].map((name) => [name, Number(gate.dataset[name])]));
const helpersOut = () => state?.workers.filter((w) => w.parent === 'manager' && !w.watching && !w.doing).length ?? 0;
let gateTimer = 0;
function restGate() { gateTimer = 0; [gateWords.textContent, gatePrice.textContent] = atRest(helpersOut(), terms); }
const press = releaser({
  ...terms, out: helpersOut,
  ask: () => post('api/release', {}, RELEASE_TIMEOUT_MS),
  show(words, price = atRest(helpersOut(), terms)[1]) { clearTimeout(gateTimer); gateTimer = -1; gateWords.textContent = words; gatePrice.textContent = price; },
  tell: (said, look) => released(gateWords.textContent, said, look),
});
const told = document.getElementById('told'), saidOut = document.getElementById('released');
hang(told, () => document.getElementById('finds-top'));
document.getElementById('told-close').addEventListener('click', () => { saidOut.textContent = ''; });
// Whoever folded the reports keeps them folded, unless something went wrong.
const finds = document.getElementById('finds');
let folded = false;
finds.querySelector('summary').addEventListener('click', () => { folded = finds.open; });
function released(short, words, look) {
  gateWords.textContent = short;
  saidOut.textContent = words;
  document.querySelector('aside').scrollTop = 0;
  // On a phone the words stand at the top already, and the reports would cover the staff.
  if (finds.contains(told) && (look || !folded)) finds.open = true;
  clearTimeout(gateTimer);
  gateTimer = setTimeout(restGate, RELEASE_MS);
}
// A key that is held down is one press, though the browser clicks again and again for it.
gate.addEventListener('keydown', (e) => { if (e.repeat && e.key === 'Enter') e.preventDefault(); });
gate.addEventListener('click', () => {
  if (!plan || offline) return released('Nobody came out', `The swarm was not released. ${reason || 'The office is not open yet'}.`, true);
  if (!mayAct()) return openActing().then((why) => released('Nobody came out', `${why} Press Release there.`, true));
  const room = helpersOut() < terms.most;
  if (!press()) return;
  if (!calm.matches) swarm.stampede(lap());
  if (!room) return;
  if (map.isOpen) map.close();
  wall.close();
  fitAll();
});

// Loop -----------------------------------------------------------------------

const isObject = (v) => typeof v === 'object' && v !== null && !Array.isArray(v);

// The page was written for one version of the server. Anything else must be said, not half drawn.
function wrongShape(s) {
  if (!isObject(s)) return 'no office at all';
  if (!Array.isArray(s.workers) || !s.workers.every((w) => isObject(w) && typeof w.id === 'string' && typeof w.name === 'string' && isObject(w.detail))) return 'a staff list this page cannot read';
  if (!isObject(s.errors)) return 'no list of errors';
  if (!Array.isArray(s.memories)) return 'no list of memories';
  if (!Array.isArray(s.crew)) return 'no list of reports';
  if (s.topics !== null && !Array.isArray(s.topics)) return 'no list of projects';
  if (s.projects !== undefined && !Array.isArray(s.projects)) return 'no list of teams';
  return '';
}

async function fetchState() {
  const r = await fetch('api/state', { signal: AbortSignal.timeout(POLL_TIMEOUT_MS) });
  if (!r.ok) return { trouble: `The bullpen server could not look around. ${(await r.text()) || `HTTP ${r.status}`}`, reason: 'The bullpen server could not look around' };
  const next = await r.json(), wrong = wrongShape(next);
  if (wrong) return { trouble: `The bullpen server sent ${wrong}. Restart it and reload this page.`, reason: 'The page and the server do not match' };
  return { state: next };
}

// A paired phone keeps its address, so its page goes on by itself.
const staysShut = () => mayAct() && !document.documentElement.dataset.phone;

function lost(error) {
  if (error.name === 'TimeoutError') return { trouble: 'The bullpen server is slow to answer. Still trying.', reason: 'The bullpen server is slow to answer' };
  return { gone: true, trouble: lostWords(staysShut()), reason: plan ? 'Lost contact with the bullpen server' : 'Can\'t reach the bullpen server' };
}

let pollTimer = 0;
async function poll() {
  pollTimer = 0;
  let next;
  try {
    next = await fetchState();
  } catch (error) {
    if (!offline) console.error('Asking for the office state failed', error);
    next = lost(error);
  }
  trouble = next.trouble ?? '';
  reason = next.reason ?? '';
  offline = Boolean(trouble);
  closed = Boolean(next.gone && staysShut());
  showClosed(closed, state?.port, hasDraft());
  if (next.state) {
    state = lastTeams(next.state);
    letters.sync(state.mail, performance.now());
    attempt('Reading how the meeting goes', () => meet.sync(state.meeting));
    attempt('Seating the staff', () => sync(state.workers));
    if (!gateTimer) restGate();
    attempt('Listing what the chudlings found', () => { listFinds(state.crew, state.workers); offerFinds(state.crew); });
    attempt('Showing the team', () => updateTeams(state, { select: (id) => select(id, true) }));
  }
  dirty = true;
  const moved = state && movedTo(state.workers);
  if (moved) select(moved, false); else refreshPanel();
  pollTimer = setTimeout(poll, document.hidden ? HIDDEN_POLL_MS : POLL_MS);
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden || !pollTimer) return;
  clearTimeout(pollTimer);
  poll();
});

function pace() {
  if (offline || !plan) return FPS.still;
  if (calm.matches) return frontDesk.busy() ? FPS.quiet : FPS.still;
  if (frontDesk.busy() || grab || swarm.moving || letters.busy) return FPS.walking;
  let rate = Math.max(FPS.quiet, council.pace(performance.now()));
  for (const a of actors.values()) {
    if (!stands(a)) return FPS.walking;
    if (!atSeat(a) || a.w.state === 'working' || a.w.state === 'waiting') rate = Math.max(rate, FPS.busy);
  }
  return rate;
}

// Being called for every frame of the screen, 60 to 240 times a second, costs time even if nothing is drawn.
// So it sleeps until shortly before the next frame that may be wanted, and `dirty` is never seen later than before.
let lastDraw = -Infinity;
function frame(ms) {
  const soonest = 1000 / FPS.walking - EARLY_MS;
  let wait = soonest;
  try { wait = Math.min(soonest, turn(ms)); } finally {
    if (wait > 20) setTimeout(requestAnimationFrame, wait - 14, frame); else requestAnimationFrame(frame);
  }
}

/** Draws if it is time to, and returns in how many ms it is worth asking again. */
function turn(ms) {
  const since = ms - lastDraw, left = 1000 / (dirty ? FPS.walking : pace()) - EARLY_MS - since;
  if (left > 0) return left;
  lastDraw = ms;
  dirty = false;
  try {
    if (!covered()) resize();
    if (!offline) movePeople(Math.min(0.25, since / 1000));
    if (offline) frozenAt ??= ms; else frozenAt = null;
    if (!covered()) draw(calm.matches ? 0 : (frozenAt ?? ms) / 1000);
  } catch (error) {
    report('Drawing the office', error);
  }
  drawFaults();
  for (const [message, at] of faults) if (ms - at > 5000) { faults.delete(message); dirty = true; }
  return Infinity;
}

calm.addEventListener('change', () => {
  if (calm.matches) for (const a of actors.values()) { a.path = []; a.x = a.goal.x; a.y = a.goal.y; }
  dirty = true;
});
new ResizeObserver(() => { dirty = true; }).observe(canvas.parentElement);

try { await document.fonts.load('16px VT323'); } catch (error) { report('Loading the font', error); }
resize();
requestAnimationFrame(frame);
poll();
