// The manager is a large owl in a suit. Positions are art pixels: x is the centre, y the ground line, as in office.js.
import { Pixels } from './cast-kit.js';

const INK = '#1d1621', PAPER = '#f4f1de', RED = '#c8354a', GOLD = '#d99a2b';
const SUIT = '#41404f', SUIT_DARK = '#2b2936', SUIT_LIGHT = '#6a687c';
const FEATHER = '#8a5c3c', FEATHER_DARK = '#5a3826', FEATHER_LIGHT = '#b98558', FACE = '#f0dcb2';
const W = 40, H = 45, FOOT = 43;
const SOUND_SPEED = 240, LOOK_SECONDS = 1.8;

export const MANAGER = { w: 32, h: 41 };
export const CORNER = { w: 100, h: 60, manager: { x: 66, y: 51 }, speaker: { x: 24, y: 58 }, mouth: { x: 66, y: 30 }, horn: { x: 13, y: 21 } };
export const SOUND_SECONDS = 2.4;

const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const beat = (t, rate, count) => (still ? 0 : Math.floor(t * rate) % count);
const clamp = (v, low, high) => Math.min(high, Math.max(low, v));
const brush = (g, x, y) => (color, a, b, w, h) => { g.fillStyle = color; g.fillRect(Math.round(x) + a, Math.round(y) + b, w, h); };

function outlined(w, h, draw) {
  const px = new Pixels(w, h);
  draw((color, x, y, rw, rh) => px.rect(x, y, rw, rh, color));
  return px.outline().canvas();
}

function figure(r, { gaze, shut, open, arm, bob }) {
  const both = (color, x, y, w, h) => { r(color, x, y, w, h); r(color, W - x - w, y, w, h); };
  both(SUIT_DARK, 13, 36, 6, 4); both('#3a2620', 12, 40, 7, 3);

  r(SUIT, 11, 24, 18, 1); r(SUIT, 9, 25, 22, 12); both(SUIT_LIGHT, 10, 24, 4, 1); r(SUIT_DARK, 9, 35, 22, 2); r(SUIT_LIGHT, 9, 26, 1, 9); r(SUIT_DARK, 29, 26, 2, 9);
  r(PAPER, 15, 24, 10, 3); r(PAPER, 16, 27, 8, 2); r(PAPER, 17, 29, 6, 2); r(PAPER, 18, 31, 4, 1);
  both(SUIT_LIGHT, 13, 25, 2, 3); both(SUIT_LIGHT, 14, 28, 2, 2); both(SUIT_LIGHT, 15, 30, 2, 2); both(SUIT_LIGHT, 17, 32, 2, 1);
  r(GOLD, 18, 24, 4, 2); r('#a86c22', 19, 26, 2, 2); r(GOLD, 18, 28, 4, 3); r(GOLD, 19, 31, 2, 1); r('#ffe9a8', 18, 28, 1, 2);
  r(INK, 19, 33, 1, 4); r(GOLD, 21, 34, 1, 1); r(PAPER, 26, 29, 3, 1); r(PAPER, 27, 28, 1, 1);
  for (const x of [11, 13, 28]) r(SUIT_LIGHT, x, 31, 1, 4);

  const sleeve = (x) => { r(SUIT, x, 26, 4, 8); r(SUIT_DARK, x === 6 ? 9 : 30, 27, 1, 8); r(PAPER, x, 34, 4, 1); r(FEATHER, x, 35, 4, 3); };
  sleeve(6);
  if (arm === 'down') sleeve(30);

  const h = (color, x, y, w, rh) => both(color, x, y + bob, w, rh);
  h(FEATHER_DARK, 7, 2, 2, 3); h(FEATHER_DARK, 8, 4, 4, 3); h(FEATHER, 9, 5, 5, 3); h(FEATHER, 11, 7, 9, 1);
  h(FEATHER, 9, 8, 11, 13); h(FEATHER, 10, 21, 10, 2); h(FEATHER_DARK, 9, 18, 2, 3); h(FEATHER_DARK, 11, 22, 9, 1);
  h(FEATHER_LIGHT, 17, 7, 3, 1); h(FEATHER_LIGHT, 19, 8, 1, 3);
  // The light comes from the top left.
  r(FEATHER_LIGHT, 9, 5 + bob, 1, 3); r(FEATHER_LIGHT, 9, 9 + bob, 1, 8); r(FEATHER_LIGHT, 7, 2 + bob, 1, 2); r(FEATHER_DARK, 30, 9 + bob, 1, 11); r(FEATHER_DARK, 28, 20 + bob, 2, 2);
  h(FACE, 12, 10, 7, 10); h(FACE, 11, 11, 9, 8);
  r('#d2b382', 27, 18 + bob, 1, 1); r('#d2b382', 21, 19 + bob, 7, 1); r('#fff0cf', 12, 11 + bob, 1, 1); r('#fff0cf', 11, 12 + bob, 1, 3);
  if (shut) h(INK, 12, 15, 6, 1);
  else {
    h('#eda63a', 12, 12, 6, 6); h(FACE, 12, 12, 1, 1); h(FACE, 17, 12, 1, 1); h(FACE, 12, 17, 1, 1); h(FACE, 17, 17, 1, 1);
    for (const x of [13, 23]) { r(INK, x + gaze[0], 13 + gaze[1] + bob, 4, 4); r('#ffffff', x + gaze[0], 13 + gaze[1] + bob, 1, 1); }
  }
  h(FEATHER_DARK, 10, 9, 4, 2); h(FEATHER_DARK, 13, 10, 4, 2); h(FEATHER_DARK, 16, 11, 3, 2);
  if (arm === 'chin') { r(FEATHER_DARK, 23, 8 + bob, 7, 1); r(FACE, 24, 10 + bob, 3, 1); }
  r('#e9853a', 18, 15 + bob, 4, 3); r('#ffb25c', 18, 15 + bob, 1, 3);
  if (open) { r('#571f30', 18, 18 + bob, 4, 2); r('#c4652a', 18, 20 + bob, 4, 1); } else r('#c4652a', 19, 18 + bob, 2, 2);

  if (arm === 'up' || arm === 'wave') {
    const lift = arm === 'wave' ? 2 : 0;
    r(SUIT, 29, 26, 5, 4); r(SUIT, 32, 21 - lift, 4, 8); r(SUIT_LIGHT, 32, 22 - lift, 1, 5); r(PAPER, 32, 20 - lift, 4, 1);
    r(FEATHER, 32, 16 - lift, 4, 4); r(FEATHER, 31, 17 - lift, 1, 2); r(FEATHER_LIGHT, 33, 15 - lift, 2, 2);
  } else if (arm === 'chin') {
    r(SUIT, 29, 26, 4, 7); r(SUIT, 25, 29, 6, 4); r(SUIT_DARK, 25, 32, 8, 1); r(PAPER, 24, 26, 4, 1); r(SUIT, 24, 27, 5, 3);
    r(FEATHER, 23, 21 + bob, 5, 5 - bob); r(FEATHER_LIGHT, 23, 21 + bob, 3, 1); r(INK, 22, 22 + bob, 1, 4 - bob);
  }
}

const frames = new Map();
function frame(mood, t) {
  const look = { gaze: [0, 0], shut: !still && t % 4.6 > 4.45, open: false, arm: 'down', bob: 0 };
  if (mood === 'thinking') Object.assign(look, { arm: 'chin', gaze: [beat(t, 0.7, 2), -1] });
  else if (mood === 'talking') Object.assign(look, { open: still || beat(t, 7, 5) % 2 === 0, arm: beat(t, 2.5, 2) ? 'wave' : 'up', bob: beat(t, 5, 2) });
  else Object.assign(look, { gaze: [[0, 0, -1, 0, 0, 1][beat(t, 0.6, 6)], 0], bob: beat(t, 0.8, 2) });
  const key = JSON.stringify(look);
  if (!frames.has(key)) frames.set(key, outlined(W, H, (r) => figure(r, look)));
  return frames.get(key);
}

function balloon(r, x, y, w, h) {
  r(INK, x + 1, y, w - 2, h); r(INK, x, y + 1, w, h - 2); r(PAPER, x + 1, y + 1, w - 2, h - 2);
}

export function drawManager(g, x, y, t, mood = 'idle') {
  if (!['idle', 'thinking', 'talking'].includes(mood)) throw new Error(`Unknown manager mood: ${mood}`);
  const r = brush(g, x, y);
  r('rgba(20,12,26,.3)', -13, -1, 26, 3);
  g.drawImage(frame(mood, t), Math.round(x) - W / 2, Math.round(y) - FOOT);
  if (mood === 'idle') return;
  balloon(r, 16, -45, 17, 11);
  if (mood === 'thinking') {
    r(INK, 14, -35, 4, 4); r(PAPER, 15, -34, 2, 2);
    const lit = still ? 2 : beat(t, 3, 4);
    for (let i = 0; i < 3; i++) r(i < lit ? SUIT : '#cfc6b4', 19 + i * 4, -41, 3, 3);
  } else {
    r(INK, 16, -36, 5, 3); r(PAPER, 17, -36, 3, 2);
    const n = still ? 11 : beat(t, 9, 14);
    r(SUIT, 19, -42, Math.min(11, n + 2), 1); if (n > 5) r(SUIT, 19, -39, n - 4, 1);
  }
}

export function drawManagerDesk(g, x, y) {
  const r = brush(g, x, y);
  r('rgba(20,12,26,.3)', -29, 0, 59, 2);
  r(INK, -29, -17, 58, 18); r('#8e3a48', -28, -16, 56, 5); r('#b5505f', -28, -16, 56, 1);
  r('#571f30', -28, -11, 56, 11); r('#6f2a3b', -26, -9, 13, 7); r('#6f2a3b', 13, -9, 13, 7); r(GOLD, -21, -6, 3, 1); r(GOLD, 18, -6, 3, 1);
  r(INK, -11, -11, 22, 9); r(GOLD, -10, -10, 20, 7); r('#ffe9a8', -10, -10, 20, 1);
  r('#4a2f24', -7, -8, 14, 1); r('#4a2f24', -5, -6, 10, 1);
  r(INK, -25, -20, 13, 7); r(PAPER, -24, -19, 11, 5); r('#b9ac93', -22, -18, 7, 1); r('#b9ac93', -22, -16, 5, 1);
  r(INK, 16, -22, 8, 9); r(INK, 23, -20, 3, 5); r(PAPER, 17, -21, 6, 7); r(RED, 17, -18, 6, 2);
}

const WAVES = [
  [[-16, -39, 2, 5], [-15, -41, 2, 2], [-15, -34, 2, 2]],
  [[-20, -41, 2, 9], [-19, -44, 2, 3], [-19, -32, 2, 3], [-18, -45, 2, 1], [-18, -29, 2, 1]],
  [[-24, -43, 2, 13], [-23, -47, 2, 4], [-23, -30, 2, 4], [-22, -49, 2, 2], [-22, -26, 2, 2]],
];

// The horn faces the desks on the left. Pass 'e' to mirror it.
export function drawLoudspeaker(g, x, y, t, on = false, dir = 'w') {
  const base = brush(g, x, y), r = (c, a, b, w, h) => base(c, dir === 'e' ? -a - w : a, b, w, h), shake = on ? beat(t, 16, 2) : 0;
  r('rgba(20,12,26,.3)', -8, 0, 17, 2);
  r(INK, -7, -4, 15, 5); r('#59606f', -6, -3, 13, 3); r('#8790a1', -6, -3, 13, 1);
  r(INK, -2, -33, 5, 30); r('#8790a1', -1, -32, 3, 29); r('#bcc4d0', -1, -32, 1, 29);
  const h = (c, a, b, w, z) => r(c, a - shake, b, w, z);
  h(INK, 5, -42, 7, 11); h('#59606f', 6, -41, 5, 9); h('#8790a1', 6, -41, 5, 2);
  h(INK, 0, -42, 6, 11); h('#b5505f', 0, -41, 5, 9); h('#d9737d', 0, -41, 5, 2);
  h(INK, -4, -44, 5, 15); h('#b5505f', -4, -43, 4, 13); h('#d9737d', -4, -43, 4, 2); h('#8e3a48', -4, -32, 4, 2);
  h(INK, -8, -47, 5, 21); h('#b5505f', -7, -46, 3, 19); h('#d9737d', -7, -46, 3, 2); h('#8e3a48', -7, -29, 3, 2);
  h(INK, -12, -49, 5, 25); h(PAPER, -11, -48, 3, 23); h('#571f30', -10, -45, 2, 17); h(GOLD, -10, -39, 2, 5);
  if (!on) return;
  const front = still ? 2 : beat(t, 7, 4);
  WAVES.forEach((marks, i) => { if (still || i === front || i === front - 1) for (const m of marks) r(i === front ? '#ffffff' : '#e3d6c4', ...m); });
}

// Everything together in 100 by 60 pixels. x, y is the top left corner; CORNER holds the anchors inside it.
export function drawManagerCorner(g, x, y, t, { mood = 'idle', on = false } = {}) {
  drawManager(g, x + CORNER.manager.x, y + CORNER.manager.y, t, mood);
  drawManagerDesk(g, x + CORNER.manager.x, y + 58);
  drawLoudspeaker(g, x + CORNER.speaker.x, y + CORNER.speaker.y, t, on);
}

export function managerPortrait(mood = 'idle') {
  const c = document.createElement('canvas');
  c.width = 32; c.height = 34;
  c.getContext('2d').drawImage(frame(mood, 0), -4, -1);
  return c;
}

export const messageSeconds = (from, to) => clamp(Math.hypot(to.x - from.x, to.y - from.y) / 190, 0.7, 2);

export function messageAt(from, to, progress) {
  const p = still ? 1 : clamp(progress, 0, 1), s = p * p * (3 - 2 * p), far = Math.hypot(to.x - from.x, to.y - from.y);
  return { x: from.x + (to.x - from.x) * s, y: from.y + (to.y - from.y) * s - Math.sin(s * Math.PI) * Math.min(26, far * 0.2) };
}

// progress runs 0 to 1. The bubble sits centred above the point, so aim at the head of the agent at the desk.
export function drawMessage(g, from, to, progress) {
  if (progress < 0 || progress > 1) return;
  if (!still) for (let i = 3; i > 0; i--) {
    const at = progress - i * 0.045;
    if (at <= 0) continue;
    const p = messageAt(from, to, at), size = 4 - i;
    brush(g, p.x, p.y)(PAPER, 0, -6, size, size);
  }
  const p = messageAt(from, to, progress), r = brush(g, p.x, p.y);
  balloon(r, -8, -13, 16, 11);
  r(INK, -2, -3, 5, 2); r(PAPER, -1, -3, 3, 1); r(INK, -1, -1, 3, 1);
  r(SUIT, -5, -10, 10, 1); r(SUIT, -5, -8, 8, 1); r(SUIT, -5, -6, 5, 1);
}

// A small letter on a stick: a message arrived here. rise runs 0 to 1 while it goes up. x, y is above the head.
export function drawGotIt(g, x, y, rise) {
  const r = brush(g, x, y + (still ? 0 : Math.round((1 - rise) * 8)));
  r(INK, -1, -5, 3, 6); r(FEATHER_LIGHT, 0, -5, 1, 5);
  r(INK, -11, -19, 23, 15); r(PAPER, -10, -18, 21, 13); r('#cfc6b4', -10, -6, 21, 1);
  for (let i = 0; i < 7; i++) { r(SUIT, -10 + i, -18 + i, 2, 1); r(SUIT, 9 - i, -18 + i, 2, 1); }
  r(RED, -1, -12, 3, 3);
}

// seconds is the time since the speaker sounded. Returns null for an agent who has not heard it yet or has gone back to work.
export function lookUp(speaker, agent, seconds) {
  const age = seconds - Math.hypot(agent.x - speaker.x, agent.y - speaker.y) / SOUND_SPEED;
  if (!(age >= 0 && age < LOOK_SECONDS)) return null;
  return { dir: speaker.x >= agent.x ? 'e' : 'w', lift: still || age > 0.3 ? 0 : Math.round(Math.sin((age / 0.3) * Math.PI) * 4), age };
}

// headY is the top of the agent's sprite.
export function drawLookUp(g, x, headY, look) {
  if (!look) return;
  const r = brush(g, x, headY - look.lift), up = still ? 0 : Math.floor(look.age * 6) % 2;
  const ticks = [[-1, -8, 2, 5], [-7, -7, 2, 2], [-6, -5, 2, 2], [5, -7, 2, 2], [4, -5, 2, 2]];
  for (const [a, b, w, h] of ticks) r(INK, a - 1, b - 1 - up, w + 2, h + 2);
  for (const [a, b, w, h] of ticks) r(PAPER, a, b - up, w, h);
}
