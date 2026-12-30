import { INK, RAMP, STATUS } from './palette.js';
import { ITEMS } from './furniture.js';
import { roomDecor, sconces, signRects, spaces } from './rooms.js';
import { lookOf } from './status.js';

const CELL = 2;

const surface = (w, h) => {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  return c;
};
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// Bubbles --------------------------------------------------------------------

const BUBBLE_W = 20, BUBBLE_H = 24;
const CHECK = [[0, 4], [1, 5], [2, 6], [3, 7], [4, 6], [5, 5], [6, 4], [7, 3], [8, 2]];

const pen = (c) => (color, x, y, w, h) => { c.fillStyle = color; c.fillRect(x, y, w, h); };

function buildBubble([shade, face, light], icon) {
  const c = surface(BUBBLE_W, BUBBLE_H), p = pen(c.getContext('2d'));
  p(INK, 2, 0, 16, 20); p(INK, 1, 1, 18, 18); p(INK, 0, 2, 20, 16);
  p(face, 2, 1, 16, 18); p(face, 1, 2, 18, 16);
  p(light, 2, 1, 16, 1); p(light, 1, 2, 1, 15); p(light, 2, 2, 2, 1); p(light, 2, 3, 1, 1);
  p(shade, 2, 17, 16, 2); p(shade, 17, 3, 2, 15); p(face, 16, 16, 1, 1);
  p(INK, 5, 19, 9, 1); p(INK, 6, 20, 7, 1); p(INK, 7, 21, 5, 1); p(INK, 8, 22, 3, 1); p(INK, 9, 23, 1, 1);
  p(shade, 6, 19, 7, 1); p(shade, 7, 20, 5, 1); p(shade, 8, 21, 3, 1); p(shade, 9, 22, 1, 1);
  icon(p);
  return c;
}

const BUBBLES = {
  waiting: () => buildBubble([RAMP.gold[2], RAMP.gold[3], RAMP.gold[4]], (p) => {
    p(INK, 8, 3, 4, 7); p(INK, 9, 10, 2, 2); p(INK, 8, 13, 4, 3);
    p(RAMP.gold[0], 8, 3, 1, 6); p(RAMP.gold[0], 8, 13, 1, 2);
  }),
  done: () => buildBubble([RAMP.paper[2], RAMP.paper[4], '#ffffff'], (p) => {
    for (const [x, y] of CHECK) p(RAMP.green[0], 5 + x, 5 + y, 3, 4);
    for (const [x, y] of CHECK) p(RAMP.green[2], 5 + x, 5 + y, 2, 3);
    p(RAMP.green[3], 13, 7, 2, 1); p(RAMP.green[3], 5, 9, 1, 1);
  }),
};
const bubbles = {};

function drawZ(g, x, y, size) {
  const p = pen(g);
  const strokes = (color, dx, dy, grow) => {
    p(color, x + dx, y + dy, size + grow, 2 + grow);
    for (let i = 2; i < size - 2; i++) p(color, x + size - 1 - i + dx, y + i + dy, 2 + grow, 1 + grow);
    p(color, x + dx, y + size - 2 + dy, size + grow, 2 + grow);
  };
  strokes(INK, -1, -1, 2);
  strokes(RAMP.plastic[4], 0, 0, 0);
}

// x is the centre and y the lowest pixel row: the tip of the tail, or the sleeper's head.
export function drawBubble(g, kind, x, y, t) {
  x = Math.round(x); y = Math.round(y);
  if (kind === 'asleep') {
    const beat = (t + (Math.abs(x * 7 + y * 3) % 40) / 10) / 4;
    for (let i = 0; i < 3; i++) {
      const life = (beat + i / 3) % 1, stage = Math.floor(life * 12);
      if (stage === 11) continue;
      const sway = [0, 1, 1, 0][stage % 4];
      drawZ(g, x + Math.floor(stage * 0.8) + sway, y - 7 - stage * 2, stage < 3 ? 6 : stage < 7 ? 7 : 9);
    }
    return;
  }
  if (!BUBBLES[kind]) throw new Error(`Unknown bubble: ${kind}`);
  const sprite = (bubbles[kind] ||= BUBBLES[kind]());
  const hop = kind === 'waiting' ? [0, 1, 3, 4, 3, 1, 0, 0, 0, 0][Math.floor(t * 9) % 10] : Math.floor(t) % 2;
  g.drawImage(sprite, x - BUBBLE_W / 2, y - BUBBLE_H + 1 - hop);
}

// Light ----------------------------------------------------------------------

// Hour, colour of the room light, colour of the light through a window.
const DAY = [
  [0, [146, 142, 192], [14, 22, 46]],
  [5, [146, 142, 192], [14, 22, 46]],
  [6.5, [196, 166, 186], [42, 24, 30]],
  [8, [240, 226, 220], [66, 46, 22]],
  [10.5, [252, 249, 242], [58, 50, 30]],
  [13, [255, 253, 248], [50, 46, 32]],
  [15.5, [252, 242, 226], [64, 48, 20]],
  [17.5, [234, 198, 178], [74, 38, 14]],
  [19, [186, 156, 184], [40, 20, 32]],
  [20.5, [146, 142, 192], [14, 22, 46]],
  [24, [146, 142, 192], [14, 22, 46]],
];

function skyAt(hour) {
  const i = DAY.findIndex(([h]) => h > hour), [h0, room0, sun0] = DAY[i - 1], [h1, room1, sun1] = DAY[i];
  const f = (hour - h0) / (h1 - h0), mix = (a, b) => a.map((v, n) => v + (b[n] - v) * f);
  const room = mix(room0, room1);
  return {
    room, sun: mix(sun0, sun1), dark: clamp((255 - room[1]) / 110, 0, 1),
    slant: hour > 5.5 && hour < 19.5 ? clamp((hour - 12.5) * 0.16, -0.9, 0.9) : 0.35,
  };
}

const SCREEN_LIGHT = {
  working: rgb(STATUS.working), waiting: rgb(STATUS.waiting), done: rgb(RAMP.green[3]),
  idle: rgb(RAMP.violet[3]), open: rgb(STATUS.open), holding: rgb(STATUS.open),
};
// Where furniture.js puts each monitor and its picture, from the item's top left corner.
const MONITOR = {
  desk: { body: [16, 0, 40, 29], picture: [20, 4, 32, 20] },
};
const GLOWS = new Set(['desk', 'server-rack', 'gpu-tower']);

function monitorBox(seat, part) {
  const { w, h } = ITEMS[seat.item], [x, y, bw, bh] = MONITOR[seat.item][part];
  return [Math.round(seat.itemX - w / 2) + x, Math.round(seat.itemY) - h + y, bw, bh];
}

// Adds a flat-stepped ellipse of light: bands go from the outside in.
function pool(map, cx, cy, rx, ry, color, bands, clip) {
  const x0 = Math.max(clip.x0, Math.floor((cx - rx) / CELL)), x1 = Math.min(clip.x1, Math.ceil((cx + rx) / CELL));
  const y0 = Math.max(clip.y0, Math.floor((cy - ry) / CELL)), y1 = Math.min(clip.y1, Math.ceil((cy + ry) / CELL));
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
    const d = Math.hypot(((x + 0.5) * CELL - cx) / rx, ((y + 0.5) * CELL - cy) / ry);
    if (d >= 1) continue;
    add(map, x, y, color, bands[Math.min(bands.length - 1, Math.floor((1 - d) * bands.length))]);
  }
}

// Ceiling light over a whole room, stepping down towards the walls.
function wash(map, box, color, bands) {
  const reach = Math.min(box.x1 - box.x0, box.y1 - box.y0) * 0.09;
  for (let y = box.y0; y < box.y1; y++) for (let x = box.x0; x < box.x1; x++) {
    const ex = Math.min(x - box.x0, box.x1 - 1 - x), ey = Math.min(y - box.y0, box.y1 - 1 - y), corner = bands.length * reach;
    const d = corner - Math.hypot(Math.max(0, corner - ex), Math.max(0, corner - ey));
    add(map, x, y, color, bands[clamp(Math.floor(d / reach), 0, bands.length - 1)]);
  }
}

function add(map, x, y, color, k) {
  const i = (y * map.w + x) * 3;
  map.v[i] += color[0] * k; map.v[i + 1] += color[1] * k; map.v[i + 2] += color[2] * k;
}

function fill(map, box, color) {
  for (let y = box.y0; y < box.y1; y++) for (let x = box.x0; x < box.x1; x++) {
    const i = (y * map.w + x) * 3;
    map.v[i] = color[0]; map.v[i + 1] = color[1]; map.v[i + 2] = color[2];
  }
}

const cells = (map, r) => ({
  x0: clamp(Math.floor(r.x / CELL), 0, map.w), y0: clamp(Math.floor(r.y / CELL), 0, map.h),
  x1: clamp(Math.ceil((r.x + r.w) / CELL), 0, map.w), y1: clamp(Math.ceil((r.y + r.h) / CELL), 0, map.h),
});

function toCanvas(map, clear) {
  const c = surface(map.w, map.h), ctx = c.getContext('2d'), image = ctx.createImageData(map.w, map.h), px = image.data;
  for (let i = 0, j = 0; i < map.v.length; i += 3, j += 4) {
    px[j] = map.v[i]; px[j + 1] = map.v[i + 1]; px[j + 2] = map.v[i + 2];
    px[j + 3] = clear && !(px[j] || px[j + 1] || px[j + 2]) ? 0 : 255;
  }
  ctx.putImageData(image, 0, 0);
  return c;
}

// What shines in the dark: how far up the light sits as a share of its height, how wide it reaches, and its colour.
const LAMPS = {
  lamp: { up: 0.7, reach: 46, shine: [54, 34, 8] },
  fireplace: { up: 0.2, reach: 66, shine: [58, 25, 6] },
  'culture-tank': { up: 0.5, reach: 48, shine: [6, 52, 40] },
  softbox: { up: 0.75, reach: 50, shine: [22, 20, 15] },
};
// Every department burns its own lamps in the evening, and paints even daylight a little.
const MOOD = {
  codex: { lamp: [54, 92, 74], day: [0.95, 1, 0.99] },
  opencode: { lamp: [128, 94, 46], day: [1, 0.96, 0.91] },
  models: { lamp: [52, 66, 76], day: [0.84, 0.92, 1] },
  images: { lamp: [98, 88, 56], day: [1, 1, 1] },
  far: { lamp: [84, 104, 62], day: [0.96, 1, 0.95] },
  apps: { lamp: [78, 48, 62], day: [0.98, 0.95, 1] },
  claude: { lamp: [110, 74, 18], day: [1, 0.97, 0.9] },
};
const HALL_LAMP = [92, 74, 38];

const roomAt = (plan, x, y) => spaces(plan).find((r) => x >= r.x && x < r.x + r.w && y >= r.y && y <= r.y + r.h);

function survey(plan) {
  const found = { windows: [], lamps: [] };
  for (const d of roomDecor(plan)) {
    const room = roomAt(plan, d.x, d.y);
    if (d.name === 'wall-window' && room) found.windows.push({ ...d, room });
    else if (LAMPS[d.name]) {
      if (d.opts?.on !== false) found.lamps.push({ ...d, room });
    }
  }
  return found;
}

const SHAFT = [[0.62, 1], [0.84, 0.6], [1, 0.3]];

function shaft(map, win, sky, k) {
  const { room } = win, clip = cells(map, { x: room.x, y: room.y + room.wallH, w: room.w, h: room.h - room.wallH });
  const wide = Math.floor((ITEMS['wall-window'].w - 6) / CELL), left = Math.round(win.x / CELL - wide / 2);
  const long = Math.min(Math.round(76 / CELL), Math.floor((clip.y1 - clip.y0) * 0.7)), mid = wide >> 1;
  for (let dy = 0; dy < long; dy++) {
    const level = SHAFT.find(([end]) => dy / long < end)[1], bar = dy === Math.round(long * 0.4);
    const start = left + Math.round((dy + 6) * sky.slant);
    for (let dx = -2; dx < wide + 2; dx++) {
      const x = start + dx, y = clip.y0 + dy;
      if (x < clip.x0 || x >= clip.x1) continue;
      const shadow = dx < 0 || dx >= wide || dx === mid || bar;
      add(map, x, y, sky.sun, k * level * (shadow ? 0.35 : 1));
    }
  }
}

function enlarge(small, plan) {
  const c = surface(plan.w, plan.h), ctx = c.getContext('2d');
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(small, 0, 0, small.width * CELL, small.height * CELL);
  return c;
}

// A lit screen makes its own light, and the signs must stay readable, so the dark leaves both alone.
function spareLit(shade, plan, screens) {
  const c = enlarge(shade, plan), ctx = c.getContext('2d');
  ctx.fillStyle = '#ffffff';
  for (const { x, y, w, h } of signRects(plan)) ctx.fillRect(x, y, w, h);
  for (const [seat] of screens) if (MONITOR[seat.item]) ctx.fillRect(...monitorBox(seat, 'picture'));
  return c;
}

function buildLight(plan, lights, sky, dim) {
  const w = Math.ceil(plan.w / CELL), h = Math.ceil(plan.h / CELL);
  const shade = { w, h, v: new Float32Array(w * h * 3).fill(255) };
  const shine = { w, h, v: new Float32Array(w * h * 3) };
  const everywhere = { x0: 0, y0: 0, x1: w, y1: h };

  for (const c of plan.corridors) fill(shade, cells(shade, c), sky.room);
  for (const r of plan.rooms) fill(shade, cells(shade, r), sky.room.map((v, i) => v * MOOD[r.id].day[i] * (dim.has(r.id) ? [0.6, 0.64, 0.76][i] + 0.12 * sky.dark : 1)));

  if (sky.dark > 0.1) {
    const k = sky.dark, [hallway, lobby] = plan.corridors;
    const lamps = Math.max(1, Math.round(hallway.w / 150));
    for (let i = 0; i < lamps; i++) pool(shade, hallway.x + (hallway.w * (i + 0.5)) / lamps, hallway.y + hallway.h - 20, 70, 30, HALL_LAMP, [0.16 * k, 0.32 * k, 0.48 * k], cells(shade, hallway));
    const inside = cells(shade, lobby), floor = cells(shade, { ...lobby, y: plan.hall.wallH, h: lobby.h + hallway.h - plan.hall.wallH });
    for (const { x, y } of sconces(plan)) {
      pool(shade, x, y, 54, 50, HALL_LAMP, [0.22 * k, 0.45 * k, 0.75 * k, 1.05 * k], { ...inside, y1: floor.y0 });
      pool(shine, x, y, 26, 24, [60, 40, 12], [0.25 * k, 0.55 * k, 0.9 * k], inside);
    }
    const over = Math.max(2, Math.round(lobby.w / 210));
    for (let i = 0; i < over; i++) pool(shade, lobby.x + (lobby.w * (i + 0.5)) / over, plan.hall.wallH + (lobby.h - plan.hall.wallH) * 0.56, 102, 76, HALL_LAMP, [0.14 * k, 0.28 * k, 0.42 * k, 0.56 * k], floor);
    for (const r of plan.rooms) {
      if (dim.has(r.id)) continue;
      wash(shade, cells(shade, r), MOOD[r.id].lamp, [0, 0.18 * k, 0.36 * k, 0.52 * k]);
    }
    for (const l of lights.lamps) {
      if (l.room && dim.has(l.room.id)) continue;
      const { up, reach, shine: color } = LAMPS[l.name], clip = l.room ? cells(shade, l.room) : everywhere, y = l.y - ITEMS[l.name].h * up;
      pool(shade, l.x, y, reach, reach * 0.82, color.map((v) => v * 1.8), [0.4 * k, 0.65 * k, 0.9 * k], clip);
      pool(shine, l.x, y, reach * 0.87, reach * 0.7, color, [0.2 * k, 0.45 * k, 0.8 * k], clip);
    }
  }
  for (const win of lights.windows) shaft(shine, win, sky, dim.has(win.room.id) ? 0.5 : 1);
  const sun = enlarge(toCanvas(shine, true), plan), ctx = sun.getContext('2d');
  for (const seat of Object.values(plan.seats)) if (MONITOR[seat.item]) ctx.clearRect(...monitorBox(seat, 'body'));
  return { shade: toCanvas(shade, false), shine: sun };
}

const glows = {};

function glowOf(kind, item) {
  const key = `${kind}|${item}`;
  if (glows[key]) return glows[key];
  const w = 42, h = 32, map = { w, h, v: new Float32Array(w * h * 3) };
  pool(map, w, h, w, h, SCREEN_LIGHT[kind], [0.07, 0.15, 0.25, 0.32], { x0: 0, y0: 0, x1: w, y1: h });
  const canvas = enlarge(toCanvas(map, true), { w: w * CELL, h: h * CELL }), rise = Math.round(ITEMS[item].h * (MONITOR[item] ? 0.58 : 0.5));
  if (MONITOR[item]) {
    const [x, y, bw, bh] = MONITOR[item].body;
    canvas.getContext('2d').clearRect(w - ITEMS[item].w / 2 + x, h + rise - ITEMS[item].h + y, bw, bh);
  }
  return (glows[key] = { canvas, rise });
}

function dust(g, windows, sky, dim, t) {
  g.fillStyle = `rgb(${sky.sun.map((v) => Math.round(v * 1.3)).join(',')})`;
  windows.forEach((win, n) => {
    if (dim.has(win.room.id)) return;
    const wide = ITEMS['wall-window'].w - 12, top = win.room.y + win.room.wallH;
    for (let i = 0; i < 4; i++) {
      const seed = n * 17 + i * 29, down = (seed * 7 + t * (2 + (seed % 3))) % 48;
      const x = win.x - wide / 2 + ((seed * 13 + Math.sin(t * 0.4 + seed) * 5 + wide) % wide) + (down + 12) * sky.slant;
      g.fillRect(Math.round(x), Math.round(top + down), 1, 1);
    }
  });
}

let planSeen = null, planKey = '', lights = null, lightKey = '', layers = null, screenKey = '', shade = null;

export function drawLight(g, plan, workers, t, hour) {
  if (!(hour >= 0 && hour < 24)) throw new Error(`Hour out of range: ${hour}`);
  if (plan !== planSeen) {
    const key = JSON.stringify([plan.w, plan.h, plan.rooms, plan.corridors, plan.seats]);
    if (key !== planKey) { lights = survey(plan); lightKey = ''; planKey = key; }
    planSeen = plan;
  }
  const now = Date.now(), awake = new Set(), screens = [];
  for (const w of workers) {
    const seat = plan.seats[w.id];
    if (!seat) continue;
    const screen = lookOf(w, now);
    if (screen === 'asleep') continue;
    awake.add(seat.room);
    screens.push([seat, screen]);
  }
  const litKey = screens.map(([seat]) => `${seat.itemX},${seat.itemY}`).join();
  const dim = new Set(plan.rooms.map((r) => r.id).filter((id) => !awake.has(id)));
  const slot = Math.floor(hour * 6) / 6, sky = skyAt(slot), key = `${slot}|${[...dim].join()}`;
  if (key !== lightKey) { layers = buildLight(plan, lights, sky, dim); lightKey = key; screenKey = null; }
  if (litKey !== screenKey) { shade = spareLit(layers.shade, plan, screens); screenKey = litKey; }

  g.save();
  g.imageSmoothingEnabled = false;
  g.globalCompositeOperation = 'multiply';
  g.drawImage(shade, 0, 0);
  g.globalCompositeOperation = 'lighter';
  g.drawImage(layers.shine, 0, 0);
  if (sky.dark < 0.7) dust(g, lights.windows, sky, dim, t);
  const base = 0.25 + 0.75 * sky.dark;
  for (const [seat, screen] of screens) {
    if (!GLOWS.has(seat.item)) continue;
    const { canvas, rise } = glowOf(screen, seat.item);
    const beat = screen === 'waiting' ? (Math.floor(t * 2) % 2 ? 1 : 0.5) : screen === 'working' ? 1 - 0.12 * (Math.floor(t * 4 + seat.x) % 3) : 0.75;
    g.globalAlpha = base * beat;
    g.drawImage(canvas, Math.round(seat.itemX) - canvas.width / 2, Math.round(seat.itemY) - rise - canvas.height / 2);
  }
  g.restore();
}
