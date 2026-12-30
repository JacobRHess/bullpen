import { DEPARTMENTS, INK, RAMP, SHADOW } from './palette.js';
import { ITEMS } from './furniture.js';
import { paintChamber } from './council-art.js';
import { hallParts, hits as touch, isFree } from './layout.js';

const { wood, darkwood, metal, plastic, paper, green, red, blue, gold, clay, teal, violet } = RAMP;
const DOOR_W = 32, SIGN_H = 20, EDGE = 4;

// Drawing helpers -------------------------------------------------------------

const px = (c, color, x, y, w, h) => { c.fillStyle = color; c.fillRect(x, y, w, h); };

function rand(...parts) {
  let h = 2166136261;
  for (const p of parts) h = Math.imul(h ^ (p | 0), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822519);
  h = Math.imul(h ^ (h >>> 13), 3266489917);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}
const pick = (list, ...parts) => list[Math.floor(rand(...parts) * list.length)];
const seedOf = (text) => [...text].reduce((n, ch) => (Math.imul(n, 31) + ch.charCodeAt(0)) | 0, 7);

const mixes = new Map();
function mix(a, b, t) {
  const key = `${a}${b}${t}`;
  if (!mixes.has(key)) mixes.set(key, blend(a, b, t));
  return mixes.get(key);
}

function blend(a, b, t) {
  const at = (hex, i) => parseInt(hex.slice(i, i + 2), 16);
  return `#${[1, 3, 5].map((i) => Math.round(at(a, i) + (at(b, i) - at(a, i)) * t).toString(16).padStart(2, '0')).join('')}`;
}

function clipped(c, { x, y, w, h }, draw) {
  c.save();
  c.beginPath();
  c.rect(x, y, w, h);
  c.clip();
  draw();
  c.restore();
}

function framed(c, x, y, w, h, fill, light, dark) {
  px(c, INK, x - 1, y - 1, w + 2, h + 2);
  px(c, fill, x, y, w, h);
  px(c, light, x, y, w, 1);
  px(c, dark, x, y + h - 1, w, 1);
}

// Each row of a bitmap is a string; every letter picks a colour from `colors`.
function bitmap(c, rows, x, y, colors) {
  rows.forEach((row, j) => [...row].forEach((ch, i) => { if (colors[ch]) px(c, colors[ch], x + i, y + j, 1, 1); }));
}

function blob(c, color, cx, cy, r, squash = 0.7) {
  const ry = Math.max(1, Math.round(r * squash));
  for (let j = -ry; j <= ry; j++) {
    const half = Math.round(r * Math.sqrt(1 - (j / (ry + 0.5)) ** 2));
    px(c, color, cx - half, cy + j, half * 2 + 1, 1);
  }
}

// Floors ----------------------------------------------------------------------

const eachCell = (box, w, h, draw) => {
  for (let j = 0; j * h < box.h; j++) for (let i = 0; i * w < box.w; i++) draw(box.x + i * w, box.y + j * h, i, j);
};

function timberFloor(c, box, s) {
  const tones = [0.14, 0.2, 0.26, 0.32].map((t) => mix(wood[1], wood[2], t));
  const seam = mix(wood[0], wood[1], 0.45);
  for (let row = 0; row * 10 < box.h; row++) {
    const y = box.y + row * 10;
    let x = box.x - Math.floor(rand(s, row) * 70);
    for (let i = 0; x < box.x + box.w; i++) {
      const w = 58 + Math.floor(rand(s, row, i, 1) * 60), tone = pick(tones, s, row, i, 2);
      px(c, tone, x, y, w, 10);
      px(c, mix(tone, wood[3], 0.1), x + 1, y, w - 1, 1);
      px(c, seam, x, y + 9, w, 1);
      px(c, seam, x, y, 1, 10);
      const grain = mix(tone, wood[0], 0.13);
      for (let k = 0; k < 2; k++) {
        const gx = x + 5 + Math.floor(rand(s, row, i, k, 3) * (w - 30));
        px(c, grain, gx, y + 2 + k * 2, 8 + Math.floor(rand(s, row, i, k, 4) * 16), 1);
      }
      if (rand(s, row, i, 5) < 0.07) {
        const kx = x + 14 + Math.floor(rand(s, row, i, 6) * (w - 28));
        px(c, grain, kx - 2, y + 3, 7, 4);
        px(c, tone, kx - 1, y + 4, 5, 2);
        px(c, wood[0], kx, y + 4, 3, 2);
      }
      x += w;
    }
  }
}

function labFloor(c, box, s) {
  const base = mix(teal[1], metal[4], 0.55), grout = mix(base, teal[0], 0.2);
  eachCell(box, 24, 24, (x, y, i, j) => {
    const tone = mix(base, (i + j) % 2 ? metal[4] : teal[1], 0.07 + rand(s, i, j) * 0.04), glint = mix(tone, '#ffffff', 0.14);
    px(c, tone, x, y, 24, 24);
    px(c, glint, x, y, 23, 1);
    px(c, glint, x, y, 1, 23);
    px(c, grout, x, y + 23, 24, 1);
    px(c, grout, x + 23, y, 1, 24);
    if (rand(s, i, j, 9) < 0.09) for (let k = 0; k < 4; k++) px(c, mix(tone, '#ffffff', 0.22), x + 5 + k, y + 9 - k, 2, 1);
  });
}

function workshopFloor(c, box, s) {
  const base = mix(plastic[1], darkwood[2], 0.42), dark = mix(base, INK, 0.4);
  eachCell(box, 64, 40, (x, y, i, j) => {
    const tone = mix(base, plastic[2], 0.05 + rand(s, i, j) * 0.1);
    px(c, tone, x, y, 64, 40);
    px(c, dark, x, y + 39, 64, 1);
    px(c, dark, x + 63, y, 1, 40);
    px(c, mix(tone, plastic[3], 0.12), x, y, 63, 1);
    // Strokes of the float that smoothed the concrete.
    for (let k = 0; k < 5; k++) px(c, mix(tone, k % 2 ? plastic[3] : INK, 0.07), x + 3 + Math.floor(rand(s, i, j, k) * 40), y + 5 + k * 7, 8 + Math.floor(rand(s, i, j, k, 1) * 14), 1);
    if (rand(s, i, j, 50) < 0.1) {
      const cx = x + 20 + Math.floor(rand(s, i, j, 51) * 22), cy = y + 15 + Math.floor(rand(s, i, j, 52) * 10), r = 6 + Math.floor(rand(s, i, j, 53) * 4);
      blob(c, mix(tone, INK, 0.12), cx, cy, r, 0.5);
      blob(c, mix(tone, INK, 0.2), cx - 1, cy, r >> 1, 0.5);
    }
  });
  const paint = mix(base, gold[2], 0.32);
  for (const y of [box.y + 9, box.y + box.h - 7]) px(c, paint, box.x + 6, y, box.w - 12, 2);
  for (const x of [box.x + 6, box.x + box.w - 8]) px(c, paint, x, box.y + 9, 2, box.h - 14);
}

function serverFloor(c, box) {
  const base = mix(metal[1], blue[1], 0.3);
  eachCell(box, 28, 28, (x, y, i, j) => {
    const vented = i % 4 === 2, tone = mix(base, vented ? metal[0] : metal[2], vented ? 0.2 : 0.1 + ((i + j) % 2) * 0.07);
    px(c, tone, x, y, 28, 28);
    px(c, mix(tone, blue[3], 0.16), x, y, 27, 1);
    px(c, mix(tone, blue[3], 0.16), x, y, 1, 27);
    px(c, metal[0], x, y + 27, 28, 1);
    px(c, metal[0], x + 27, y, 1, 28);
    // One aisle of vented tiles lets the cold air up.
    if (vented) for (let v = 0; v < 5; v++) for (let u = 0; u < 3; u++) px(c, mix(metal[0], INK, 0.4), x + 4 + u * 7, y + 5 + v * 4, 5, 2);
    else for (const [a, b] of [[3, 3], [23, 23]]) px(c, metal[0], x + a, y + b, 1, 1);
  });
}

// Carpet tiles, each laid a quarter turn from the next.
function outpostFloor(c, box) {
  const base = mix(green[0], metal[1], 0.55);
  eachCell(box, 32, 32, (x, y, i, j) => {
    const turned = (i + j) % 2, tone = mix(base, turned ? green[1] : metal[1], 0.16), thread = mix(tone, green[3], 0.09);
    px(c, tone, x, y, 32, 32);
    for (let k = 3; k < 31; k += 4) px(c, thread, turned ? x + k : x + 2, turned ? y + 2 : y + k, turned ? 1 : 28, turned ? 28 : 1);
    px(c, mix(tone, INK, 0.25), x, y + 31, 32, 1);
    px(c, mix(tone, INK, 0.25), x + 31, y, 1, 32);
  });
}

// Paint that has dried into the boards. Most of it lies where somebody paints, around the points in `easels`.
function splash(c, x, y, color, ...seed) {
  const r = 2 + Math.floor(rand(...seed) * 4), way = rand(...seed, 1) < 0.5 ? -1 : 1;
  px(c, color, x - r, y, r * 2, 1);
  px(c, color, x - r + 1, y - 1, r * 2 - 3, 1);
  px(c, color, x - r + 2, y + 1, r * 2 - 2, 1);
  if (r > 3) px(c, color, x + way * (r + 1), y + 1, 3 + r, 1);
  if (rand(...seed, 2) < 0.4) px(c, color, x, y - 3 - r, 1, 3);
  for (let k = 0; k < 4; k++) px(c, color, x + Math.round((rand(...seed, k, 3) - 0.5) * r * 6), y + Math.round((rand(...seed, k, 4) - 0.5) * r * 3), 1, 1);
}

function atelierFloor(c, box, s, easels) {
  const tones = [0.32, 0.42, 0.5].map((t) => mix(paper[1], paper[2], t));
  for (let i = 0; i * 12 < box.w; i++) {
    const x = box.x + i * 12;
    let y = box.y - Math.floor(rand(s, i) * 60);
    for (let j = 0; y < box.y + box.h; j++) {
      const h = 54 + Math.floor(rand(s, i, j, 1) * 50), tone = pick(tones, s, i, j, 2), grain = mix(tone, paper[0], 0.15);
      px(c, tone, x, y, 12, h);
      px(c, mix(tone, paper[3], 0.3), x, y, 1, h);
      px(c, mix(paper[0], paper[1], 0.5), x + 11, y, 1, h);
      px(c, mix(paper[0], paper[1], 0.5), x, y, 12, 1);
      for (let k = 0; k < 3; k++) px(c, grain, x + 3 + k * 3, y + 5 + Math.floor(rand(s, i, j, k, 3) * (h - 26)), 1, 8 + Math.floor(rand(s, i, j, k, 4) * 10));
      y += h;
    }
  }
  const paints = [red[2], blue[2], teal[2], violet[2], clay[2], green[2], red[3], blue[3]];
  const dried = (...seed) => mix(pick(paints, ...seed), tones[1], 0.45);
  easels.forEach((at, i) => {
    for (let k = 0; k < 12; k++) {
      const a = rand(s, i, k, 30) * 6.28, d = 46 * Math.sqrt(rand(s, i, k, 31));
      splash(c, Math.round(at.x + Math.cos(a) * d), Math.round(at.y + Math.sin(a) * d * 0.7), dried(s, i, k, 32), s, i, k);
    }
    const x = at.x - 36, y = at.y - 22, cloth = mix(paper[3], plastic[3], 0.25);
    for (let v = 0; v < 38; v++) { const wave = [0, 1, 2, 1, 0, -1][(v >> 2) % 6]; px(c, mix(cloth, INK, 0.45), x + wave - 1, y + v, 74, 1); px(c, v % 9 === 7 ? mix(cloth, paper[0], 0.35) : cloth, x + wave, y + v, 72, 1); }
    px(c, mix(cloth, INK, 0.45), x, y + 38, 72, 1);
    for (let k = 0; k < 9; k++) splash(c, x + 8 + Math.floor(rand(s, i, k, 40) * 56), y + 6 + Math.floor(rand(s, i, k, 41) * 26), mix(pick(paints, s, i, k, 42), cloth, 0.3), s, i, k, 43);
  });
}

function receptionFloor(c, box, s) {
  const a = mix(violet[0], violet[1], 0.5), b = mix(violet[0], violet[1], 0.6);
  eachCell(box, 32, 32, (x, y, i, j) => {
    const tone = (i + j) % 2 ? a : b, thread = mix(tone, violet[3], 0.09), dark = mix(tone, violet[0], 0.3), motif = mix(tone, violet[2], 0.38);
    px(c, tone, x, y, 32, 32);
    for (let v = 1; v < 32; v += 3) for (let u = (i + j) % 2 ? 1 : 2; u < 32; u += 4) px(c, (u + v) % 3 ? thread : dark, x + u, y + v, (i + j) % 2 ? 2 : 1, 1);
    px(c, dark, x, y + 31, 32, 1);
    px(c, dark, x + 31, y, 1, 32);
    const whole = (i + j) % 2 && i > 0 && j > 0 && x + 40 < box.x + box.w && y + 40 < box.y + box.h;
    if (whole) for (let k = 0; k < 5; k++) {
      px(c, motif, x + 15 - k, y + 11 + k, 2 + k * 2, 1);
      if (k < 4) px(c, motif, x + 15 - k, y + 19 - k, 2 + k * 2, 1);
    }
    if (whole) px(c, tone, x + 14, y + 14, 4, 3);
  });
  const edge = mix(violet[2], violet[1], 0.3);
  for (const [inset, color] of [[4, edge], [7, violet[3]]]) {
    const t = inset === 4 ? 2 : 1;
    px(c, color, box.x + inset, box.y + inset + 3, box.w - inset * 2, t);
    px(c, color, box.x + inset, box.y + box.h - inset - t, box.w - inset * 2, t);
    px(c, color, box.x + inset, box.y + inset + 3, t, box.h - inset * 2 - 3);
    px(c, color, box.x + box.w - inset - t, box.y + inset + 3, t, box.h - inset * 2 - 3);
  }
}

// Large calm slabs with a small dark stone where every second pair of corners meets.
const SLAB = 40;
function corridorFloor(c, box, inlaid = true) {
  const base = mix(plastic[2], paper[1], 0.36), x0 = Math.floor(box.x / SLAB) * SLAB, y0 = Math.floor(box.y / SLAB) * SLAB;
  const seam = mix(base, plastic[1], 0.42), lit = mix(base, paper[3], 0.16), inlay = mix(plastic[1], blue[1], 0.35);
  for (let y = y0; y < box.y + box.h; y += SLAB) for (let x = x0; x < box.x + box.w; x += SLAB) {
    const tone = mix(base, (x + y) / SLAB % 2 ? paper[1] : plastic[2], 0.05 + rand(x, y) * 0.05);
    px(c, tone, x, y, SLAB, SLAB);
    for (let k = 0; k < 2; k++) px(c, mix(tone, k ? paper[3] : plastic[1], 0.09), x + 5 + Math.floor(rand(x, y, k, 1) * 14), y + 10 + k * 16, 9 + Math.floor(rand(x, y, k, 2) * 10), 1);
    px(c, lit, x, y, SLAB, 1);
    px(c, lit, x, y, 1, SLAB);
    px(c, seam, x, y + SLAB - 1, SLAB, 1);
    px(c, seam, x + SLAB - 1, y, 1, SLAB);
  }
  for (let y = y0; y <= box.y + box.h; y += SLAB) for (let x = x0; x <= box.x + box.w; x += SLAB) {
    if (!inlaid || (x + y) / SLAB % 2) continue;
    for (let k = 0; k < 4; k++) { px(c, inlay, x - 1 - k, y - 4 + k, 1 + k * 2, 1); px(c, inlay, x - 1 - k, y + 2 - k, 1 + k * 2, 1); }
  }
}

// Walls: each paints the face from the ceiling line down to the floor line. -----

function boards(c, x, y, w, h, ramp, step) {
  px(c, ramp[2], x, y, w, h);
  for (let i = 0; i < w; i += step) { px(c, ramp[1], x + i, y, 1, h); px(c, ramp[3], x + i + 1, y, 1, h); }
  px(c, ramp[4], x, y, w, 1);
  px(c, ramp[3], x, y + 1, w, 1);
  px(c, ramp[1], x, y + 2, w, 1);
}

function skirting(c, x, y, w, light, mid, dark) {
  px(c, dark, x, y - 5, w, 1);
  px(c, mid, x, y - 4, w, 4);
  px(c, light, x, y - 4, w, 1);
}

function timberWall(c, { x, y, w, h }, s) {
  const plaster = mix(paper[2], clay[3], 0.32);
  px(c, plaster, x, y, w, h);
  for (let k = 0; k < (w * h) / 60; k++) px(c, mix(plaster, k % 2 ? paper[3] : clay[2], 0.35), x + Math.floor(rand(s, k) * w), y + Math.floor(rand(s, k, 1) * h), 2 + (k % 3), 1);
  const wain = Math.round(h * 0.3);
  boards(c, x, y + h - wain, w, wain, [wood[0], wood[0], wood[1], wood[2], wood[3]], 7);
  for (let i = 0; i * 96 < w - 8; i++) {
    const bx = x + i * 96;
    px(c, INK, bx - 1, y, 9, h);
    px(c, wood[1], bx, y, 7, h);
    px(c, wood[2], bx, y, 2, h);
    px(c, wood[0], bx + 5, y + 8, 1, h - 14);
    px(c, wood[0], bx + 3, y + 14, 1, 9);
  }
  px(c, wood[1], x, y, w, 6);
  px(c, wood[2], x, y, w, 2);
  px(c, wood[0], x, y + 5, w, 1);
  for (let i = 0; i < w; i += 23) px(c, wood[0], x + i + Math.floor(rand(s, i) * 9), y + 3, 9, 1);
  skirting(c, x, y + h, w, wood[2], wood[1], wood[0]);
}

function labWall(c, { x, y, w, h }) {
  const panel = mix(metal[4], teal[4], 0.3);
  px(c, panel, x, y, w, h);
  for (let i = 0; i < w; i += 40) {
    px(c, mix(panel, teal[0], 0.35), x + i, y, 1, h);
    px(c, '#ffffff', x + i + 1, y + 5, 1, h - 5);
    for (const [a, b] of [[4, 9], [36, 9], [4, h - 11], [36, h - 11]]) px(c, metal[2], x + i + a, y + b, 1, 1);
  }
  px(c, metal[2], x, y, w, 5);
  px(c, teal[4], x, y + 1, w, 2);
  px(c, metal[1], x, y + 4, w, 1);
  for (let i = 18; i < w; i += 36) px(c, metal[1], x + i, y, 2, 5);
  const band = y + Math.round(h * 0.76);
  px(c, teal[2], x, band, w, 3);
  px(c, teal[3], x, band, w, 1);
  px(c, teal[1], x, band + 4, w, 1);
  skirting(c, x, y + h, w, metal[4], metal[3], metal[2]);
}

function brickWall(c, { x, y, w, h }, s) {
  const mortar = mix(plastic[0], INK, 0.4);
  px(c, mortar, x, y, w, h);
  for (let j = 0; j * 5 < h; j++) for (let i = -1; i * 13 < w; i++) {
    const tone = mix(pick(['#5b343a', '#663d3e', '#4f2f37', '#5f3a3f'], s, i, j), plastic[1], 0.12), bx = x + i * 13 + (j % 2) * 6, by = y + j * 5;
    px(c, tone, bx, by, 12, 4);
    px(c, mix(tone, clay[3], 0.16), bx, by, 12, 1);
    if (rand(s, i, j, 1) < 0.12) px(c, mix(tone, plastic[0], 0.5), bx + 3, by + 2, 4, 1);
  }
  px(c, INK, x, y + 1, w, 6);
  px(c, metal[2], x, y + 2, w, 4);
  px(c, metal[3], x, y + 2, w, 1);
  px(c, metal[1], x, y + 5, w, 1);
  for (let i = 30; i < w; i += 74) {
    px(c, INK, x + i - 1, y, 7, 9);
    px(c, metal[3], x + i, y + 1, 5, 7);
    px(c, metal[4], x + i, y + 1, 5, 1);
    px(c, metal[1], x + i, y + 7, 5, 1);
  }
  skirting(c, x, y + h, w, metal[2], metal[1], metal[0]);
}

function serverWall(c, { x, y, w, h }) {
  for (let i = 0; i < w; i += 6) {
    px(c, mix(metal[1], blue[0], 0.4), x + i, y, 6, h);
    px(c, mix(metal[2], blue[1], 0.4), x + i + 1, y, 2, h);
    px(c, mix(metal[0], blue[0], 0.4), x + i + 5, y, 1, h);
  }
  px(c, INK, x, y, w, 9);
  px(c, metal[1], x, y + 1, w, 7);
  [blue[2], metal[3], teal[2], blue[3], red[2]].forEach((color, k) => px(c, mix(color, metal[0], 0.15), x, y + 2 + k, w, 1));
  for (let i = 6; i < w; i += 18) { px(c, INK, x + i, y, 4, 9); px(c, metal[3], x + i + 1, y, 2, 8); }
  px(c, INK, x, y + h - 9, w, 4);
  px(c, blue[3], x, y + h - 8, w, 2);
  px(c, blue[4], x, y + h - 8, w, 1);
  skirting(c, x, y + h, w, metal[2], metal[1], metal[0]);
}

function atelierWall(c, { x, y, w, h }, s) {
  px(c, paper[3], x, y, w, h);
  for (let j = 0; j * 7 < h; j++) for (let i = -1; i * 22 < w; i++) {
    const bx = x + i * 22 + (j % 2) * 11;
    px(c, paper[2], bx, y + j * 7 + 6, 22, 1);
    px(c, paper[2], bx + 21, y + j * 7, 1, 7);
    if (rand(s, i, j) < 0.3) px(c, paper[4], bx + 3, y + j * 7 + 2, 12, 1);
  }
  const paints = [red[2], blue[2], teal[2], violet[2], clay[2], green[2]];
  for (let i = 4; i < w; i += 15) {
    const color = pick(paints, s, i, 40);
    if (rand(s, i, 41) < 0.45) continue;
    const drop = 6 + Math.floor(rand(s, i, 42) * 9);
    px(c, color, x + i, y + h - 5 - drop, 5 + Math.floor(rand(s, i, 43) * 8), 3);
    px(c, color, x + i + 1, y + h - 5 - drop, 1, drop - 1);
    px(c, color, x + i + 4, y + h - 5 - drop, 1, Math.floor(drop * 0.6));
  }
  px(c, darkwood[2], x, y, w, 4);
  px(c, darkwood[3], x, y, w, 1);
  px(c, darkwood[0], x, y + 4, w, 1);
  skirting(c, x, y + h, w, red[3], red[2], red[1]);
}

function lobbyWall(c, { x, y, w, h }) {
  const face = mix(plastic[3], paper[2], 0.5), line = mix(face, plastic[2], 0.2), wain = 30, top = y + h - wain;
  px(c, face, x, y, w, h);
  for (let j = 0; j < h - wain; j += 14) for (let i = 0; i < w; i += 36) {
    px(c, line, x + i + ((j / 14) % 2) * 18, y + j, 1, 14);
    px(c, line, x + i, y + j, 36, 1);
  }
  px(c, green[1], x, top, w, wain);
  px(c, mix(green[1], INK, 0.5), x, top - 1, w, 1);
  px(c, green[3], x, top, w, 1);
  px(c, green[2], x, top + 1, w, 2);
  px(c, green[0], x, top + 3, w, 1);
  for (let i = 5; i < w; i += 34) {
    px(c, green[0], x + i, top + 7, 28, wain - 15);
    px(c, mix(green[1], green[2], 0.3), x + i + 1, top + 8, 27, wain - 16);
    px(c, green[2], x + i + 1, top + wain - 9, 27, 1);
  }
  px(c, darkwood[2], x, y, w, 6);
  px(c, darkwood[3], x, y, w, 1);
  px(c, darkwood[1], x, y + 5, w, 1);
  px(c, INK, x, y + 6, w, 1);
  px(c, SHADOW, x, y + 7, w, 3);
  skirting(c, x, y + h, w, green[2], green[1], green[0]);
}

// Dark green planks with a rail, for a post far from the rest.
function outpostWall(c, { x, y, w, h }, s) {
  for (let j = 0; j * 8 < h; j++) {
    const tone = mix(green[1], metal[2], 0.3 + rand(s, j) * 0.12);
    px(c, tone, x, y + j * 8, w, 8);
    px(c, mix(tone, green[3], 0.22), x, y + j * 8, w, 1);
    px(c, green[0], x, y + j * 8 + 7, w, 1);
    for (let i = Math.floor(rand(s, j, 1) * 60); i < w; i += 74) px(c, green[0], x + i, y + j * 8, 1, 7);
  }
  px(c, INK, x, y, w, 6);
  px(c, metal[1], x, y + 1, w, 4);
  px(c, green[2], x, y + 2, w, 1);
  px(c, metal[3], x, y + 4, w, 1);
  skirting(c, x, y + h, w, metal[3], metal[2], metal[1]);
}

function receptionWall(c, { x, y, w, h }) {
  const face = mix(violet[2], plastic[3], 0.42), motif = mix(face, violet[4], 0.4);
  px(c, face, x, y, w, h);
  for (let j = 0; j * 8 < h; j++) for (let i = 0; i * 16 < w; i++) {
    const mx = x + i * 16 + (j % 2) * 8, my = y + 8 + j * 8;
    px(c, motif, mx + 3, my, 1, 1);
    px(c, motif, mx + 2, my + 1, 3, 1);
    px(c, motif, mx + 3, my + 2, 1, 1);
  }
  const wain = Math.round(h * 0.32), top = y + h - wain;
  px(c, violet[1], x, top, w, wain);
  px(c, violet[3], x, top, w, 1);
  px(c, violet[2], x, top + 1, w, 1);
  px(c, violet[0], x, top + 2, w, 1);
  for (let i = 4; i < w - 20; i += 30) {
    px(c, violet[0], x + i, top + 4, 24, wain - 11);
    px(c, mix(violet[1], violet[2], 0.35), x + i + 1, top + 5, 23, wain - 12);
  }
  px(c, plastic[4], x, y, w, 4);
  px(c, plastic[3], x, y + 3, w, 1);
  px(c, violet[0], x, y + 4, w, 1);
  skirting(c, x, y + h, w, plastic[4], plastic[3], plastic[2]);
}

// Wall fixtures that belong to one department and are painted into the building. --

const TOOLS = {
  hammer: ['mmmm.', 'mMMm.', '.ww..', '.ww..', '.ww..', '.ww..', '.wd..', '.wd..'],
  wrench: ['M.M..', 'MmM..', '.m...', '.m...', '.m...', '.m...', 'mMm..', 'm.m..'],
  saw: ['wwm..', 'wdmm.', '..mm.', '..mM.', '..mM.', '...M.', '...M.', '.....'],
  driver: ['.r...', '.r...', '.r...', '.R...', '.m...', '.m...', '.m...', '.M...'],
};
const TOOL_COLORS = { m: metal[3], M: metal[4], w: wood[3], d: wood[2], r: red[2], R: red[1] };

// `feet` lists [x, y, width] of the shadow under each part, for fixtures that are not one box down to their bottom edge.
const FIXTURES = {
  shelf: { w: 44, h: 24, feet: [[0, 22, 44]], draw(c, x, y, s) {
    px(c, INK, x - 1, y + 17, 46, 5);
    px(c, wood[3], x, y + 18, 44, 1);
    px(c, wood[2], x, y + 19, 44, 2);
    for (const bx of [x + 5, x + 37]) { px(c, INK, bx, y + 22, 3, 3); px(c, wood[1], bx + 1, y + 22, 1, 2); }
    let bx = x + 2;
    for (let i = 0; bx < x + 25; i++) {
      const w = 3 + (i % 2), h = 10 + Math.floor(rand(s, i) * 5), ramp = [clay, blue, green, darkwood, red][Math.floor(rand(s, i, 1) * 5)];
      framed(c, bx, y + 17 - h, w, h - 1, ramp[2], ramp[3], ramp[1]);
      px(c, paper[3], bx + 1, y + 20 - h, w - 2, 1);
      bx += w + 1;
    }
    framed(c, x + 32, y + 11, 8, 5, clay[2], clay[3], clay[1]);
    px(c, INK, x + 30, y + 2, 12, 8);
    px(c, green[2], x + 31, y + 3, 10, 6);
    px(c, green[3], x + 32, y + 3, 3, 2);
    px(c, green[3], x + 37, y + 5, 3, 1);
    px(c, green[1], x + 34, y + 7, 5, 2);
  } },
  glassware: { w: 40, h: 22, feet: [[0, 21, 40]], draw(c, x, y) {
    framed(c, x, y + 18, 40, 2, metal[4], '#ffffff', metal[2]);
    for (const [i, h, ramp] of [[2, 13, teal], [11, 9, blue], [20, 12, violet], [30, 14, teal]]) {
      const top = y + 17 - h, wide = i === 11 || i === 30;
      px(c, INK, x + i + 1, top - 1, 6, h + 2);
      if (wide) px(c, INK, x + i - 1, y + 10, 10, 8);
      px(c, teal[4], x + i + 2, top, 4, h);
      if (wide) px(c, teal[4], x + i, y + 11, 8, 6);
      px(c, ramp[2], x + i + (wide ? 0 : 2), y + 13, wide ? 8 : 4, 4);
      px(c, ramp[3], x + i + (wide ? 0 : 2), y + 13, wide ? 8 : 4, 1);
      px(c, '#ffffff', x + i + 2, top + 1, 1, h - 6);
    }
  } },
  chart: { w: 32, h: 24, draw(c, x, y) {
    framed(c, x, y, 32, 23, metal[1], metal[3], metal[0]);
    px(c, teal[0], x + 2, y + 2, 28, 19);
    for (let i = 0; i < 4; i++) for (let j = 0; j < 3; j++) {
      px(c, (i * 3 + j) % 4 ? teal[1] : teal[2], x + 4 + i * 6, y + 4 + j * 5, 5, 4);
      px(c, teal[3], x + 5 + i * 6, y + 5 + j * 5, 2, 1);
    }
  } },
  pegboard: { w: 56, h: 26, draw(c, x, y, s) {
    framed(c, x, y, 56, 25, wood[1], wood[2], wood[0]);
    for (let v = 3; v < 24; v += 4) for (let u = 3; u < 55; u += 4) px(c, wood[0], x + u, y + v, 1, 1);
    const names = Object.keys(TOOLS);
    for (let i = 0; i < 6; i++) {
      const rows = TOOLS[names[(i + (s & 3)) % names.length]], tx = x + 5 + i * 8;
      rows.forEach((row, j) => [...row].forEach((ch, k) => { if (ch !== '.') px(c, INK, tx + k - 1, y + 7 + j - 1, 3, 3); }));
      bitmap(c, rows, tx, y + 7, TOOL_COLORS);
      px(c, metal[4], tx + 1, y + 5, 1, 1);
    }
    px(c, metal[1], x + 4, y + 19, 48, 3);
    px(c, metal[3], x + 4, y + 19, 48, 1);
  } },
  fusebox: { w: 22, h: 24, draw(c, x, y) {
    framed(c, x, y + 2, 22, 21, metal[2], metal[4], metal[1]);
    px(c, metal[1], x + 2, y + 5, 18, 15);
    for (let j = 0; j < 2; j++) for (let i = 0; i < 4; i++) { px(c, INK, x + 3 + i * 4, y + 6 + j * 7, 3, 5); px(c, plastic[4], x + 3 + i * 4, y + 6 + j * 7 + (i % 3 ? 0 : 2), 3, 2); }
  } },
  vent: { w: 34, h: 18, draw(c, x, y) {
    framed(c, x, y + 2, 34, 15, metal[2], metal[4], metal[1]);
    for (let i = 0; i < 4; i++) { px(c, INK, x + 3, y + 4 + i * 3, 28, 2); px(c, metal[3], x + 3, y + 5 + i * 3, 28, 1); }
  } },
  patchpanel: { w: 46, h: 24, draw(c, x, y, s) {
    framed(c, x, y, 46, 23, metal[1], metal[3], metal[0]);
    for (let j = 0; j < 2; j++) for (let i = 0; i < 8; i++) { px(c, INK, x + 3 + i * 5, y + 3 + j * 10, 4, 4); px(c, metal[3], x + 4 + i * 5, y + 4 + j * 10, 2, 1); }
    for (let i = 0; i < 7; i++) {
      const color = pick([blue[2], blue[3], teal[2], red[2], plastic[3]], s, i), x1 = x + 4 + i * 5, sag = 3 + Math.floor(rand(s, i, 1) * 3);
      px(c, color, x1, y + 6, 1, sag + 1);
      px(c, color, x1, y + 6 + sag, 6, 1);
      px(c, color, x1 + 5, y + 6 + sag, 1, 8 - sag);
    }
  } },
  canvases: { w: 54, h: 26, feet: [[0, 24, 22], [27, 21, 12], [43, 24, 11]], draw(c, x, y, s) {
    const frame = (fx, fy, w, h, paint) => {
      px(c, INK, fx + (w >> 1), fy - 3, 1, 3);
      framed(c, fx, fy, w, h, wood[2], wood[3], wood[1]);
      clipped(c, { x: fx + 2, y: fy + 2, w: w - 4, h: h - 4 }, () => paint(fx + 2, fy + 2, w - 4, h - 4));
    };
    frame(x, y + 3, 22, 20, (a, b, w, h) => {
      px(c, blue[4], a, b, w, h); blob(c, clay[3], a + 12, b + 5, 3, 1);
      for (let i = 0; i < w; i++) { const top = 9 + Math.round(Math.sin(i / 2.5 + s % 5) * 2); px(c, blue[2], a + i, b + top, 1, h); px(c, green[2], a + i, b + 12 + Math.round(Math.sin(i / 4) * 1.5), 1, h); }
    });
    frame(x + 27, y + 5, 12, 15, (a, b, w, h) => { px(c, red[4], a, b, w, h); px(c, violet[2], a, b, 4, 6); px(c, teal[2], a + 4, b + 6, 4, 5); px(c, INK, a + 4, b, 1, h); px(c, INK, a, b + 6, w, 1); });
    frame(x + 43, y + 3, 11, 20, (a, b, w, h) => { px(c, paper[4], a, b, w, h); blob(c, red[2], a + 3, b + 4, 2, 1); px(c, green[1], a + 3, b + 7, 1, 7); px(c, green[2], a + 4, b + 9, 2, 1); px(c, clay[1], a + 1, b + 13, 5, 3); });
  } },
  swatches: { w: 36, h: 22, draw(c, x, y) {
    framed(c, x, y, 36, 21, paper[4], '#ffffff', paper[2]);
    [red, clay, green, teal, blue, violet].forEach((ramp, i) => { for (let j = 0; j < 3; j++) px(c, ramp[j + 1], x + 3 + i * 5, y + 3 + j * 5, 4, 4); });
  } },
  frames: { w: 44, h: 24, feet: [[0, 18, 12], [16, 21, 12], [32, 18, 12]], draw(c, x, y) {
    [violet, blue, clay].forEach((ramp, i) => {
      const fx = x + i * 16, fy = y + (i % 2 ? 6 : 3);
      framed(c, fx, fy, 12, 14, plastic[4], '#ffffff', plastic[2]);
      px(c, ramp[1], fx + 2, fy + 2, 8, 10);
      px(c, ramp[3], fx + 2, fy + 2, 8, 2);
      px(c, plastic[4], fx + 3, fy + 6, 5, 1);
      px(c, ramp[2], fx + 3, fy + 8, 4, 1);
    });
  } },
  schematic: { w: 48, h: 30, draw(c, x, y) {
    framed(c, x, y, 48, 29, wood[2], wood[3], wood[1]);
    px(c, mix(teal[1], blue[1], 0.4), x + 3, y + 3, 42, 23);
    const line = teal[4];
    for (const [a, b, w, h] of [[7, 8, 9, 1], [15, 8, 1, 11], [15, 18, 14, 1], [28, 8, 1, 11], [28, 8, 13, 1], [7, 22, 34, 1]]) px(c, line, x + a, y + b, w, h);
    for (const [a, b, w, h] of [[12, 11, 7, 5], [24, 12, 9, 4]]) { px(c, line, x + a, y + b, w, h); px(c, teal[0], x + a + 1, y + b + 1, w - 2, h - 2); }
    for (const a of [7, 40]) px(c, gold[3], x + a, y + 7, 2, 3);
  } },
  pigeonholes: { w: 58, h: 30, draw(c, x, y, s) {
    framed(c, x, y, 58, 29, darkwood[2], darkwood[3], darkwood[1]);
    for (let j = 0; j < 3; j++) for (let i = 0; i < 6; i++) {
      const bx = x + 2 + i * 9, by = y + 2 + j * 9;
      px(c, INK, bx, by, 8, 7);
      if (rand(s, i, j) < 0.6) { px(c, pick([paper[4], paper[3], violet[4], blue[4]], s, i, j, 1), bx + 1, by + 3, 6, 1); px(c, paper[2], bx + 1, by + 5, 7, 1); }
      px(c, gold[2], bx + 3, by + 7, 2, 1);
    }
  } },
  // One to a room: the department's own emblem, large, on a banner.
  mural: { w: 128, h: 36, draw(c, x, y, s, room) {
    const { accent } = signOf(room), back = mix(accent[0], accent[1], 0.5);
    framed(c, x, y, 128, 35, back, accent[2], accent[0]);
    clipped(c, { x: x + 2, y: y + 2, w: 124, h: 31 }, () => {
      for (let k = 0; k < 7; k++) for (let v = 0; v < 31; v++) px(c, [accent[1], accent[2], accent[1], accent[3], accent[1], accent[2], accent[1]][k], x + 46 + k * 13 + Math.abs(15 - v), y + 2 + v, 6, 1);
    });
    px(c, accent[0], x + 5, y + 3, 33, 29);
    ICONS[room.id].forEach((row, j) => [...row].forEach((ch, i) => { if (ch !== '.') px(c, ch === 'a' ? paper[4] : accent[3], x + 8 + i * 3, y + 4 + j * 3, 3, 3); }));
    for (const a of [2, 123]) for (const b of [2, 30]) px(c, gold[3], x + a, y + b, 2, 2);
  } },
  // Looks out on the hallway, for rooms whose back wall is not an outside wall.
  'glass-panel': { w: 58, h: 34, draw(c, x, y) {
    framed(c, x, y, 58, 33, metal[2], metal[4], metal[1]);
    const pane = { x: x + 3, y: y + 3, w: 52, h: 26 };
    clipped(c, pane, () => {
      corridorFloor(c, pane, false);
      px(c, blue[0], pane.x, pane.y + 9, pane.w, 12);
      px(c, blue[2], pane.x, pane.y + 10, pane.w, 10);
      px(c, blue[1], pane.x, pane.y + 12, pane.w, 6);
      for (let u = 8; u < pane.w; u += 18) bitmap(c, ['..a..', '.aba.', '..a..'], pane.x + u, pane.y + 14, { a: blue[3], b: gold[1] });
      px(c, 'rgba(20, 24, 40, 0.42)', pane.x, pane.y, pane.w, pane.h);
      for (const u of [5, 31]) for (let v = 0; v < 13; v++) { px(c, 'rgba(255, 255, 255, 0.28)', pane.x + u + 13 - v, pane.y + v, 3, 1); px(c, 'rgba(255, 255, 255, 0.16)', pane.x + u + 19 - v, pane.y + v, 1, 1); }
    });
    px(c, INK, x + 27, y + 2, 4, 28);
    px(c, metal[3], x + 28, y + 2, 2, 28);
    px(c, metal[1], x + 1, y + 30, 56, 2);
  } },
};

// Departments -----------------------------------------------------------------

const ICONS = {
  claude: ['....a....', '.a..a..a.', '..a.a.a..', '...aaa...', 'aaaaaaaaa', '...aaa...', '..a.a.a..', '.a..a..a.', '....a....'],
  codex: ['..aaaaa..', '...a.a...', '...a.a...', '...a.a...', '..a...a..', '.a.b.b.a.', '.abbbbba.', 'abbbbbbba', 'aaaaaaaaa'],
  opencode: ['.........', 'aa.......', '.aa......', '..aa.....', '...aa....', '..aa.....', '.aa......', 'aa..aaaaa', '.........'],
  lobby: ['...bb....', '....b.bb.', '....bb...', '.aaaaaaa.', 'aaaaaaaaa', 'aa.aaa.aa', 'aaaaaaaaa', '.aaaaaaa.', '.a.a.a.a.'],
  memorizer: ['..aaaaa..', '.aabaaba.', 'aabaabaaa', 'abaabaaba', 'aaabaabaa', '.aaaaaaa.', '....a....', '.bbbbbbb.', '.b.b.b.b.'],
  models: ['aaaaaaaaa', 'ab.a...ba', 'aaaaaaaaa', '.........', 'aaaaaaaaa', 'ab.a...ba', 'aaaaaaaaa', '....a....', '.aaaaaaa.'],
  images: ['.......aa', '......aaa', '.....aaa.', '....aaa..', '...bba...', '..bbb....', '.abb.....', 'aab......', 'aa.......'],
  far: ['aaaaaaaaa', 'a.......a', 'a.b...b.a', 'a...b...a', 'a.b...b.a', 'a.......a', 'aaaaaaaaa', '...aaa...', '..aaaaa..'],
  apps: ['aaaaaaaaa', 'abababaaa', 'aaaaaaaaa', 'a.......a', 'a.bbb...a', 'a.......a', 'a.bbbbb.a', 'a.......a', 'aaaaaaaaa'],
};

const item = (name, opts) => ({ item: name, opts });
const fix = (name) => ({ fixture: name });
// `first` hangs before anything else, `units` is furniture that stands on the floor, in order of importance.
const STYLES = {
  claude: {
    floor: timberFloor, wall: timberWall,
    back: [item('wall-window'), fix('mural'), item('pinboard'), item('bookshelf'), fix('shelf'), item('wall-clock'), item('whiteboard'), item('wall-poster')],
    units: ['reading', 'hearth', 'library', 'files', 'planning', 'plant-tall', 'lamp', 'coats'],
  },
  codex: {
    floor: labFloor, wall: labWall,
    back: [fix('schematic'), item('wall-window'), fix('mural'), fix('glassware'), item('wall-clock'), item('whiteboard'), fix('chart')],
    units: ['culture', 'laboratory', 'lab-bench', 'specimen-cabinet', 'plant-tall', 'water-cooler', 'files'],
  },
  opencode: {
    floor: workshopFloor, wall: brickWall,
    back: [fix('pegboard'), fix('fusebox'), item('wall-window'), fix('mural'), item('wall-clock'), fix('vent'), item('wall-poster')],
    units: ['bay', 'workshop', 'workbench', 'tool-chest', 'parts', 'lamp'],
  },
  models: {
    floor: serverFloor, wall: serverWall, first: 'gpu-screen',
    back: [fix('patchpanel'), item('cable-tray'), fix('mural'), fix('vent'), item('wall-clock')],
    units: ['aisle', 'racks', 'cooling-unit', 'service', 'battery', 'parts'],
  },
  images: {
    floor: atelierFloor, wall: atelierWall,
    back: [fix('canvases'), item('wall-window'), fix('mural'), fix('swatches'), item('wall-poster'), item('pinboard')],
    units: ['sitting', 'still-life', 'gallery', 'canvases', 'drying-rack', 'print-table', 'plant-tall'],
  },
  far: {
    floor: outpostFloor, wall: outpostWall,
    back: [item('wall-window'), fix('patchpanel'), item('wall-clock'), item('cable-tray'), item('whiteboard'), fix('vent')],
    units: ['uplink', 'small-computer', 'uplink-dish', 'racks', 'battery', 'plant-tall', 'cooling-unit', 'parts', 'lamp'],
  },
  lobby: {
    floor: corridorFloor, wall: lobbyWall,
    back: [item('wall-window'), item('wall-clock'), fix('frames'), fix('mural'), item('pinboard'), item('wall-poster')],
    units: ['waiting', 'plant-tall', 'coats', 'lamp'],
  },
  apps: {
    floor: receptionFloor, wall: receptionWall,
    back: [fix('pigeonholes'), item('wall-clock'), item('wall-window'), fix('mural'), fix('frames'), item('wall-poster')],
    units: ['lounge', 'front-desk', 'leaflets', 'plant-tall', 'coat-stand', 'printer'],
  },
};

// Furniture that belongs together, placed as one or not at all.
// Each piece is [item, x, y] from the middle of the unit's back row.
const UNITS = {
  reading: [['reading-rug', 0, 0], ['armchair', -38, -12], ['tea-table', 0, -14], ['armchair', 38, -12]],
  hearth: [['fireplace', 0, 0]],
  culture: [['lab-mat', 0, 0], ['culture-tank', -38, -12], ['microscope-table', 24, -10]],
  bay: [['bay-mat', 0, 0], ['kart', -16, -8], ['tyres', 42, -9]],
  sitting: [['studio-rug', 0, 0], ['softbox', -38, -14], ['bust', 0, -12], ['paint-cart', 34, -10]],
  lounge: [['lounge-rug', 0, 0], ['sofa', 0, -24], ['coffee-table', 0, -5]],
  service: [['crash-cart', -20, 0], ['battery', 18, 0]],
  waiting: [['long-planter', 0, 0], ['bench', 0, 15]],
  uplink: [['uplink-dish', -27, 0], ['small-computer', 26, 0]],
  library: [['bookshelf', -30, 0], ['bookshelf', 26, 0], ['plant-small', 66, 0]],
  files: [['filing-cabinet', -44, 0], ['filing-cabinet', -17, 0], ['printer', 18, 0], ['bin', 47, 0]],
  planning: [['whiteboard', 0, 0], ['plant-small', 42, 0]],
  coats: [['coat-stand', -20, 0], ['boxes', 20, 0]],
  laboratory: [['lab-bench', -22, 2], ['specimen-cabinet', 37, 0]],
  workshop: [['workbench', -22, 0], ['tool-chest', 37, 0]],
  parts: [['boxes', -14, 0], ['filing-cabinet', 24, 0]],
  aisle: [['server-rack', -57, 0], ['server-rack', -19, 0], ['server-rack', 19, 0], ['cooling-unit', 62, 0], ['cables', -20, 17]],
  racks: [['server-rack', -19, 0], ['server-rack', 19, 0], ['cables', 0, 15]],
  gallery: [['canvases', -27, 0], ['drying-rack', 31, 0]],
  leaflets: [['leaflet-rack', -11, 0], ['plant-small', 18, 0]],
};
// These stand free on the open floor, with a rug or a mat under them, and get their place before the rest.
const ISLANDS = new Set(['reading', 'culture', 'bay', 'sitting', 'lounge']);
const piecesOf = (unit) => UNITS[unit] ?? [[unit, 0, 0]];

// The entrance hall has no department, so it is dressed as a room of its own.
const LOBBY = { name: 'Nest', accent: green };
const MACHINE = { name: 'Memorizer', accent: gold };
// A computer can have any name, and one with letters that no sign has is only named in the list.
const signOf = (room) => {
  const sign = { lobby: LOBBY, memorizer: MACHINE }[room.id] ?? DEPARTMENTS[room.id];
  return room.id === 'far' && ![...sign.name].every((ch) => LETTERS[ch]) ? { ...sign, name: 'Computer' } : sign;
};
const machineOf = ({ hall: { wallH, memorizer: { x, w } } }) => ({ id: 'memorizer', x: x + Math.round((w - textWidth(MACHINE.name) - 26) / 2) - 10, y: 0, w, wallH });
const lobbyOf = (plan) => ({ ...plan.corridors[1], id: 'lobby', wallH: plan.hall.wallH });
export const spaces = (plan) => [...plan.rooms, lobbyOf(plan)];
export const signRects = (plan) => [...spaces(plan), machineOf(plan)].map(signRect);

function styleOf(room) {
  const style = STYLES[room.id];
  if (!style) throw new Error(`No room style for department "${room.id}"`);
  return style;
}

// Signs. VT323 has no clean pixels below 40px, so the letters the signs use are drawn here. --

const LETTERS = {
  C: ['.###.', '##.##', '##...', '##...', '##...', '##.##', '.###.'],
  D: ['####.', '##.##', '##.##', '##.##', '##.##', '##.##', '####.'],
  M: ['##...##', '###.###', '#######', '##.#.##', '##...##', '##...##', '##...##'],
  N: ['##..##', '###.##', '######', '##.###', '##..##', '##..##', '##..##'],
  I: ['####', '.##.', '.##.', '.##.', '.##.', '.##.', '####'],
  E: ['#####', '##...', '##...', '####.', '##...', '##...', '#####'],
  L: ['##...', '##...', '##...', '##...', '##...', '##...', '#####'],
  O: ['.###.', '##.##', '##.##', '##.##', '##.##', '##.##', '.###.'],
  V: ['##.##', '##.##', '##.##', '##.##', '##.##', '.###.', '..#..'],
  a: ['.....', '.....', '.###.', '...##', '.####', '##.##', '.####'],
  c: ['....', '....', '.###', '##..', '##..', '##..', '.###'],
  d: ['...##', '...##', '.####', '##.##', '##.##', '##.##', '.####'],
  e: ['.....', '.....', '.###.', '##.##', '#####', '##...', '.####'],
  g: ['.....', '.....', '.####', '##.##', '##.##', '##.##', '.####', '...##', '####.'],
  i: ['##', '..', '##', '##', '##', '##', '##'],
  k: ['##...', '##...', '##.##', '####.', '###..', '####.', '##.##'],
  l: ['##', '##', '##', '##', '##', '##', '##'],
  m: ['.......', '.......', '######.', '##.#.##', '##.#.##', '##.#.##', '##.#.##'],
  n: ['.....', '.....', '####.', '##.##', '##.##', '##.##', '##.##'],
  o: ['.....', '.....', '.###.', '##.##', '##.##', '##.##', '.###.'],
  p: ['.....', '.....', '####.', '##.##', '##.##', '##.##', '####.', '##...', '##...'],
  r: ['....', '....', '##.#', '####', '##..', '##..', '##..'],
  s: ['.....', '.....', '.####', '##...', '.###.', '...##', '####.'],
  t: ['.##.', '.##.', '####', '.##.', '.##.', '.##.', '..##'],
  u: ['.....', '.....', '##.##', '##.##', '##.##', '##.##', '.####'],
  x: ['.....', '.....', '##.##', '.###.', '..#..', '.###.', '##.##'],
  z: ['.....', '.....', '#####', '..##.', '.##..', '##...', '#####'],
  ' ': ['...'],
};

function letter(ch) {
  if (!LETTERS[ch]) throw new Error(`No sign letter for "${ch}"`);
  return LETTERS[ch];
}
const textWidth = (text) => [...text].reduce((w, ch) => w + letter(ch)[0].length + 1, -1);

function pixelText(c, text, color, x, y) {
  for (const ch of text) {
    bitmap(c, letter(ch), x, y, { '#': color });
    x += letter(ch)[0].length + 1;
  }
}

export function signRect(room) {
  const w = textWidth(signOf(room).name) + 26, door = room.door;
  const blocked = door && door.y <= room.y + room.wallH && door.x - DOOR_W / 2 - 10 < room.x + 8 + w && door.x + DOOR_W / 2 > room.x;
  return { x: blocked ? door.x + DOOR_W / 2 + 12 : room.x + 10, y: room.y + Math.max(6, Math.round((room.wallH - SIGN_H) / 2) - 2), w, h: SIGN_H };
}

function drawSign(c, room) {
  const { name, accent } = signOf(room), { x, y, w, h } = signRect(room);
  for (const hx of [x + 8, x + w - 10]) for (let j = room.y + 1; j < y; j += 2) px(c, j % 4 ? metal[1] : metal[4], hx, j, 2, 2);
  px(c, SHADOW, x + 2, y + h + 1, w, 2);
  px(c, INK, x - 1, y - 1, w + 2, h + 2);
  px(c, accent[2], x, y, w, h);
  px(c, accent[3], x, y, w, 1);
  px(c, accent[3], x, y, 1, h);
  px(c, accent[0], x + 2, y + 2, w - 4, h - 4);
  px(c, accent[1], x + 2, y + 2, 15, h - 4);
  bitmap(c, ICONS[room.id], x + 5, y + 5, { a: paper[4], b: accent[4] });
  pixelText(c, name, accent[0], x + 21, y + 7);
  pixelText(c, name, paper[4], x + 21, y + 6);
}

// Geometry --------------------------------------------------------------------

const hits = (a, b, pad = 0) => touch(a, { x: b.x - pad, y: b.y - pad, w: b.w + pad * 2, h: b.h + pad * 2 });
const spriteBox = (name, x, y) => { const { w, h } = itemSize(name); return { x: x - Math.ceil(w / 2), y: y - h, w, h }; };

function itemSize(name) {
  const size = ITEMS[name];
  if (!size) throw new Error(`furniture.js has no item "${name}"`);
  return size;
}

// The opening from a room to the corridor that its door touches.
function doorway(plan, room) {
  const { x, y } = room.door, half = DOOR_W / 2;
  const edges = [
    { side: 'n', d: Math.min(Math.abs(y - room.y), Math.abs(y - room.y - room.wallH)) },
    { side: 's', d: Math.abs(y - room.y - room.h) },
    { side: 'w', d: Math.abs(x - room.x) },
    { side: 'e', d: Math.abs(x - room.x - room.w) },
  ].sort((a, b) => a.d - b.d);
  const { side } = edges[0];
  const across = side === 'n' || side === 's';
  const near = plan.corridors.filter((c) => (across ? x >= c.x && x <= c.x + c.w : y >= c.y && y <= c.y + c.h));
  const gap = { n: (c) => room.y - c.y - c.h, s: (c) => c.y - room.y - room.h, w: (c) => room.x - c.x - c.w, e: (c) => c.x - room.x - room.w }[side];
  const reach = near.map(gap).filter((d) => d >= -2).sort((a, b) => a - b)[0];
  if (reach === undefined) throw new Error(`The door of "${room.id}" does not reach a corridor`);
  const deep = Math.max(0, reach);
  if (side === 's') return { side, x: x - half, y: room.y + room.h, w: DOOR_W, h: deep };
  if (side === 'n') return { side, x: x - half, y: room.y - deep, w: DOOR_W, h: deep + room.wallH };
  if (side === 'w') return { side, x: room.x - deep, y: y - half, w: deep, h: DOOR_W };
  return { side, x: room.x + room.w, y: y - half, w: deep, h: DOOR_W };
}

function approach(door) {
  const { side, x, y, w, h } = door, d = 26;
  if (side === 's') return { x, y: y - d, w, h: d + h };
  if (side === 'n') return { x, y, w, h: h + d };
  if (side === 'w') return { x, y, w: w + d, h };
  return { x: x - d, y, w: w + d, h };
}

const covered = (plan) => [
  ...Object.values(plan.seats).flatMap((s) => [spriteBox(s.item, s.itemX, s.itemY), { x: s.x - 22, y: s.y - 52, w: 44, h: 56 }, s.label]),
  ...hallParts(plan),
  ...plan.rooms.map((room) => approach(doorway(plan, room))),
];

// Splits a stretch of wall into free runs, then deals the pattern into them. ----

function wallRuns(room, solid) {
  const face = { x: room.x + 6, y: room.y, w: room.w - 12, h: room.wallH - 4 }, sign = signRect(room);
  const blocks = [{ x: sign.x - 4, w: sign.w + 10 }, ...solid.filter((b) => hits(face, b)).map((b) => ({ x: b.x - 3, w: b.w + 6 }))].sort((a, b) => a.x - b.x);
  const runs = [];
  let x = face.x;
  for (const b of blocks) {
    if (b.x - x > 18) runs.push([x, b.x]);
    x = Math.max(x, b.x + b.w);
  }
  if (face.x + face.w - x > 18) runs.push([x, face.x + face.w]);
  return runs;
}

const HUNG = /^(wall-|cable-tray|pinboard|gpu-screen)/;
const isWindow = (entry) => entry.item === 'wall-window' || entry.fixture === 'glass-panel';
const sizeOf = (entry) => (entry.item ? itemSize(entry.item) : FIXTURES[entry.fixture]);
const boxOf = (d) => (d.fixture ? { x: d.x, y: d.y, w: FIXTURES[d.fixture].w, h: FIXTURES[d.fixture].h } : spriteBox(d.name, d.x, d.y));
const hangY = (room, h) => room.y + Math.round((room.wallH + h) / 2) - 1;
// Furniture against the wall never rises above the top of the wall.
const TOP_GAP = 3, HANG_GAP = 12;
const WINDOW_EVERY = 260;

function hangFirst(room, solid) {
  const { first } = styleOf(room);
  if (!first) return [];
  const { w, h } = itemSize(first), run = wallRuns(room, solid).find(([from, to]) => to - from >= w + 4);
  return run ? [{ name: first, x: Math.round(Math.max(run[0] + 2 + w / 2, Math.min((run[0] + run[1]) / 2, run[0] + 60))), y: hangY(room, h) }] : [];
}

// Everything hangs once, apart from windows. What is left of a long wall stays plain.
function dressWall(plan, room, solid) {
  const inside = room.id !== 'lobby' && doorway(plan, room).side === 'n', turn = seedOf(room.id) % 3, found = [];
  const { back } = styleOf(room), deck = [...back.slice(turn), ...back.slice(0, turn)].map((entry) => (inside && isWindow(entry) ? fix('glass-panel') : entry));
  let windows = Math.max(1, Math.round(room.w / WINDOW_EVERY));
  for (const [from, to] of wallRuns(room, solid).sort((a, b) => b[1] - b[0] - a[1] + a[0])) {
    const chosen = [];
    let used = 0;
    for (const entry of [...deck]) {
      const { w } = sizeOf(entry), again = isWindow(entry) ? windows : 1;
      for (let k = 0; k < again && used + w + HANG_GAP <= to - from; k++) {
        chosen.splice(k * 2, 0, entry);
        used += w + HANG_GAP;
        if (isWindow(entry)) windows--;
        if (!isWindow(entry) || !windows) deck.splice(deck.indexOf(entry), 1);
      }
    }
    const gap = (to - from - used + chosen.length * HANG_GAP) / (chosen.length + 1);
    let x = from + gap;
    for (const entry of chosen) {
      const { w, h, depth } = sizeOf(entry), left = Math.round(x), cx = Math.round(x + w / 2);
      x += w + gap;
      if (entry.fixture) { found.push({ fixture: entry.fixture, x: left, y: hangY(room, h) - h }); continue; }
      const y = HUNG.test(entry.item) ? hangY(room, h) : room.y + Math.max(room.wallH + depth, h + TOP_GAP);
      if (HUNG.test(entry.item) || clear(entry.item, cx, y, room, plan, solid)) found.push({ name: entry.item, x: cx, y, opts: entry.opts });
    }
  }
  return found;
}

// These need a wall behind them, or the front wall below them.
const LEANS = new Set(['fireplace', 'canvases', 'bookshelf']);
// Nothing stands in the gap between a desk and the wall, where nobody could reach it.
const gaps = new WeakMap();
function behindDesks(plan) {
  if (!gaps.has(plan)) gaps.set(plan, Object.values(plan.seats).map((s) => { const b = spriteBox(s.item, s.itemX, s.itemY); return { x: b.x, y: b.y - 26, w: b.w, h: 28 }; }));
  return gaps.get(plan);
}

function clear(name, x, y, room, plan, solid) {
  const box = spriteBox(name, x, y), { depth } = itemSize(name), foot = { x: box.x, y: y - Math.max(4, depth), w: box.w, h: Math.max(4, depth) };
  if (box.x < room.x + EDGE + 1 || box.x + box.w > room.x + room.w - EDGE - 1 || box.y < room.y + TOP_GAP || y > room.y + room.h - EDGE - 1 || foot.y < room.y + room.wallH) return false;
  if (LEANS.has(name) && foot.y > room.y + room.wallH + 6 && (name === 'fireplace' || y < room.y + room.h - EDGE - 8)) return false;
  const air = name === 'lamp' ? 12 : 2;
  return !solid.some((b) => hits(box, b, air)) && !behindDesks(plan).some((b) => touch(foot, b)) && isFree(plan, foot);
}

const MOST_BOXES = 3, STEP = 4;
const propOpts = (name) => (name === 'server-rack' ? { on: false } : undefined);

// Units go one by one into the corner or against the wall that is nearest to a corner, in turn at the back and
// at the front of the room. What does not fit is left out. A unit that fits where it stood before stays there.
function dressFloor(plan, room, solid, budget, kept) {
  const { units } = styleOf(room), found = [], seed = seedOf(room.id);
  const fits = (unit, x, y) => piecesOf(unit).every(([name, dx, dy]) => clear(name, x + dx, y + dy, room, plan, solid) && !found.some((d) => hits(spriteBox(name, x + dx, y + dy), boxOf(d), 5)));
  const has = (unit, name) => piecesOf(unit).some(([piece]) => piece === name);
  const limit = Math.max(2, Math.round((room.w * (room.h - room.wallH)) / 9000));
  const floorY = Math.max(room.y + room.wallH, ...plan.rows.filter((r) => r.room === room.id).map((r) => r.y + 7)), openY = (floorY + room.y + room.h) / 2;
  const placed = [];
  for (const unit of units) {
    if (placed.length === limit) break;
    const pieces = piecesOf(unit), boxes = pieces.map(([name, dx, dy]) => spriteBox(name, dx, dy));
    if (pieces.every(([name]) => found.some((d) => d.name === name)) || (has(unit, 'boxes') && !budget.boxes)) continue;
    const x0 = Math.min(...boxes.map((b) => b.x)), x1 = Math.max(...boxes.map((b) => b.x + b.w)), y0 = Math.min(...boxes.map((b) => b.y)), y1 = Math.max(...boxes.map((b) => b.y + b.h));
    const front = (placed.length + seed) % 2 === 1, before = kept.find((k) => k.unit === unit);
    let best = before && fits(unit, room.x + before.x, room.y + before.y) ? { x: room.x + before.x, y: room.y + before.y } : null;
    if (!best) {
      const step = ISLANDS.has(unit) ? STEP * 2 : STEP;
      let least = Infinity;
      for (let y = room.y + TOP_GAP - y0; y + y1 < room.y + room.h - EDGE; y += step) for (let x = room.x + EDGE + 2 - x0; x + x1 < room.x + room.w - EDGE; x += step) {
        const side = Math.min(x + x0 - room.x, room.x + room.w - x - x1), head = y + y0 - room.y, foot = room.y + room.h - y - y1;
        const cost = unit === 'hearth' ? Math.abs(x - room.x - room.w / 2) / 4 : ISLANDS.has(unit)
          ? Math.abs(x + (x0 + x1) / 2 - room.x - room.w / 2) + Math.abs(y + y1 - Math.min(26, (y1 - y0) / 2) - openY) * 0.7
          : side + Math.min(head, foot) + (front ? Math.min(60, foot) : Math.min(60, head)) * 0.5;
        if (cost < least && fits(unit, x, y)) { least = cost; best = { x, y }; }
      }
      // Alone in the middle of the floor it would look lost.
      if (least > 120) best = null;
    }
    if (!best) continue;
    placed.push({ unit, x: best.x - room.x, y: best.y - room.y });
    for (const [name, dx, dy] of pieces) found.push({ name, x: best.x + dx, y: best.y + dy, opts: propOpts(name) });
    if (has(unit, 'boxes')) budget.boxes--;
  }
  return { found, placed };
}

// Building --------------------------------------------------------------------

function paintBackdrop(c, plan) {
  px(c, plastic[0], 0, 0, plan.w, plan.h);
  for (let y = 0; y < plan.h; y += 8) for (let x = (y / 8) % 2 ? 4 : 0; x < plan.w; x += 8) px(c, mix(plastic[0], INK, 0.5), x, y, 3, 1);
}

// The tops of the walls between spaces. A lobby is open towards the hallway below it.
function paintPartitions(c, plan) {
  const strips = [];
  for (const { id, x, y, w, h } of spaces(plan)) {
    strips.push([x - EDGE, y - EDGE, w + EDGE * 2, EDGE * 2], [x - EDGE, y - EDGE, EDGE * 2, h + EDGE * 2], [x + w - EDGE, y - EDGE, EDGE * 2, h + EDGE * 2]);
    if (id !== 'lobby') strips.push([x - EDGE, y + h - EDGE, w + EDGE * 2, EDGE * 2]);
  }
  const hall = plan.corridors[0];
  strips.push([hall.x - EDGE, hall.y, EDGE * 2, hall.h], [hall.x + hall.w - EDGE, hall.y, EDGE * 2, hall.h]);
  for (const [inset, color] of [[0, INK], [1, plastic[2]], [2, plastic[1]]]) {
    for (const [x, y, w, h] of strips) px(c, color, x + inset, y + inset, w - inset * 2, h - inset * 2);
  }
}

const RUNNER = 8;
function paintCorridors(c, plan) {
  const [hall, lobby] = plan.corridors;
  clipped(c, hall, () => corridorFloor(c, hall));
  const half = Math.max(RUNNER, Math.round(hall.h * 0.2)), r = { x: hall.x + 6, y: hall.y + hall.h - 20 - half, w: hall.w - 12, h: half * 2 };
  for (const [inset, color] of [[0, blue[0]], [1, blue[2]], [3, blue[1]]]) px(c, color, r.x + inset, r.y + inset, r.w - inset * 2, r.h - inset * 2);
  for (let y = r.y + 5; y < r.y + r.h - 5; y += 3) for (let x = r.x + 5 + (y % 2) * 2; x < r.x + r.w - 5; x += 4) px(c, mix(blue[1], blue[2], 0.35), x, y, 2, 1);
  for (let d = 20; d < r.w - 20; d += 28) bitmap(c, ['...a...', '..aba..', '.ab.ba.', 'ab.c.ba', '.ab.ba.', '..aba..', '...a...'], r.x + d - 3, r.y + half - 3, { a: blue[3], b: blue[0], c: gold[1] });
  px(c, SHADOW, hall.x + lobby.w, hall.y + EDGE, hall.w - lobby.w, 4);
  for (const w of [3, 7]) px(c, SHADOW, hall.x + EDGE, hall.y, w, r.y - hall.y);
}

/** Lamps on the wall of the entrance hall, by the middle of their glass. */
export const sconces = ({ corridors: [, lobby], hall: { board, memorizer, manager } }) => [board.x + board.w + 12, manager.x + manager.w + 2, memorizer.x + memorizer.w + 14].filter((x) => x < lobby.x + lobby.w - 8).map((x) => ({ x, y: 40 }));

function paintSconce(c, { x, y }) {
  px(c, SHADOW, x - 3, y + 2, 9, 14);
  px(c, INK, x - 3, y + 5, 7, 11);
  px(c, gold[1], x - 2, y + 6, 5, 9);
  px(c, gold[3], x - 2, y + 6, 1, 9);
  px(c, INK, x - 6, y - 7, 13, 13);
  px(c, paper[4], x - 5, y - 6, 11, 11);
  px(c, gold[4], x - 4, y - 5, 10, 10);
  px(c, gold[3], x + 4, y - 5, 2, 10);
  px(c, gold[2], x - 5, y + 4, 11, 1);
}

// What marks out the places of the hall. All of it is flat, so everybody can walk on it.
function paintPlaces(c, plan) {
  const { hall: { nest, manager, memorizer, yard, wallH } } = plan, seed = 41;
  // Trodden earth and moss before the gate.
  const earth = mix(darkwood[2], wood[1], 0.55), moss = mix(green[1], darkwood[2], 0.25);
  for (const [grow, color] of [[3, mix(moss, INK, 0.3)], [2, moss], [-6, earth], [-15, mix(earth, wood[2], 0.3)]]) {
    for (let j = 0; j < 58; j++) {
      const half = Math.round((56 + grow) * Math.sqrt(Math.max(0, 1 - (j / (46 + grow)) ** 2)) + (rand(seed, j >> 1) - 0.5) * 5);
      if (half > 4 && j < 46 + grow) px(c, color, nest.x + 2 - Math.min(half, nest.x - 6), wallH + j, Math.min(half, nest.x - 6) + half, 1);
    }
  }
  for (let k = 0; k < 16; k++) {
    const a = 0.1 + (k / 15) * 2.9, x = Math.max(9, Math.round(nest.x + Math.cos(a) * 53)), y = Math.round(wallH + 5 + Math.sin(a) * 37);
    px(c, green[0], x - 1, y, 5, 2);
    px(c, green[2], x, y - 2, 1, 3);
    px(c, green[3], x + 2, y - 3, 1, 4);
  }
  for (const [dx, dy, w] of [[-12, 17, 13], [6, 25, 11], [-8, 34, 14]]) {
    px(c, mix(earth, INK, 0.5), nest.x + dx, wallH + dy + 1, w, 6);
    px(c, mix(plastic[2], paper[1], 0.3), nest.x + dx, wallH + dy, w, 5);
    px(c, mix(plastic[3], paper[2], 0.4), nest.x + dx + 1, wallH + dy, w - 2, 1);
  }
  // A runner from the manager's desk to the hallway.
  const x = manager.x + 48, y = manager.y + 40, h = plan.corridors[0].y + plan.corridors[0].h - 20 - 14 - y, field = mix(red[0], darkwood[1], 0.35);
  for (const [inset, color] of [[0, INK], [1, mix(gold[1], red[0], 0.35)], [2, mix(red[0], INK, 0.2)], [4, field]]) px(c, color, x + inset, y, 36 - inset * 2, h);
  for (let j = 8; j < h - 6; j += 14) for (let k = -3; k <= 3; k++) px(c, mix(field, red[1], 0.4), x + 18 - (3 - Math.abs(k)), y + j + k, (3 - Math.abs(k)) * 2 + 1, 1);
  // The Memorizer stands on a dark wooden step.
  const m = { x: memorizer.x - 4, y: wallH + 6, w: memorizer.w + 8, h: 64 };
  px(c, SHADOW, m.x + 2, m.y + m.h, m.w, 3);
  px(c, INK, m.x, m.y, m.w, m.h);
  px(c, darkwood[1], m.x + 1, m.y + 1, m.w - 2, m.h - 6);
  for (let j = 7; j < m.h - 6; j += 8) px(c, darkwood[0], m.x + 1, m.y + j, m.w - 2, 1);
  px(c, darkwood[3], m.x + 1, m.y + m.h - 6, m.w - 2, 1);
  px(c, darkwood[2], m.x + 1, m.y + m.h - 5, m.w - 2, 4);
  // Tiles where the snack table stands.
  const t = { x: yard.x + 62 - 48, y: yard.y + 100 - 34 };
  px(c, INK, t.x - 2, t.y - 2, 100, 52);
  px(c, mix(wood[2], plastic[2], 0.4), t.x - 1, t.y - 1, 98, 50);
  for (let j = 0; j < 4; j++) for (let i = 0; i < 8; i++) {
    const tone = (i + j) % 2 ? mix(paper[1], plastic[3], 0.45) : mix(plastic[2], teal[1], 0.22);
    px(c, tone, t.x + i * 12, t.y + j * 12, 12, 12);
    px(c, mix(tone, paper[4], 0.12), t.x + i * 12, t.y + j * 12, 12, 1);
  }
}

// The blackboard. What is on it is written by office.js, at the resolution of the screen.
function paintBoard(c, { hall: { board: { x, y, w, h } } }) {
  px(c, SHADOW, x + 2, y + h + 1, w, 3);
  px(c, INK, x - 1, y - 1, w + 2, h + 2);
  px(c, wood[2], x, y, w, h);
  px(c, wood[3], x, y, w, 1);
  px(c, wood[1], x, y + h - 1, w, 1);
  const inner = { x: x + 4, y: y + 4, w: w - 8, h: h - 11 }, slate = green[0];
  px(c, INK, inner.x - 1, inner.y - 1, inner.w + 2, inner.h + 2);
  px(c, slate, inner.x, inner.y, inner.w, inner.h);
  for (let k = 0; k < 90; k++) px(c, mix(slate, green[1], 0.25), inner.x + 2 + Math.floor(rand(k, 1) * (inner.w - 22)), inner.y + 2 + Math.floor(rand(k, 2) * (inner.h - 4)), 5 + Math.floor(rand(k, 3) * 13), 1);
  for (let u = 6; u < inner.w - 6; u += 4) px(c, green[2], inner.x + u, y + h - 24, 2, 1);
  px(c, wood[3], x + 2, y + h - 6, w - 4, 2);
  px(c, wood[0], x + 2, y + h - 4, w - 4, 1);
  [[14, 8, paper[4]], [25, 6, gold[3]], [34, 7, red[3]], [w - 34, 16, plastic[1]]].forEach(([dx, len, color]) => { px(c, INK, x + dx - 1, y + h - 9, len + 2, 4); px(c, color, x + dx, y + h - 8, len, 3); });
}

function paintRoom(c, plan, room) {
  const { floor, wall } = styleOf(room), seed = seedOf(room.id);
  const face = { x: room.x, y: room.y, w: room.w, h: room.wallH }, ground = { x: room.x, y: room.y + room.wallH, w: room.w, h: room.h - room.wallH };
  const easels = Object.values(plan.seats).filter((seat) => seat.room === room.id && seat.item === 'easel').map((seat) => ({ x: seat.itemX + 12, y: seat.itemY }));
  clipped(c, ground, () => floor(c, ground, seed, easels));
  clipped(c, face, () => wall(c, face, seed));
  px(c, INK, room.x, ground.y, room.w, 1);
  // The wall keeps the light off the floor at its foot, the left one more than the right one.
  px(c, SHADOW, room.x, ground.y + 1, room.w, 9);
  px(c, SHADOW, room.x, ground.y + 1, room.w, 4);
  px(c, SHADOW, room.x + EDGE, ground.y + 10, 7, ground.h - 10);
  px(c, SHADOW, room.x + EDGE, ground.y + 10, 3, ground.h - 10);
  px(c, SHADOW, room.x + EDGE, room.y, 3, room.wallH);
  px(c, SHADOW, room.x + room.w - EDGE - 2, room.y, 2, room.h);
}

function paintDoor(c, plan, room) {
  const door = doorway(plan, room), { side, x, y, w, h } = door, { accent } = DEPARTMENTS[room.id];
  const across = side === 'n' || side === 's';
  const hole = across ? { x, y: y - EDGE - 1, w, h: h + EDGE + (side === 's' ? EDGE : 0) + 1 } : { x: x - EDGE, y, w: w + EDGE * 2, h };
  clipped(c, hole, () => corridorFloor(c, hole, false));
  if (across) {
    // A door up to the hallway keeps its posts within the wall, clear of the entrance mat.
    const top = side === 'n' ? y + h - room.wallH - EDGE : hole.y - 2, tall = hole.y + hole.h + 2 - top;
    for (const jx of [x - 4, x + w]) {
      px(c, INK, jx - 1, top, 6, tall);
      px(c, accent[2], jx, top + 1, 4, tall - 2);
      px(c, accent[3], jx, top + 1, 1, tall - 2);
      px(c, accent[1], jx + 3, top + 1, 1, tall - 2);
    }
  } else {
    for (const jy of [y - 4, y + h]) {
      px(c, INK, hole.x - 2, jy - 1, hole.w + 4, 6);
      px(c, accent[2], hole.x - 1, jy, hole.w + 2, 4);
      px(c, accent[3], hole.x - 1, jy, hole.w + 2, 1);
      px(c, accent[1], hole.x - 1, jy + 3, hole.w + 2, 1);
    }
  }
  const mat = { s: [x + 3, y - 17, w - 6, 9], n: [x + 3, y + h + 4, w - 6, 9], w: [x + w + 4, y + 3, 9, h - 6], e: [x - 13, y + 3, 9, h - 6] }[side];
  framed(c, ...mat, accent[1], accent[2], accent[0]);
  const [mx, my, mw, mh] = mat;
  for (let v = 2; v < mh - 1; v += 2) for (let u = 2 + (v % 4 ? 1 : 0); u < mw - 2; u += 3) px(c, accent[2], mx + u, my + v, 1, 1);
}

function paintEntrance(c, plan) {
  const { x, y } = plan.entrance;
  const side = [['n', y], ['s', plan.h - y], ['w', x], ['e', plan.w - x]].sort((a, b) => a[1] - b[1])[0][0];
  const sign = side === 'n' || side === 'w' ? 1 : -1, upright = side === 'w' || side === 'e';
  const at = upright ? Math.min(Math.max(x, 4), plan.w - 4) : Math.min(Math.max(y, 4), plan.h - 4);
  // `along` runs beside the doors, `out` points into the building from them.
  const part = (color, along, out, length, thick) => {
    const start = sign > 0 ? at + out : at - out - thick;
    if (upright) px(c, color, start, y + along, thick, length); else px(c, color, x + along, start, length, thick);
  };
  part(INK, -9, 7, 18, 18);
  part(green[0], -8, 8, 16, 16);
  part(green[1], -6, 10, 12, 12);
  for (let j = 0; j < 5; j++) for (let i = 0; i < 4; i++) part(green[2], -5 + i * 3 + (j % 2), 11 + j * 2, 1, 1);
  part(INK, -19, -4, 38, 9);
  for (const along of [-18, 1]) {
    part(metal[4], along, -3, 17, 7);
    part(blue[4], along + 2, -2, 13, 5);
    part(blue[3], along + 2, 1, 13, 1);
    part('#ffffff', along + 5, -1, 5, 2);
  }
}

// Carpets take the colour of the department. The cast of Claude Code wears its clay all over and would vanish
// on it, so there clay only trims a dark blue carpet.
function carpetOf(id) {
  const { accent } = DEPARTMENTS[id];
  if (id === 'claude') return { rug: blue[0], weave: blue[1], trim: accent[2] };
  return { rug: mix(accent[0], accent[1], 0.4), weave: accent[1], trim: accent[2] };
}

function paintDeskRug(c, seat) {
  const { w } = itemSize(seat.item), x = seat.itemX - (w >> 1) - 6, y = seat.itemY - 12, rw = w + 12, rh = Math.max(24, seat.y + 6 - y);
  const { rug: field, weave, trim } = carpetOf(seat.room);
  px(c, SHADOW, x - 1, y + rh + 1, rw + 2, 1);
  px(c, INK, x - 1, y - 1, rw + 2, rh + 2);
  px(c, field, x, y, rw, rh);
  px(c, trim, x + 2, y + 2, rw - 4, rh - 4);
  px(c, field, x + 3, y + 3, rw - 6, rh - 6);
  for (let v = 5; v < rh - 4; v += 3) for (let u = 5 + (v % 2) * 3; u < rw - 6; u += 6) px(c, mix(field, weave, 0.5), x + u, y + v, 3, 1);
  for (let v = 1; v < rh; v += 2) { px(c, paper[2], x - 3, y + v, 2, 1); px(c, paper[2], x + rw + 1, y + v, 2, 1); }
}

let dressed = { plan: null, key: '', walls: new Map(), items: [], props: new Map() };
function dress(plan) {
  if (plan === dressed.plan) return dressed;
  const key = JSON.stringify([plan.rooms, plan.corridors, plan.seats]);
  if (key === dressed.key) {
    dressed.plan = plan;
    return dressed;
  }
  const solid = [...covered(plan), ...sconces(plan).map(({ x, y }) => ({ x: x - 8, y: y - 8, w: 17, h: 26 }))], walls = new Map(), items = [], props = new Map(), budget = { boxes: MOST_BOXES };
  const lobby = lobbyOf(plan);
  for (const room of [lobby, ...plan.rooms]) {
    const { accent } = signOf(room), first = hangFirst(room, solid), own = [...solid.filter((b) => hits(room, b, 20)), signRect(room), ...first.map(boxOf)];
    // Props stay where they were while their room keeps its size, so arrivals do not reshuffle it.
    const before = dressed.props.get(room.id), size = `${room.w}x${room.h}`;
    const floor = dressFloor(plan, room, own, budget, before?.size === size ? before.placed : []);
    const wall = dressWall(plan, room, [...own, ...floor.found.map(boxOf)]);
    walls.set(room.id, wall.filter((d) => d.fixture));
    props.set(room.id, { size, placed: floor.placed });
    const found = [...first, ...wall.filter((d) => d.name), ...floor.found];
    items.push(...found.map((d, i) => ({ name: d.name, x: d.x, y: d.y, opts: { accent, seed: Math.floor(rand(seedOf(room.id), i) * 1000), ...d.opts } })));
  }
  dressed = { plan, key, walls, items, props };
  return dressed;
}

export const roomDecor = (plan) => dress(plan).items;

let painted = { plan: null, key: '', layer: null };
export function drawBuilding(g, plan) {
  const { walls, key: dressing } = dress(plan);
  if (plan !== painted.plan || dressing !== painted.dressing) {
    const key = `${plan.w}x${plan.h} ${dressing}`;
    if (key !== painted.key) painted = { key, layer: paintBuilding(plan, walls) };
    Object.assign(painted, { plan, dressing });
  }
  g.imageSmoothingEnabled = false;
  g.drawImage(painted.layer, 0, 0);
}

function paintBuilding(plan, walls) {
  const layer = Object.assign(document.createElement('canvas'), { width: plan.w, height: plan.h }), c = layer.getContext('2d');
  paintBackdrop(c, plan);
  for (const room of spaces(plan)) paintRoom(c, plan, room);
  paintCorridors(c, plan);
  paintPlaces(c, plan);
  for (const seat of Object.values(plan.seats)) if (seat.item === 'desk') paintDeskRug(c, seat);
  paintPartitions(c, plan);
  for (const room of plan.rooms) paintDoor(c, plan, room);
  for (const room of spaces(plan)) {
    for (const f of walls.get(room.id)) {
      const { w, h, feet = [[0, h, w]], draw } = FIXTURES[f.fixture];
      for (const [fx, fy, fw] of feet) px(c, SHADOW, f.x + fx + 2, f.y + fy, fw - 1, 2);
      draw(c, f.x, f.y, seedOf(room.id) + f.x, room);
    }
    drawSign(c, room);
  }
  sconces(plan).forEach((at) => paintSconce(c, at));
  drawSign(c, machineOf(plan));
  paintChamber(c, plan.hall.council);
  paintBoard(c, plan);
  paintEntrance(c, plan);
  return layer;
}
