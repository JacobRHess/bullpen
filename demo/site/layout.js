import { DEPARTMENTS, roomOf } from './palette.js';

// The entrance hall and some departments are on top, then the hallway, then the other departments with
// Claude Code last, where it has room on two sides. Everyone who is not a subagent has a seat in the grid
// of their department, with a side lane from the door along the left. Subagents roam the hall instead.
// Nobody has to move when someone arrives. If a room has to grow, the rooms beside or below it shift as they are.

export const WALL_H = 48, HALL_WALL_H = 100;
export const DOOR_W = 32;
export const LANE = 14;
// Space kept clear for each piece of furniture: w across, h up from its ground line.
export const FOOTPRINT = {
  desk: { w: 72, h: 64 },
  'server-rack': { w: 44, h: 76 },
  'gpu-tower': { w: 44, h: 76 },
  easel: { w: 44, h: 76 },
};

const MACHINES = { ollama: 'server-rack', lmstudio: 'gpu-tower', comfyui: 'easel' };
const SEAT = { h: 115, itemY: 64, machineY: 80, seatY: 88, labelW: 92, labelH: 24 };
const SIDE = 44, DOOR_X = 24, CELL_W = 100, STAGGER = 6, RIGHT = 8;
// A wider walk after every third desk.
const HUDDLE = 3, AISLE = 20;
const ROW_H = 135, ROW_TOP = 20, ROW_LANE = 128, ROOM_FOOT = 6;
const MIN_ROOM_W = 200, MIN_W = 760, CORRIDOR_H = 72;
// The gate is drawn from the middle of its foot. The patch beside the blackboard is kept for a manager.
const NEST = { x: 56, y: HALL_WALL_H + 8 }, NEST_W = 92;
const BOARD = { x: 110, y: 8, w: 180, h: 86 };
const MANAGER = { x: 310, y: HALL_WALL_H + 4, w: 100, h: 60 };
// At the far end of the wall, with room for a tree between it and the manager.
const MEMORIZER = { x: 504, y: HALL_WALL_H + 4, w: 92, h: 60 };
const HALL_LANE = HALL_WALL_H + 74;
// The council chamber stands on the open floor, well below the Memorizer. Subagents roam left of it.
const COUNCIL = { x: 420, y: HALL_LANE + 62, w: 172, h: 74 };
const HALL_MIN_W = 610, YARD = { x: 14, w: 388 };
// The entrance hall needs more depth than one row of desks, so the rooms beside it are that deep too.
const HALL_MIN_H = 273;
const ASPECT = 1.6;
// How much smaller than in a fresh building people may be drawn before it is worth moving everybody.
const TIDY = 0.75, CRAMPED = 0.5;
// Growing so that other rooms have to shift along must be this much better than growing at the edge.
const SHIFT_COST = 1.5, LOPSIDED_COST = 1.6;
const ASPECT_WANTED = [1.25, 2.2], ASPECT_LIMITS = [1, 2.7];
// Rooms that need floor for what makes them their own.
const SHOWROOM = { codex: 232, opencode: 232, models: 240, images: 240, far: 240, apps: 244 };
// Desks move apart by at most this much to fill a room that is wider than they need.
const MOST_AIR = 72;

const even = (n) => 2 * Math.round(n / 2);
const sum = (list, f) => list.reduce((a, x) => a + f(x), 0);
const byId = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

// ---- who sits where ----

export const isSeated = (w) => !w.parent;

function groupByRoom(workers) {
  if (new Set(workers.map((w) => w.id)).size !== workers.length) throw new Error('planOffice: two workers share an id');
  const groups = { claude: [] };
  for (const w of [...workers].sort((a, b) => byId(a.id, b.id))) {
    const room = roomOf(w);
    if (!room) throw new Error(`planOffice: no department for kind "${w.kind}"`);
    if (isSeated(w)) (groups[room] ||= []).push({ id: w.id, item: MACHINES[w.kind] || 'desk' });
  }
  return groups;
}

const roomH = (rows) => WALL_H + ROW_TOP + ROW_LANE + LANE / 2 + ROOM_FOOT + (Math.max(1, rows) - 1) * ROW_H;
const topRowH = (rows) => Math.max(HALL_MIN_H, roomH(rows));
const rowsIn = (h) => 1 + Math.max(0, Math.floor((h - roomH(1)) / ROW_H));
const colX = (col, air) => SIDE + col * (CELL_W + air) + Math.floor(col / HUDDLE) * AISLE;
const widthFor = (id, cols, air = 0) => Math.max(SHOWROOM[id] ?? MIN_ROOM_W, colX(cols - 1, air) + CELL_W + RIGHT);
const slotOf = (key) => key.split(':').map(Number);

// ---- shaping the whole building from nothing ----

const score = (w, h) => w * h * (1 + 1.6 * Math.abs(Math.log(w / h / ASPECT)));
const within = ({ w, h }, [lo, hi]) => w / h >= lo && w / h <= hi;
const costOf = (w, h, shifts) => score(w, h) * (shifts ? SHIFT_COST : 1) * (within({ w, h }, ASPECT_WANTED) ? 1 : LOPSIDED_COST);

// How large people are drawn in one office next to another, when each fills the same window.
const sizeNextTo = (a, b) => Math.min(ASPECT / a.w, 1 / a.h) / Math.min(ASPECT / b.w, 1 / b.h);

function freshRoom(id, staff, top, x, w, rows) {
  const cols = Math.max(1, Math.ceil(staff.length / rows));
  let air = 0;
  while (air < MOST_AIR && widthFor(id, cols, air + 4) + 2 * air <= w) air += 4;
  const room = { id, top, x, w, ox: x, air, seats: {}, items: {} };
  // The last row is the shorter one, and starts at the door.
  staff.forEach((s, i) => { room.seats[s.id] = `${Math.floor(i / cols)}:${i % cols}`; room.items[s.id] = s.item; });
  return room;
}

function freshOffice(groups) {
  const others = Object.keys(DEPARTMENTS).filter((id) => groups[id] && id !== 'claude');
  const most = Math.max(...Object.values(groups).map((g) => g.length), 1);
  const widths = (ids, rows) => ids.map((id) => widthFor(id, Math.max(1, Math.ceil(groups[id].length / rows))));
  const used = (ids, rows) => Math.max(1, ...ids.map((id) => Math.min(rows, groups[id].length)));
  let best = null;
  for (let mask = 0; mask < 1 << others.length; mask++) {
    if (groups.apps && !(mask & (1 << others.indexOf('apps')))) continue; // at the end of the upper row it can grow without shifting anyone
    const top = others.filter((_, i) => mask & (1 << i)), bottom = [...others.filter((_, i) => !(mask & (1 << i))), 'claude'];
    for (let up = 1; up <= Math.min(4, Math.max(1, ...top.map((id) => groups[id].length))); up++) {
      for (let down = 1; down <= Math.min(9, most); down++) {
        const above = widths(top, up), below = widths(bottom, down);
        const w = Math.max(MIN_W, HALL_MIN_W + sum(above, (v) => v), sum(below, (v) => v));
        const h = topRowH(used(top, up)) + CORRIDOR_H + roomH(used(bottom, down));
        const cost = costOf(w, h, false);
        if (!best || cost < best.cost) best = { cost, w, h, top, bottom, up, down, above, below };
      }
    }
  }
  const { w, h, top, bottom, up, down, above, below } = best, rooms = [];
  let x = w - sum(above, (v) => v);
  const hallW = x;
  top.forEach((id, i) => { rooms.push(freshRoom(id, groups[id], true, x, above[i], up)); x += above[i]; });
  x = 0;
  bottom.forEach((id, i) => {
    const wide = id === 'claude' ? w - x : below[i];
    rooms.push(freshRoom(id, groups[id], false, x, wide, down));
    x += wide;
  });
  return { w, h, hallW, topH: topRowH(used(top, up)), rooms };
}

// ---- changing an existing building without moving anyone ----

const copy = (value) => JSON.parse(JSON.stringify(value));
const bandH = (office, top) => (top ? office.topH : office.h - office.topH - CORRIDOR_H);
const roomAtEnd = (office, room) => room.x + room.w === office.w;
const endOfRow = (office, top) => office.rooms.find((r) => r.top === top && roomAtEnd(office, r));
const lastRow = (room) => Math.max(0, ...Object.values(room.seats).map((k) => slotOf(k)[0]));
const colsIn = (room) => {
  let n = 0;
  while (room.ox + colX(n, room.air) + CELL_W + RIGHT <= room.x + room.w) n++;
  return n;
};

function takeSeat(office, room, { id, item }) {
  const seat = () => {
    const taken = new Set(Object.values(room.seats)), cols = colsIn(room);
    for (let row = 0; row < rowsIn(bandH(office, room.top)); row++) {
      for (let col = 0; col < cols; col++) if (!taken.has(`${row}:${col}`)) return `${row}:${col}`;
    }
    return null;
  };
  let key = seat();
  if (!key) {
    const extra = Math.max(0, room.ox + colX(colsIn(room), room.air) + CELL_W + RIGHT - room.x - room.w);
    const wider = costOf(office.w + extra, office.h, !roomAtEnd(office, room)), deeper = costOf(office.w, office.h + ROW_H, room.top);
    if (wider < deeper) widen(office, room, extra); else deepen(office, room.top, ROW_H);
    key = seat();
  }
  if (!key) throw new Error(`planOffice: no seat for a worker in "${room.id}"`);
  room.seats[id] = key;
  room.items[id] = item;
}

// Widens a room at its right side. Rooms beyond it shift along, and the last room of the other row widens too.
function widen(office, room, extra) {
  const other = office.rooms.find((r) => r.top !== room.top && roomAtEnd(office, r));
  if (other) other.w += extra;
  else office.hallW += extra;
  room.w += extra;
  for (const r of office.rooms) if (r.top === room.top && r.x > room.x) { r.x += extra; r.ox += extra; }
  office.w += extra;
}

// Makes the upper or lower row of rooms taller. If it is the upper one, all below shifts down with it.
function deepen(office, top, extra) {
  office.h += extra;
  if (top) office.topH += extra;
}

// How far left the end of a row can come without touching anybody.
function rowNeeds(office, top) {
  const last = endOfRow(office, top);
  if (!last) return top ? HALL_MIN_W : 0;
  const cols = Object.values(last.seats).map((k) => slotOf(k)[1]);
  return Math.max(last.x + widthFor(last.id, 1), last.ox + SIDE, ...cols.map((c) => last.ox + colX(c, last.air) + CELL_W + RIGHT));
}

// Takes away empty floor at the right and at the bottom. Nobody moves.
function trim(office) {
  const w = Math.min(office.w, Math.max(MIN_W, rowNeeds(office, false), rowNeeds(office, true))), spare = office.w - w;
  for (const top of [true, false]) {
    const last = endOfRow(office, top);
    if (last) last.w -= spare;
    else if (top) office.hallW -= spare;
  }
  office.w = w;
  const need = roomH(1 + Math.max(...office.rooms.filter((r) => !r.top).map(lastRow)));
  office.h = Math.min(office.h, office.topH + CORRIDOR_H + need);
}

// A new department takes the unused end of the upper or lower row, or of the entrance hall, and as much more as it needs.
function openRoom(office, id, staff) {
  let best = null;
  const offer = (o) => { o.cost = costOf(office.w + o.extra, office.h + o.grow, o.top && o.grow > 0); if (!best || o.cost < best.cost) best = o; };
  for (let rows = 1; rows <= Math.min(4, staff.length); rows++) {
    const w = widthFor(id, Math.ceil(staff.length / rows));
    for (const top of [true, false]) {
      const x = Math.min(office.w, rowNeeds(office, top)), grow = Math.max(0, roomH(rows) - bandH(office, top));
      offer({ rows, w, top, x, extra: Math.max(0, x + w - office.w), grow });
      if (top && endOfRow(office, true) && office.hallW - w >= HALL_MIN_W) offer({ rows, w, top, x: office.hallW - w, extra: 0, grow, fromHall: true });
    }
  }
  const { rows, w, top, x, extra, grow, fromHall } = best;
  if (grow) deepen(office, top, grow);
  if (fromHall) {
    office.hallW = x;
    office.rooms.push(freshRoom(id, staff, true, x, w, rows));
    return;
  }
  const last = endOfRow(office, top), other = endOfRow(office, !top);
  if (extra) {
    if (other) other.w += extra;
    else if (!top) office.hallW += extra;
    office.w += extra;
  }
  if (last) last.w = x - last.x;
  else office.hallW = x;
  office.rooms.push(freshRoom(id, staff, top, x, office.w - x, rows));
}

function closeRoom(office, room) {
  const band = office.rooms.filter((r) => r.top === room.top).sort((a, b) => a.x - b.x), at = band.indexOf(room);
  office.rooms.splice(office.rooms.indexOf(room), 1);
  if (at > 0) band[at - 1].w += room.w;
  else if (room.top) office.hallW += room.w;
  else { band[1].x = room.x; band[1].w += room.w; }
}

function adjustOffice(office, groups) {
  for (const room of office.rooms) {
    const here = new Set((groups[room.id] || []).map((s) => s.id));
    for (const id of Object.keys(room.seats)) if (!here.has(id)) { delete room.seats[id]; delete room.items[id]; }
  }
  for (const [id, staff] of Object.entries(groups)) {
    const room = office.rooms.find((r) => r.id === id);
    if (room) for (const s of staff) if (!room.seats[s.id]) takeSeat(office, room, s);
  }
  for (const room of [...office.rooms]) if (room.id !== 'claude' && !groups[room.id]?.length) closeRoom(office, room);
  for (const [id, staff] of Object.entries(groups)) if (staff.length && !office.rooms.some((r) => r.id === id)) openRoom(office, id, staff);
}

// ---- turning the structure into coordinates ----

const roomY = (office, room) => (room.top ? 0 : office.topH + CORRIDOR_H);
const rowY = (office, room, row) => roomY(office, room) + WALL_H + ROW_TOP + row * ROW_H;

function seatsOf(office) {
  const seats = {};
  for (const room of office.rooms) {
    for (const [id, key] of Object.entries(room.seats)) {
      const [row, col] = slotOf(key), item = room.items[id], machine = item !== 'desk';
      const cx = room.ox + colX(col, room.air) + CELL_W / 2, top = rowY(office, room, row) + (col % 2 ? STAGGER : 0), y = top + SEAT.seatY;
      seats[id] = {
        x: machine ? cx + 24 : cx, y, dir: machine ? 'w' : 'n', room: room.id,
        item, itemX: machine ? cx - 22 : cx, itemY: top + (machine ? SEAT.machineY : SEAT.itemY),
        label: { x: cx - SEAT.labelW / 2, y: y + 3, w: SEAT.labelW, h: SEAT.labelH },
      };
    }
  }
  return seats;
}

function lanesOf(office) {
  const lanes = [], rows = [];
  const across = (y, x1, x2) => lanes.push({ x1, y1: y, x2, y2: y });
  const down = (x, y1, y2) => lanes.push({ x1: x, y1, x2: x, y2 });
  const hall = office.topH + CORRIDOR_H - 20;
  across(hall, 0, office.w - 24);
  across(HALL_LANE, 24, office.hallW - 24);
  for (const x of [NEST.x, BOARD.x + BOARD.w / 2, COUNCIL.x - 8]) down(x, HALL_LANE, hall);
  for (const room of office.rooms) {
    const door = room.ox + DOOR_X, first = rowY(office, room, 0) + ROW_LANE, last = rowY(office, room, lastRow(room)) + ROW_LANE;
    down(door, Math.min(hall, first), Math.max(hall, last));
    for (let row = 0; row <= lastRow(room); row++) {
      const y = rowY(office, room, row) + ROW_LANE, cols = Object.values(room.seats).map(slotOf).filter(([r]) => r === row).map(([, c]) => c);
      const end = room.ox + colX(Math.max(0, ...cols), room.air) + CELL_W - 14;
      across(y, door, end);
      rows.push({ room: room.id, y, x1: door, x2: end });
    }
  }
  return { lanes, rows };
}

function finish(office, workers, untidy = false) {
  const seats = seatsOf(office), { lanes, rows } = lanesOf(office), { topH, hallW } = office;
  for (const w of workers) if (isSeated(w) && !seats[w.id]) throw new Error('planOffice: a worker was left without a seat');
  const corridor = { x: 0, y: topH, w: office.w, h: CORRIDOR_H }, lobby = { x: 0, y: 0, w: hallW, h: topH };
  const yardY = HALL_LANE - 4;
  return {
    w: office.w,
    h: office.h,
    rooms: office.rooms.map((r) => {
      const y = roomY(office, r), h = bandH(office, r.top);
      return { id: r.id, name: DEPARTMENTS[r.id].name, x: r.x, y, w: r.w, h, wallH: WALL_H, door: { x: r.ox + DOOR_X, y: r.top ? y + h : y }, anchor: { x: r.ox, y } };
    }),
    corridors: [corridor, lobby],
    hall: {
      wallH: HALL_WALL_H, nest: NEST, board: BOARD, manager: MANAGER, memorizer: MEMORIZER, council: COUNCIL,
      yard: { ...YARD, y: yardY, h: topH + CORRIDOR_H - 8 - yardY },
    },
    entrance: { x: 0, y: topH + CORRIDOR_H - 20 },
    seats, lanes, rows, office, untidy,
  };
}

/**
 * Subagents get no seat. Everyone else does, or this throws. Beside rooms and seats the plan has:
 * `corridors[0]`, the hallway, and `corridors[1]`, the entrance hall above its left end, open towards it;
 * `hall`, what stands in that entrance hall: `board` on its wall, `nest` (the middle of the gate's foot),
 * `manager`, a patch of floor nobody else may use, `memorizer`, the floor of that machine, `council`, the floor of the council chamber, and `yard`, where subagents roam;
 * `lanes`, the centre lines people walk on, and `rows`, those that run along a row of desks.
 * `door` sits on the room's edge that touches the hallway: the back wall if door.y === room.y, else the front edge.
 * A room's `anchor` moves only when the room shifts with everything in it, not when it just gets wider.
 * With `previous`, nobody present moves within their room, unless the building is laid out afresh. That happens
 * once people have left it so empty that everyone is drawn much smaller than needed, or it has become very
 * lopsided. With `tidy: false` the first of those waits: `untidy` then says it is due.
 */
export function planOffice(workers, previous, { tidy = false } = {}) {
  const groups = groupByRoom(workers), seated = workers.filter(isSeated);
  if (previous) {
    const same = Object.keys(previous.seats).length === seated.length && seated.every((w) => previous.seats[w.id]);
    if (same && !(tidy && previous.untidy)) return previous;
  }
  const fresh = freshOffice(groups);
  if (!previous) return finish(fresh, workers);
  const office = copy(previous.office), present = new Set(seated.map((w) => w.id));
  adjustOffice(office, groups);
  const poor = () => {
    const size = sizeNextTo(office, fresh);
    return size < TIDY || (size < 0.95 && !within(office, ASPECT_WANTED));
  };
  const someoneLeft = previous.untidy || Object.keys(previous.seats).some((id) => !present.has(id));
  const untidy = someoneLeft && poor();
  if (untidy) trim(office);
  const due = untidy && poor();
  if ((due && tidy) || sizeNextTo(office, fresh) < CRAMPED || !within(office, ASPECT_LIMITS)) return finish(fresh, workers);
  return finish(office, workers, due);
}

// ---- free floor, for decoration ----

export const hits = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

export function itemRect(seat) {
  const { w, h } = FOOTPRINT[seat.item];
  return { x: seat.itemX - w / 2, y: seat.itemY - h, w, h };
}

export const personRect = (seat) => ({ x: seat.x - 20, y: seat.y - 48, w: 40, h: 48 });

/** The parts of the entrance hall that have a purpose of their own: gate, blackboard, manager, Memorizer, council chamber and roaming floor. */
export function hallParts({ hall: { nest, board, manager, memorizer, council, yard } }) {
  const down = yard.y;
  return [
    { x: nest.x - NEST_W / 2, y: nest.y - 44, w: NEST_W, h: down - nest.y + 44 },
    { x: board.x - 4, y: board.y - 4, w: board.w + 8, h: down - board.y + 4 },
    // With the wall above it, where a loudspeaker can hang.
    { x: manager.x, y: 0, w: manager.w, h: down },
    { x: memorizer.x, y: 0, w: memorizer.w, h: down },
    council,
    // Open floor between the Memorizer and the council, so that both stand free.
    { x: council.x - 14, y: memorizer.y, w: council.w + 28, h: council.y - memorizer.y },
    yard,
  ];
}

const keepClear = new WeakMap();

/** True when a rectangle of floor touches no desk, person, label, doorway or walking lane. */
export function isFree(plan, rect) {
  if (!keepClear.has(plan)) {
    const half = LANE / 2;
    keepClear.set(plan, [
      ...Object.values(plan.seats).flatMap((s) => [itemRect(s), personRect(s), s.label]),
      ...hallParts(plan),
      ...plan.rooms.map((r) => ({ x: r.door.x - DOOR_W / 2, y: r.door.y - 24, w: DOOR_W, h: r.door.y === r.y ? 24 + WALL_H : 48 })),
      ...plan.lanes.map((l) => ({ x: l.x1 - half, y: l.y1 - half, w: l.x2 - l.x1 + LANE, h: l.y2 - l.y1 + LANE })),
    ]);
  }
  return !keepClear.get(plan).some((k) => hits(k, rect));
}

// ---- walking ----

const graphs = new WeakMap();

function graphOf(plan) {
  if (graphs.has(plan)) return graphs.get(plan);
  const nodes = [];
  const index = new Map();
  const on = plan.lanes.map(() => new Set());
  const add = (x, y, i, j) => {
    const key = `${x},${y}`;
    if (!index.has(key)) index.set(key, nodes.push({ x, y, next: new Set() }) - 1);
    on[i].add(index.get(key));
    on[j].add(index.get(key));
  };
  const flat = (l) => l.y1 === l.y2;
  plan.lanes.forEach((a, i) => {
    if (!flat(a)) return;
    plan.lanes.forEach((b, j) => {
      if (!flat(b) && b.x1 >= a.x1 && b.x1 <= a.x2 && a.y1 >= b.y1 && a.y1 <= b.y2) add(b.x1, a.y1, i, j);
    });
  });
  const stops = on.map((set) => [...set].sort((a, b) => nodes[a].x - nodes[b].x || nodes[a].y - nodes[b].y));
  for (const list of stops) {
    for (let i = 1; i < list.length; i++) {
      nodes[list[i - 1]].next.add(list[i]);
      nodes[list[i]].next.add(list[i - 1]);
    }
  }
  const solid = Object.values(plan.seats).map(itemRect);
  const graph = { nodes, stops, solid };
  graphs.set(plan, graph);
  return graph;
}

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const span = (a, b) => ({ x: Math.min(a.x, b.x) - 1, y: Math.min(a.y, b.y) - 1, w: Math.abs(a.x - b.x) + 2, h: Math.abs(a.y - b.y) + 2 });

// The hallway and the entrance hall are one open space.
const boxAt = (plan, p) => plan.rooms.findIndex((r) => p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y < r.y + r.h);

// How a point joins the lanes. A seat leaves straight down, past its own name plate. Anywhere else
// takes the shortest clear way; a point caught inside furniture or a wall by a change of plan has
// no clear way, so it takes the shortest one.
function joinLanes(plan, p) {
  const { solid } = graphOf(plan);
  const seated = Object.values(plan.seats).some((s) => s.x === p.x && s.y === p.y);
  const home = boxAt(plan, p);
  let best = null;
  plan.lanes.forEach((l, lane) => {
    const q = { x: clamp(p.x, l.x1, l.x2), y: clamp(p.y, l.y1, l.y2) };
    if (seated && (q.x !== p.x || q.y < p.y)) return;
    for (const bend of [{ x: q.x, y: p.y }, { x: p.x, y: q.y }]) {
      const blocked = home !== boxAt(plan, q) || solid.some((r) => hits(r, span(p, bend)) || hits(r, span(bend, q)));
      const cost = Math.abs(p.x - q.x) + Math.abs(p.y - q.y) + (blocked ? 1e6 : 0);
      if (!best || cost < best.cost) best = { cost, lane, q, bend };
    }
  });
  if (!best) throw new Error(`findRoute: no lane reaches ${p.x},${p.y}`);
  return best;
}

function straighten(points) {
  const out = [];
  for (const p of points) {
    const a = out.at(-2);
    const b = out.at(-1);
    if (b && b.x === p.x && b.y === p.y) continue;
    if (a && ((a.x === b.x && b.x === p.x && (b.y - a.y) * (p.y - b.y) > 0) || (a.y === b.y && b.y === p.y && (b.x - a.x) * (p.x - b.x) > 0))) out.pop();
    out.push({ x: p.x, y: p.y });
  }
  return out;
}

export function findRoute(plan, from, to) {
  if (from.x === to.x && from.y === to.y) return [{ x: from.x, y: from.y }];
  const { nodes, stops } = graphOf(plan);
  const a = joinLanes(plan, from);
  const b = joinLanes(plan, to);
  const wrap = (middle) => straighten([from, a.bend, a.q, ...middle, b.q, b.bend, to]);
  if (a.lane === b.lane) return wrap([]);

  const length = (p, q) => Math.abs(p.x - q.x) + Math.abs(p.y - q.y);
  const beside = (j) => {
    const list = stops[j.lane];
    const before = list.filter((n) => nodes[n].x <= j.q.x && nodes[n].y <= j.q.y).at(-1);
    const after = list.find((n) => nodes[n].x >= j.q.x && nodes[n].y >= j.q.y);
    return [...new Set([before, after])].filter((n) => n !== undefined);
  };
  const goals = new Set(beside(b));
  const TURN = 10;
  const cost = new Map();
  const came = new Map();
  const open = [];
  const visit = (node, axis, c, prev) => {
    const key = node * 2 + axis;
    if (c >= (cost.get(key) ?? Infinity)) return;
    cost.set(key, c);
    came.set(key, prev);
    open.push({ key, node, axis, c });
  };
  const axisOf = (p, q) => (p.y === q.y ? 0 : 1);
  for (const n of beside(a)) visit(n, axisOf(a.q, nodes[n]), length(a.q, nodes[n]), null);
  let end = null;
  while (open.length) {
    let i = 0;
    for (let j = 1; j < open.length; j++) if (open[j].c < open[i].c) i = j;
    const at = open[i];
    open[i] = open.at(-1);
    open.pop();
    if (end && at.c >= end.c) break;
    if (at.c > cost.get(at.key)) continue;
    const here = nodes[at.node];
    if (goals.has(at.node)) {
      const c = at.c + length(here, b.q);
      if (!end || c < end.c) end = { c, key: at.key };
    }
    for (const n of here.next) {
      const axis = axisOf(here, nodes[n]);
      visit(n, axis, at.c + length(here, nodes[n]) + (axis === at.axis ? 0 : TURN), at.key);
    }
  }
  if (!end) throw new Error('findRoute: the lanes are not connected');
  const middle = [];
  for (let key = end.key; key !== null; key = came.get(key)) middle.unshift(nodes[key >> 1]);
  return wrap(middle);
}
