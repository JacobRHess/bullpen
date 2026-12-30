import { INK, RAMP } from './palette.js';

// The large pieces that give each department its own character. Same shape as the art in furniture.js:
// `base` draws the still part once, `live` draws what moves.
const { wood, darkwood, metal, plastic, paper, green, red, blue, gold, clay, teal, violet } = RAMP;

const legs = (a, xs, y, h, ramp) => { for (const x of xs) { a.box(x, y, 5, h, ramp, 1); a.r(x + 1, y + h - 2, 3, 1, ramp[0]); } };

function flask(a, x, y, ramp, wide) {
  const w = wide ? 9 : 5;
  a.r(x - 1, y - 11, 5, 11, INK); a.r(x - 1 - (w >> 2), y - 7, w + 2, 8, INK);
  a.r(x, y - 11, 3, 6, teal[4]); a.r(x - (w >> 2), y - 6, w, 6, teal[4]);
  a.r(x - (w >> 2), y - 4, w, 4, ramp[2]); a.r(x - (w >> 2), y - 4, w, 1, ramp[3]);
  a.r(x, y - 10, 1, 7, '#ffffff');
}

function bottle(a, x, y, ramp) {
  a.r(x - 1, y - 10, 7, 11, INK); a.r(x + 1, y - 13, 3, 4, INK);
  a.r(x, y - 9, 5, 9, ramp[2]); a.r(x, y - 9, 1, 9, ramp[3]); a.r(x + 2, y - 12, 1, 2, ramp[1]);
  a.r(x, y - 6, 5, 3, paper[4]); a.r(x + 1, y - 5, 3, 1, paper[0]);
}

// A picture on paper: a little landscape, a still life or a figure, never two alike beside each other.
function print(a, x, y, w, h, n) {
  a.r(x, y, w, h, INK); a.r(x + 1, y + 1, w - 2, h - 2, paper[4]);
  const [sky, land, mark] = [[blue[4], green[2], gold[3]], [clay[4], violet[2], red[2]], [teal[4], clay[2], paper[4]], [violet[4], blue[1], gold[4]]][n % 4];
  a.r(x + 2, y + 2, w - 4, h - 5, sky);
  for (let i = 0; i < w - 4; i++) { const up = Math.round((Math.sin((i + n * 5) / 2.2) + 1) * (h / 9)); a.r(x + 2 + i, y + h - 5 - up, 1, up + 2, land); }
  a.r(x + 4 + (n % 3), y + 4, 3, 3, mark);
}

const BRICK = ['#3a2328', '#573036', '#74423f', '#8f564b', '#ad705b'], LEATHER = ['#20403a', '#2f5a50', '#41776a', '#5b9684', '#83b7a1'], CARDS = [clay[2], blue[2], paper[1]];

export const CENTREPIECES = {
  // Flat pieces lie on the floor under a group and hold it together.
  'reading-rug': { w: 128, h: 58, depth: 58, flat: true,
    base(a) {
      const c = ['#3a1a24', '#54242f', '#6e323a', '#8d4a45', gold[1]];
      a.r(4, 0, 120, 58, INK); a.r(5, 1, 118, 56, c[2]); a.r(7, 3, 114, 52, c[0]); a.r(8, 4, 112, 50, gold[0]); a.r(9, 5, 110, 48, c[1]);
      for (let x = 14; x < 114; x += 8) for (const y of [8, 48]) { a.r(x, y + 1, 5, 1, c[3]); a.r(x + 2, y, 1, 3, c[3]); }
      a.r(15, 13, 98, 32, c[0]); a.r(16, 14, 96, 30, c[1]);
      for (let j = -11; j <= 11; j++) { const w = 38 - Math.abs(j) * 3; a.r(64 - w, 29 + j, w * 2, 1, c[2]); if (Math.abs(j) < 8) a.r(64 - w + 11, 29 + j, w * 2 - 22, 1, c[0]); }
      for (let y = 2; y < 57; y += 3) { a.r(1, y, 3, 1, paper[1]); a.r(124, y, 3, 1, paper[1]); }
    } },
  fireplace: { w: 60, h: 64, depth: 14,
    base(a) {
      a.shade(4, 56, 58, 9);
      a.box(4, 12, 52, 46, BRICK, 2);
      for (let j = 0; j < 10; j++) { const y = 17 + j * 4; a.r(5, y, 50, 1, BRICK[1]); for (let x = 5 + (j % 2 ? 5 : 1); x < 55; x += 10) a.r(x, y - 3, 1, 3, BRICK[1]); a.r(6 + ((j * 13) % 40), y - 3, 8, 1, BRICK[3]); }
      a.r(14, 24, 32, 34, INK); a.r(16, 22, 28, 3, INK); a.r(16, 25, 28, 32, '#1b1016'); a.r(18, 23, 24, 2, '#1b1016');
      a.r(16, 22, 28, 1, BRICK[4]); a.r(28, 18, 4, 5, BRICK[4]); a.r(28, 22, 4, 1, BRICK[2]);
      a.box(0, 8, 60, 6, wood, 2); a.r(3, 14, 54, 1, wood[0]);
      a.box(8, 57, 44, 6, metal, 2);
      a.r(19, 51, 22, 5, INK); a.r(20, 52, 20, 3, wood[1]); a.r(20, 52, 20, 1, wood[2]); a.r(23, 48, 14, 4, INK); a.r(24, 49, 12, 2, wood[2]); a.r(18, 55, 3, 2, metal[1]); a.r(39, 55, 3, 2, metal[1]);
      a.part(5, 0, 12, 8, (b) => { b.r(0, 5, 12, 3, blue[2]); b.r(0, 5, 12, 1, blue[3]); b.r(1, 2, 10, 3, red[2]); b.r(1, 2, 10, 1, red[3]); });
      a.part(44, 1, 9, 7, (b) => { b.r(1, 0, 7, 7, gold[2]); b.r(2, 1, 5, 5, paper[4]); b.r(4, 2, 1, 2, INK); b.r(4, 3, 2, 1, INK); b.r(0, 6, 9, 1, gold[1]); });
    },
    live(l, o) {
      const n = Math.floor(o.t * 7);
      [6, 10, 14, 11, 7].forEach((tall, i) => {
        const up = tall + [0, 2, 1, -1][(n + i * 3) % 4], x = 20 + i * 4;
        l.r(x, 51 - up, 4, up, clay[1]); l.r(x, 51 - Math.round(up * 0.7), 4, Math.round(up * 0.7), gold[2]); l.r(x + 1, 51 - Math.round(up * 0.45), 2, Math.round(up * 0.45), gold[4]);
      });
      l.p(23 + ((n * 5) % 14), 34 - (n % 6), gold[2]);
    } },
  armchair: { w: 34, h: 38, depth: 16,
    base(a) {
      a.shade(3, 31, 33, 8);
      a.r(3, 34, 4, 4, INK); a.r(27, 34, 4, 4, INK);
      a.box(3, 0, 28, 26, LEATHER, 2); a.r(4, 1, 26, 2, LEATHER[3]); a.r(7, 5, 20, 14, LEATHER[1]); a.r(7, 5, 20, 1, LEATHER[0]);
      for (const [x, y] of [[11, 9], [17, 9], [22, 9], [14, 14], [19, 14]]) a.p(x, y, LEATHER[3]);
      a.box(5, 18, 24, 10, LEATHER, 3); a.box(5, 27, 24, 8, LEATHER, 1);
      for (const x of [0, 26]) { a.box(x, 13, 8, 22, LEATHER, 2); a.r(x + 1, 14, 6, 3, LEATHER[3]); a.r(x + 1, 17, 6, 1, LEATHER[1]); }
    } },
  'tea-table': { w: 26, h: 28, depth: 10,
    base(a) {
      a.shade(5, 23, 20, 5);
      a.r(11, 14, 4, 11, INK); a.r(12, 14, 2, 10, wood[1]); a.r(7, 24, 12, 3, INK); a.r(8, 25, 10, 1, wood[2]);
      a.oval(12, 14, 12, 5, INK); a.oval(12, 13, 11, 4, wood[1]); a.oval(12, 12, 11, 4, wood[3]); a.r(6, 9, 11, 1, wood[4]);
      a.part(6, 5, 10, 8, (b) => { b.r(2, 1, 6, 6, paper[3]); b.r(2, 1, 1, 6, paper[4]); b.r(7, 2, 1, 5, paper[1]); b.r(3, 0, 4, 1, red[2]); b.r(8, 3, 2, 1, paper[2]); b.r(0, 3, 2, 1, paper[2]); });
      a.r(17, 11, 5, 4, INK); a.r(18, 11, 3, 3, red[2]);
    },
    live(l, o) { const n = Math.floor(o.t * 2); for (let i = 0; i < 2; i++) { const k = (n + i * 3) % 6; l.p(10 + ((k + i) % 2), 3 - k, k < 4 ? plastic[4] : plastic[3]); } } },
  'lounge-rug': { w: 112, h: 60, depth: 60, flat: true,
    base(a) {
      const c = ['#241a3e', '#3a2a66', '#4a3780', '#6b52ae'];
      a.r(3, 0, 106, 60, INK); a.r(4, 1, 104, 58, c[2]); a.r(6, 3, 100, 54, c[0]); a.r(7, 4, 98, 52, c[1]);
      for (let r = 0; r < 3; r++) { a.oval(56, 30, 40 - r * 12, 20 - r * 6, c[2]); a.oval(56, 30, 38 - r * 12, 18 - r * 6, c[1]); }
      for (let y = 2; y < 59; y += 3) { a.r(1, y, 2, 1, plastic[3]); a.r(109, y, 2, 1, plastic[3]); }
    } },
  sofa: { w: 76, h: 38, depth: 16,
    base(a) {
      a.shade(3, 31, 75, 8);
      for (const x of [4, 67]) a.r(x, 34, 5, 4, INK);
      a.box(3, 0, 70, 26, plastic, 3); a.r(4, 1, 68, 2, plastic[4]); a.r(37, 3, 2, 15, plastic[2]);
      for (const x of [9, 40]) { a.r(x, 6, 26, 12, '#8e88a0'); a.r(x, 6, 26, 1, plastic[2]); }
      for (const x of [6, 38]) a.box(x, 17, 33, 11, plastic, 3);
      a.box(6, 27, 65, 8, plastic, 2);
      for (const x of [0, 68]) { a.box(x, 12, 8, 23, plastic, 3); a.r(x + 1, 13, 6, 3, plastic[4]); a.r(x + 1, 16, 6, 1, plastic[2]); }
      a.part(11, 8, 13, 12, (b) => { b.r(1, 0, 11, 12, violet[2]); b.r(0, 1, 13, 10, violet[2]); b.r(1, 0, 10, 1, violet[3]); b.r(0, 1, 1, 9, violet[3]); b.r(4, 4, 5, 4, violet[1]); });
      a.part(53, 9, 12, 11, (b) => { b.r(1, 0, 10, 11, gold[2]); b.r(0, 1, 12, 9, gold[2]); b.r(1, 0, 9, 1, gold[4]); b.r(1, 9, 10, 1, gold[1]); });
    } },
  'coffee-table': { w: 46, h: 24, depth: 14,
    base(a) {
      a.shade(3, 18, 44, 6);
      for (const x of [3, 38]) { a.r(x, 13, 5, 11, INK); a.r(x + 1, 13, 3, 10, metal[3]); }
      a.box(0, 3, 46, 13, darkwood, 3); a.r(1, 13, 44, 2, darkwood[1]); a.r(5, 6, 14, 1, darkwood[2]); a.r(24, 10, 16, 1, darkwood[2]);
      a.r(6, 4, 13, 8, INK); a.r(7, 5, 11, 6, blue[2]); a.r(7, 5, 11, 1, blue[3]); a.r(9, 7, 7, 1, paper[4]); a.r(21, 5, 11, 6, INK); a.r(22, 6, 9, 4, paper[4]); a.r(23, 7, 5, 1, paper[1]);
      a.part(35, 0, 7, 9, (b) => { b.r(1, 4, 5, 5, violet[3]); b.r(1, 4, 1, 5, violet[4]); b.r(0, 1, 3, 2, green[3]); b.r(4, 0, 3, 2, green[2]); b.r(3, 2, 1, 2, green[2]); });
    } },
  'lab-mat': { w: 128, h: 52, depth: 52, flat: true,
    base(a) {
      const c = ['#3f7f79', '#4e918a', '#5c9f97'];
      for (let j = 0; j < 52; j++) { const cut = Math.max(0, 8 - j, j - 43); a.r(cut, j, 128 - cut * 2, 1, teal[1]); if (j > 0 && j < 51) a.r(cut + 1, j, 126 - cut * 2, 1, teal[2]); if (j > 1 && j < 50) a.r(cut + 3, j, 122 - cut * 2, 1, c[0]); }
      for (let y = 8; y < 46; y += 9) for (let x = 12 + (y % 2 ? 8 : 0); x < 114; x += 16) { a.r(x + 2, y, 4, 1, c[2]); a.r(x + 1, y + 1, 1, 2, c[1]); a.r(x + 6, y + 1, 1, 2, c[1]); }
    } },
  'culture-tank': { w: 38, h: 70, depth: 14,
    base(a) {
      a.shade(3, 62, 37, 9);
      a.box(1, 56, 36, 13, metal, 3); a.r(5, 61, 12, 4, metal[0]); a.r(6, 62, 7, 1, teal[3]); a.r(22, 61, 3, 3, red[2]); a.r(28, 61, 3, 3, gold[2]);
      a.box(3, 0, 32, 9, metal, 3); a.r(10, 1, 3, 1, '#ffffff'); a.box(14, 2, 10, 4, metal, 1);
      a.r(4, 9, 30, 48, INK); a.r(5, 9, 28, 47, teal[0]); a.r(6, 12, 26, 44, '#0f5a50'); a.r(9, 12, 18, 44, '#15705f'); a.r(6, 12, 26, 1, teal[3]);
      for (let j = 0; j < 38; j++) {
        const s = Math.round(Math.sin(j / 4) * 7), y = 15 + j;
        if (j % 4 === 1) a.r(19 - Math.abs(s), y, Math.abs(s) * 2 + 1, 1, teal[2]);
        a.r(18 + s, y, 2, 1, teal[4]); a.r(18 - s, y, 2, 1, teal[3]);
      }
      a.r(7, 13, 2, 38, teal[3]); a.r(7, 13, 1, 30, teal[4]); a.r(30, 13, 2, 42, teal[0]);
      a.r(3, 54, 32, 3, INK); a.r(4, 54, 30, 2, metal[4]);
    },
    live(l, o) { for (let i = 0; i < 4; i++) { const k = Math.floor(o.t * 5 + i * 11) % 40; l.r([11, 25, 14, 28][i], 52 - k, i % 2 ? 1 : 2, i % 2 ? 1 : 2, teal[4]); } } },
  'microscope-table': { w: 62, h: 50, depth: 18,
    base(a) {
      a.shade(3, 43, 60, 8);
      a.box(2, 24, 58, 23, metal, 3); a.r(3, 47, 56, 2, INK); a.r(5, 27, 24, 17, metal[1]); a.panel(6, 28, 22, 15, teal, 2); a.r(13, 34, 8, 1, metal[4]); a.r(13, 35, 8, 1, teal[0]); a.r(33, 27, 24, 17, metal[1]); a.r(34, 28, 22, 15, metal[0]); a.r(34, 35, 22, 2, metal[3]);
      a.r(36, 31, 6, 4, CARDS[0]); a.r(44, 30, 8, 5, CARDS[1]); a.r(37, 39, 14, 4, CARDS[2]);
      a.box(0, 15, 62, 11, metal, 4); a.r(1, 23, 60, 2, metal[2]);
      a.part(8, 0, 17, 21, (b) => { b.r(1, 18, 15, 3, plastic[2]); b.r(1, 18, 15, 1, plastic[4]); b.r(12, 5, 3, 14, plastic[3]); b.r(14, 5, 1, 14, plastic[2]); b.r(5, 5, 8, 3, plastic[4]); b.r(5, 0, 4, 9, plastic[4]); b.r(8, 0, 1, 9, plastic[3]); b.r(5, 0, 4, 1, INK); b.r(6, 9, 2, 4, metal[2]); b.r(2, 14, 11, 2, metal[2]); b.r(5, 13, 5, 1, teal[4]); });
      for (const [x, c] of [[31, teal], [40, violet]]) { a.oval(x + 3, 20, 4, 2, INK); a.oval(x + 3, 19, 3, 1, c[4]); a.r(x + 2, 19, 3, 1, c[2]); }
      a.r(48, 16, 11, 7, INK); a.r(49, 17, 9, 5, paper[4]); a.r(50, 18, 5, 1, paper[1]); a.r(50, 20, 7, 1, paper[1]);
    } },
  'bay-mat': { w: 128, h: 50, depth: 50, flat: true,
    base(a) {
      a.r(0, 0, 128, 50, '#2f2831'); a.r(6, 6, 116, 38, '#635759'); a.r(6, 6, 116, 1, '#75686a');
      const stripe = (x, y) => ((x + y) % 12 < 6 ? '#a97a2c' : '#2f2831');
      for (let i = 0; i < 128; i++) for (let j = 0; j < 5; j++) { a.p(i, j, stripe(i, j)); a.p(i, 45 + j, stripe(i, 45 + j)); }
      for (let j = 5; j < 45; j++) for (let i = 0; i < 5; i++) { a.p(i, j, stripe(i, j)); a.p(123 + i, j, stripe(123 + i, j)); }
      for (let x = 14; x < 118; x += 8) for (let y = 12; y < 42; y += 6) a.r(x + (y % 4 ? 3 : 0), y, 3, 1, '#6c6062');
    } },
  kart: { w: 78, h: 44, depth: 18,
    base(a) {
      a.shade(4, 36, 74, 8);
      for (const x of [27, 46]) { a.r(x, 33, 8, 10, INK); a.r(x + 1, 34, 6, 1, red[3]); a.r(x + 2, 35, 4, 6, red[2]); a.r(x + 1, 41, 6, 1, red[1]); }
      a.r(8, 28, 62, 7, INK); a.r(9, 29, 60, 5, metal[2]); a.r(9, 29, 60, 1, metal[4]);
      a.part(44, 14, 31, 16, (b) => { for (let j = 0; j < 14; j++) b.r(0, j + 1, Math.min(31, 13 + Math.round(j * 1.6)), 1, clay[2]); b.r(0, 1, 13, 1, clay[4]); for (let j = 1; j < 12; j++) b.p(13 + Math.round((j - 1) * 1.6), j + 1, clay[3]); b.r(0, 13, 31, 2, clay[1]); b.r(7, 6, 7, 6, paper[4]); b.r(10, 7, 2, 4, INK); });
      a.part(20, 4, 17, 25, (b) => { b.r(0, 0, 7, 22, darkwood[1]); b.r(0, 0, 7, 1, darkwood[3]); b.r(0, 0, 1, 22, darkwood[2]); b.r(3, 16, 14, 7, darkwood[1]); b.r(4, 16, 13, 2, darkwood[3]); });
      a.line(47, 14, 41, 10, metal[3], 2); a.r(37, 5, 4, 10, INK); a.r(38, 6, 2, 8, metal[3]);
      a.part(2, 12, 18, 17, (b) => { b.r(2, 3, 14, 14, metal[3]); b.r(2, 3, 14, 1, metal[4]); for (let y = 6; y < 13; y += 2) b.r(4, y, 10, 1, metal[1]); b.r(5, 0, 7, 3, gold[2]); b.r(5, 0, 7, 1, gold[3]); b.r(0, 13, 4, 3, metal[2]); });
      for (const x of [16, 63]) { a.oval(x, 32, 10, 10, INK); a.oval(x, 32, 9, 9, metal[0]); a.oval(x - 1, 31, 8, 8, plastic[1]); a.oval(x, 32, 5, 5, INK); a.oval(x, 32, 4, 4, metal[3]); a.r(x - 3, 29, 4, 1, metal[4]); a.oval(x, 32, 1, 1, metal[0]); }
    } },
  tyres: { w: 28, h: 34, depth: 12,
    base(a) {
      a.shade(3, 27, 26, 7);
      for (const y of [25, 17, 9]) { a.oval(13, y + 4, 13, 5, INK); a.r(0, y, 27, 5, INK); a.oval(13, y + 3, 12, 4, metal[0]); a.r(1, y, 25, 4, metal[0]); a.oval(13, y - 1, 12, 5, plastic[1]); for (let x = 3; x < 25; x += 3) a.r(x, y + 4, 1, 3, plastic[2]); }
      a.oval(13, 8, 13, 6, INK); a.oval(13, 8, 12, 5, plastic[1]); a.r(6, 3, 13, 1, plastic[2]); a.oval(13, 8, 6, 2, INK); a.r(8, 10, 11, 1, plastic[2]);
    } },
  'studio-rug': { w: 124, h: 50, depth: 50, flat: true,
    base(a) {
      a.oval(62, 25, 61, 24, INK); a.oval(62, 25, 60, 23, '#7c3f4b'); a.oval(62, 25, 57, 21, '#a7626a'); a.oval(62, 25, 55, 20, '#8a4a55');
      for (let k = 0; k < 28; k++) { const t = (k / 28) * 6.283; a.r(61 + Math.round(Math.cos(t) * 48), 25 + Math.round(Math.sin(t) * 16), 3, 1, '#b97a78'); }
      a.oval(62, 25, 38, 12, '#7c3f4b'); a.oval(62, 25, 36, 11, '#8a4a55');
    } },
  softbox: { w: 32, h: 62, depth: 10,
    base(a) {
      a.shade(5, 55, 24, 6);
      a.r(14, 22, 3, 32, INK); a.r(15, 22, 1, 32, metal[3]); a.line(15, 46, 5, 58, metal[2], 2); a.line(15, 46, 25, 58, metal[2], 2); a.line(15, 48, 15, 60, metal[3], 2);
      a.box(0, 0, 31, 24, plastic, 1); a.r(3, 3, 25, 18, paper[2]); a.r(4, 4, 23, 16, paper[4]); a.r(15, 4, 1, 16, paper[3]); a.r(4, 12, 23, 1, paper[3]); a.r(12, 23, 7, 5, INK); a.r(13, 24, 5, 3, metal[2]);
    } },
  bust: { w: 26, h: 58, depth: 12,
    base(a) {
      a.shade(3, 51, 24, 7);
      a.box(2, 30, 22, 26, paper, 2); a.r(5, 34, 16, 17, paper[1]); a.r(6, 35, 15, 16, paper[3]); a.box(0, 27, 26, 5, paper, 3); a.box(0, 53, 26, 5, paper, 2);
      a.part(4, 1, 18, 26, (b) => {
        b.r(3, 20, 12, 5, plastic[4]); b.r(1, 22, 16, 4, plastic[4]); b.r(13, 21, 4, 5, plastic[3]); b.r(6, 15, 6, 6, plastic[4]); b.r(10, 15, 2, 6, plastic[3]);
        b.r(4, 3, 11, 13, plastic[4]); b.r(3, 6, 1, 6, plastic[4]); b.r(13, 5, 2, 11, plastic[3]); b.r(3, 1, 12, 4, paper[4]); b.r(5, 0, 8, 1, paper[4]); b.r(12, 1, 3, 4, plastic[4]); b.r(4, 5, 9, 1, plastic[3]);
        b.r(5, 7, 3, 1, plastic[2]); b.r(10, 7, 3, 1, plastic[2]); b.r(8, 8, 1, 4, '#ffffff'); b.r(9, 8, 1, 4, plastic[3]); b.r(7, 14, 4, 1, plastic[2]);
      });
    } },
  'paint-cart': { w: 38, h: 44, depth: 14,
    base(a) {
      a.shade(3, 37, 36, 7);
      for (const x of [2, 31]) { a.box(x, 14, 5, 26, wood, 2); a.oval(x + 2, 41, 2, 2, INK); a.p(x + 2, 41, metal[3]); }
      a.box(0, 28, 38, 7, wood, 2); a.box(0, 13, 38, 7, wood, 3);
      [red, gold, teal, blue].forEach((c, i) => a.part(3 + i * 8, 22, 6, 6, (b) => { b.r(0, 1, 6, 5, c[2]); b.r(0, 0, 6, 1, c[4]); b.r(5, 1, 1, 5, c[1]); }));
      a.part(4, 0, 11, 13, (b) => { for (const [x, y, c] of [[1, 2, red], [4, 0, blue], [6, 3, green], [9, 1, gold]]) { b.r(x, y + 3, 1, 6, wood[4]); b.r(x, y, 1, 3, c[2]); } b.r(1, 8, 9, 5, plastic[4]); b.r(8, 8, 2, 5, plastic[3]); });
      a.part(18, 6, 16, 8, (b) => { b.oval(7, 4, 7, 3, wood[4]); b.oval(7, 5, 6, 2, wood[3]); for (const [x, y, c] of [[3, 3, red], [6, 2, blue], [10, 3, gold], [9, 5, violet]]) b.r(x, y, 2, 1, c[2]); });
    } },
  'crash-cart': { w: 38, h: 52, depth: 14,
    base(a) {
      a.shade(3, 45, 36, 7);
      for (const x of [3, 31]) { a.r(x, 28, 4, 20, INK); a.r(x + 1, 28, 2, 19, metal[3]); a.oval(x + 1, 49, 2, 2, INK); a.p(x + 1, 49, metal[3]); }
      a.box(1, 40, 36, 5, metal, 2); a.box(8, 34, 18, 7, metal, 1); a.r(10, 37, 9, 1, metal[3]);
      a.box(6, 0, 27, 20, plastic, 1); a.r(8, 2, 23, 15, '#11131d'); for (let i = 0; i < 7; i++) a.r(25 - i, 3 + i, 3, 1, '#191d2b'); a.r(17, 20, 5, 5, INK); a.r(18, 20, 3, 5, metal[2]);
      a.box(0, 24, 38, 6, metal, 3); a.box(6, 22, 20, 5, plastic, 3); a.r(8, 24, 16, 1, plastic[4]);
    } },
  battery: { w: 32, h: 50, depth: 14,
    base(a) {
      a.shade(3, 43, 31, 8);
      a.box(0, 0, 32, 48, metal, 1); a.r(3, 48, 5, 2, INK); a.r(24, 48, 5, 2, INK); a.r(1, 1, 30, 3, metal[2]);
      a.r(4, 7, 24, 11, INK); a.r(5, 8, 22, 9, blue[0]); a.stamp(14, 8, ['..aa', '.aa.', 'aaaa', '..aa', '.aa.', 'aa..', 'a...'], { a: gold[3] });
      for (let k = 0; k < 3; k++) { a.panel(4, 21 + k * 8, 24, 7, metal, 2); for (let x = 7; x < 20; x += 2) a.r(x, 23 + k * 8, 1, 3, metal[0]); a.r(23, 24 + k * 8, 3, 1, blue[2]); }
    } },
  'uplink-dish': { w: 50, h: 66, depth: 14,
    base(a) {
      a.shade(6, 58, 38, 8);
      a.r(22, 34, 6, 24, INK); a.r(23, 34, 4, 24, metal[2]); a.r(23, 34, 1, 24, metal[4]); a.line(23, 46, 10, 62, metal[2], 3); a.line(24, 46, 37, 62, metal[1], 3); a.box(17, 57, 16, 7, metal, 2);
      a.oval(24, 20, 21, 19, INK); a.oval(24, 20, 20, 18, metal[2]); a.oval(23, 19, 19, 17, metal[4]); a.oval(25, 21, 17, 15, metal[3]); a.oval(27, 23, 12, 10, '#a3aab8');
      a.line(10, 10, 25, 20, metal[1]); a.line(41, 12, 27, 20, metal[1]); a.line(25, 36, 26, 23, metal[1]);
      a.r(22, 16, 9, 9, INK); a.r(23, 17, 7, 7, green[2]); a.r(23, 17, 7, 1, green[4]); a.r(25, 19, 3, 3, green[0]);
    } },
  'small-computer': { w: 50, h: 50, depth: 16,
    base(a) {
      a.shade(3, 42, 48, 8);
      a.box(2, 22, 46, 25, darkwood, 2); a.r(5, 26, 40, 18, darkwood[0]); for (const x of [6, 26]) { a.panel(x, 27, 18, 16, darkwood, 2); a.r(x + 6, 33, 6, 1, gold[2]); } a.r(3, 47, 6, 2, INK); a.r(41, 47, 6, 2, INK);
      a.box(0, 17, 50, 8, darkwood, 3);
      a.box(5, 2, 27, 18, metal, 1); a.r(6, 3, 25, 2, metal[3]); for (let x = 8; x < 23; x += 2) a.r(x, 8, 1, 8, metal[0]); a.r(26, 7, 3, 9, green[0]); a.r(26, 7, 3, 1, green[2]);
      a.part(36, 9, 10, 10, (b) => { b.r(1, 6, 8, 4, plastic[4]); b.r(1, 9, 8, 1, plastic[3]); b.r(1, 0, 1, 6, metal[1]); b.r(8, 0, 1, 6, metal[1]); b.r(3, 7, 1, 1, green[3]); });
      a.curve(32, 14, 40, 26, 48, 20, (x, y) => a.p(x, y, green[2]));
    } },
  'long-planter': { w: 66, h: 40, depth: 12,
    base(a, o) {
      a.shade(3, 34, 64, 7);
      for (let i = 0; i < 9; i++) {
        const x = 6 + i * 7, y = 9 + ((i * 5) % 4) * 2;
        a.part(x - 7, y - 7, 15, 17, (b) => { b.oval(7, 8, 6, 6, green[1]); b.oval(6, 6, 4, 3, green[2]); b.r(4, 4, 4, 1, green[3]); });
        if (i % 3 === o.v % 3) { a.r(x - 2, y - 3, 3, 3, red[3]); a.p(x - 1, y - 2, gold[4]); }
      }
      a.box(0, 20, 66, 18, wood, 2); a.r(1, 21, 64, 2, wood[3]); a.r(1, 29, 64, 1, wood[1]); for (const x of [10, 32, 54]) a.r(x, 23, 1, 13, wood[1]); a.r(4, 38, 6, 2, INK); a.r(56, 38, 6, 2, INK);
    } },
  bench: { w: 62, h: 30, depth: 12,
    base(a) {
      a.shade(3, 24, 60, 6);
      for (const x of [4, 53]) { a.r(x, 2, 5, 28, INK); a.r(x + 1, 3, 3, 26, metal[2]); a.r(x + 1, 3, 1, 26, metal[3]); }
      a.box(0, 0, 62, 6, wood, 3); a.box(0, 7, 62, 6, wood, 2); a.box(0, 15, 62, 9, wood, 3); a.r(3, 19, 56, 1, wood[2]); a.r(1, 21, 60, 2, wood[1]);
    } },
  'cooling-unit': { w: 46, h: 62, depth: 18,
    base(a) {
      a.shade(3, 55, 45, 9);
      a.box(1, 0, 44, 60, metal, 3); a.r(4, 60, 7, 2, INK); a.r(35, 60, 7, 2, INK);
      a.r(2, 1, 42, 3, metal[4]); for (let x = 5; x < 41; x += 3) a.r(x, 5, 2, 3, metal[1]);
      a.box(5, 11, 36, 30, metal, 1); a.oval(23, 26, 13, 13, INK); a.oval(23, 26, 12, 12, metal[0]);
      for (const [x, y, w, h] of [[21, 15, 4, 8], [21, 29, 4, 8], [12, 24, 8, 4], [26, 24, 8, 4]]) { a.r(x, y, w, h, metal[2]); a.r(x, y, w, 1, metal[3]); }
      a.oval(23, 26, 3, 3, INK); a.oval(23, 26, 2, 2, blue[2]);
      for (const r of [7, 11]) for (let k = 0; k < 40; k++) a.p(23 + Math.round(Math.cos(k * 0.157) * r), 26 + Math.round(Math.sin(k * 0.157) * r), metal[3]);
      for (let y = 44; y < 56; y += 3) { a.r(5, y, 25, 2, metal[1]); a.r(5, y + 2, 25, 1, metal[4]); }
      a.box(32, 44, 10, 12, metal, 2); a.r(34, 46, 6, 3, blue[0]); a.r(34, 46, 3, 1, blue[3]); a.r(34, 51, 2, 2, red[2]); a.r(38, 51, 2, 2, green[2]);
      a.r(2, 57, 42, 2, blue[1]);
    } },
  cables: { w: 74, h: 18, depth: 18, flat: true,
    base(a) {
      const run = (y0, cy, y1, c, dark) => a.curve(1, y0, 37, cy, 72, y1, (x, y) => { a.r(x, y - 1, 1, 4, INK); a.p(x, y, c); a.p(x, y + 1, dark); });
      run(4, 16, 3, blue[3], blue[1]); run(9, -2, 11, teal[2], teal[1]); run(13, 20, 7, plastic[3], plastic[2]);
      a.box(29, 3, 16, 11, metal, 2); for (let i = 0; i < 4; i++) a.r(31 + i * 3, 7, 2, 4, INK);
    } },
  'still-life': { w: 58, h: 56, depth: 20,
    base(a) {
      a.shade(3, 48, 56, 10);
      a.r(1, 26, 56, 26, INK); a.r(2, 27, 54, 12, paper[3]); a.r(2, 27, 54, 1, paper[4]); a.r(2, 39, 54, 12, paper[2]);
      for (let x = 4; x < 54; x += 7) { a.r(x, 40, 2, 11, paper[1]); a.r(x + 2, 39, 2, 12, paper[3]); }
      for (let x = 1; x < 57; x += 6) a.r(x, 51, 3, 2, INK);
      for (let x = 3; x < 55; x += 8) a.r(x, 48, 4, 1, red[3]);
      legs(a, [5, 48], 50, 6, wood);
      a.part(8, 8, 16, 26, b => {
        b.r(4, 11, 8, 14, blue[2]); b.r(2, 14, 12, 8, blue[2]); b.r(4, 12, 2, 12, blue[3]); b.r(3, 17, 10, 2, paper[4]); b.r(5, 10, 6, 2, blue[1]);
        for (const [x, y, c] of [[1, 4, red[2]], [7, 0, gold[3]], [11, 4, violet[3]], [5, 5, clay[3]]]) { b.r(x, y, 5, 5, c); b.r(x + 2, y + 2, 1, 1, paper[4]); }
        b.r(4, 9, 1, 2, green[2]); b.r(9, 8, 1, 3, green[2]); b.r(12, 9, 2, 1, green[3]);
      });
      a.part(28, 24, 20, 11, b => {
        b.r(0, 5, 20, 3, clay[1]); b.r(2, 8, 16, 2, clay[0]); b.r(0, 5, 20, 1, clay[2]);
        b.oval(5, 4, 3, 2, red[2]); b.r(4, 2, 2, 1, red[4]); b.oval(11, 3, 3, 2, gold[3]); b.oval(16, 4, 2, 2, green[3]); b.r(10, 1, 2, 1, gold[4]);
      });
      a.oval(42, 37, 3, 2, INK); a.oval(42, 37, 2, 1, clay[3]);
    } },
  'drying-rack': { w: 50, h: 62, depth: 14,
    base(a, o) {
      a.shade(3, 56, 47, 8);
      for (const x of [1, 45]) { a.box(x, 1, 4, 58, wood, 2); a.r(x - 1, 58, 6, 4, INK); a.r(x, 59, 4, 2, wood[1]); }
      a.box(1, 54, 48, 4, wood, 1);
      for (const [y, n] of [[4, 0], [30, 2]]) {
        a.r(5, y, 40, 2, INK); a.r(5, y, 40, 1, metal[4]);
        for (let i = 0; i < 2; i++) { print(a, 7 + i * 19, y + 3, 17, 20, o.v + n + i); a.r(11 + i * 19, y - 1, 3, 5, INK); a.r(12 + i * 19, y, 1, 3, gold[2]); }
      }
    } },
  canvases: { w: 60, h: 62, depth: 12,
    base(a) {
      a.shade(3, 55, 57, 8);
      a.box(22, 0, 37, 58, wood, 2); a.r(25, 3, 31, 52, paper[2]); a.r(25, 28, 31, 2, wood[1]); a.r(39, 3, 2, 52, wood[1]);
      a.box(0, 13, 44, 47, wood, 3);
      a.r(3, 16, 38, 41, blue[4]); a.r(3, 16, 38, 12, clay[4]); a.r(3, 24, 38, 6, gold[4]);
      a.oval(28, 27, 6, 6, gold[3]); a.oval(27, 26, 3, 3, gold[4]);
      for (let i = 0; i < 38; i++) {
        const far = Math.round(Math.sin(i / 5) * 4 + 6), near = Math.round(Math.sin(i / 8 + 2) * 5 + 8);
        a.r(3 + i, 40 - far, 1, far + 5, violet[2]); a.r(3 + i, 41 - far, 1, 1, violet[3]);
        a.r(3 + i, 50 - near, 1, near + 7, green[1]); a.p(3 + i, 50 - near, green[3]);
      }
      for (let i = 0; i < 11; i++) a.r(24 + ((i * 7) % 9), 46 + i, 3 + (i % 4), 1, i % 2 ? blue[3] : paper[4]);
    } },
  workbench: { w: 72, h: 50, depth: 22,
    base(a) {
      a.shade(3, 43, 70, 9);
      legs(a, [3, 64], 28, 22, darkwood); a.box(8, 38, 56, 6, darkwood, 1);
      a.r(12, 32, 15, 7, INK); a.r(13, 33, 13, 5, metal[2]); a.r(30, 33, 12, 6, INK); a.r(31, 34, 10, 4, clay[2]);
      a.box(0, 16, 72, 15, wood, 3); a.r(1, 27, 70, 3, wood[1]); a.r(1, 26, 70, 1, wood[0]);
      for (const [x, y, w] of [[8, 19, 18], [35, 22, 22], [20, 24, 14]]) a.r(x, y, w, 1, wood[2]);
      a.part(4, 8, 20, 14, b => {
        b.r(2, 5, 16, 4, blue[2]); b.r(2, 5, 16, 1, blue[3]); b.r(6, 9, 8, 4, blue[1]); b.r(3, 1, 5, 5, metal[3]); b.r(12, 1, 5, 5, metal[3]); b.r(3, 1, 5, 1, metal[4]); b.r(12, 1, 5, 1, metal[4]);
        b.r(8, 3, 4, 2, metal[1]); b.r(17, 6, 3, 1, metal[4]);
      });
      a.part(29, 18, 16, 6, b => { b.r(0, 1, 5, 4, metal[3]); b.r(5, 2, 11, 2, red[2]); b.r(5, 2, 11, 1, red[3]); });
      a.part(50, 6, 18, 17, b => { b.r(2, 13, 14, 3, plastic[2]); b.r(7, 4, 3, 10, metal[3]); b.r(5, 1, 9, 5, gold[2]); b.r(5, 1, 9, 1, gold[3]); b.r(13, 2, 2, 3, metal[2]); });
      for (const x of [33, 37, 46]) a.p(x, 25, metal[4]);
    } },
  'tool-chest': { w: 42, h: 50, depth: 16,
    base(a) {
      a.shade(3, 43, 40, 9);
      for (const x of [4, 32]) { a.r(x, 45, 6, 5, INK); a.r(x + 2, 46, 2, 2, metal[3]); }
      a.box(0, 8, 42, 38, red, 2);
      for (let i = 0; i < 4; i++) { const y = 11 + i * 8, h = i === 3 ? 9 : 7; a.r(3, y, 36, h, INK); a.panel(4, y, 34, h - 1, red, 2); a.r(14, y + 2, 14, 1, metal[4]); a.r(14, y + 3, 14, 1, metal[1]); }
      a.r(2, 6, 38, 3, INK); a.r(3, 6, 36, 2, red[3]);
      a.part(5, 0, 13, 7, b => { b.r(0, 3, 13, 4, metal[3]); b.r(0, 3, 13, 1, metal[4]); b.r(4, 0, 5, 1, metal[2]); b.r(4, 0, 1, 3, metal[2]); b.r(8, 0, 1, 3, metal[2]); });
      a.r(23, 4, 14, 3, INK); a.r(24, 4, 12, 1, gold[3]); a.r(24, 5, 12, 1, gold[1]);
    } },
  'lab-bench': { w: 72, h: 56, depth: 20,
    base(a) {
      a.shade(3, 49, 70, 9);
      a.box(2, 32, 68, 22, metal, 3); a.r(3, 54, 66, 2, INK);
      for (const x of [5, 27, 49]) { a.r(x, 35, 18, 16, metal[1]); a.panel(x + 1, 36, 16, 14, teal, 2); a.r(x + 6, 41, 6, 1, metal[4]); a.r(x + 6, 42, 6, 1, teal[0]); }
      a.box(0, 22, 72, 11, metal, 4); a.r(1, 30, 70, 2, metal[2]);
      flask(a, 9, 26, teal, true); flask(a, 20, 27, violet, false);
      a.part(27, 3, 18, 24, b => {
        b.r(1, 21, 15, 3, metal[2]); b.r(3, 1, 2, 21, metal[3]); b.r(5, 6, 6, 1, metal[3]); b.r(7, 3, 9, 9, teal[4]); b.r(10, 0, 3, 4, teal[4]); b.r(7, 7, 9, 5, blue[2]); b.r(7, 7, 9, 1, blue[3]);
        b.r(9, 16, 5, 6, metal[1]); b.r(10, 13, 3, 3, gold[3]); b.r(11, 14, 1, 2, clay[2]);
      });
      a.part(50, 13, 19, 13, b => { b.r(0, 3, 19, 2, wood[3]); b.r(0, 10, 19, 3, wood[2]); b.r(0, 3, 1, 10, wood[1]); b.r(18, 3, 1, 10, wood[1]); [red, gold, green, violet].forEach((c, i) => { b.r(2 + i * 4, 0, 3, 11, teal[4]); b.r(2 + i * 4, 5, 3, 6, c[2]); }); });
    } },
  'specimen-cabinet': { w: 40, h: 62, depth: 14,
    base(a) {
      a.shade(3, 55, 39, 8);
      a.box(0, 0, 40, 60, metal, 3); a.r(2, 60, 6, 2, INK); a.r(32, 60, 6, 2, INK); a.r(3, 3, 34, 38, INK); a.r(4, 4, 32, 36, teal[0]);
      for (const y of [16, 28, 39]) { a.r(4, y, 32, 2, metal[4]); a.r(4, y + 1, 32, 1, metal[2]); }
      [teal, violet, clay, blue].forEach((c, i) => bottle(a, 6 + i * 8, 15, c));
      for (const [x, c] of [[8, blue], [18, gold], [27, teal]]) flask(a, x, 27, c, x !== 18);
      [clay, teal, red, green].forEach((c, i) => bottle(a, 6 + i * 8, 38, c));
      for (let i = 0; i < 12; i++) a.p(32 - i, 6 + i, teal[2]);
      a.r(19, 3, 2, 38, metal[2]); a.panel(3, 44, 16, 13, metal, 3); a.panel(21, 44, 16, 13, metal, 3); a.r(15, 49, 2, 3, metal[1]); a.r(23, 49, 2, 3, metal[1]);
    } },
  'front-desk': { w: 84, h: 52, depth: 26,
    base(a, o) {
      a.shade(3, 44, 82, 10);
      a.box(0, 22, 84, 28, darkwood, 2); a.r(3, 26, 78, 21, darkwood[1]);
      for (let x = 5; x < 78; x += 13) { a.panel(x, 28, 11, 17, darkwood, 2); }
      a.box(27, 30, 30, 13, o.accent, 1); a.r(31, 34, 22, 1, o.accent[4]); a.r(35, 37, 14, 1, o.accent[3]);
      a.box(0, 13, 84, 11, plastic, 4); a.r(1, 21, 82, 2, plastic[2]);
      a.part(6, 5, 16, 14, b => { b.r(0, 12, 16, 2, wood[2]); for (let i = 0; i < 3; i++) { b.r(1 + i * 5, 1 + i, 4, 11 - i, [red, blue, gold][i][2]); b.r(1 + i * 5, 3 + i, 4, 1, paper[4]); } });
      a.part(38, 11, 9, 7, b => { b.r(0, 5, 9, 2, darkwood[2]); b.r(1, 2, 7, 3, gold[2]); b.r(2, 1, 5, 1, gold[3]); b.r(4, 0, 1, 1, gold[4]); });
      a.part(62, 0, 15, 19, b => { b.r(4, 11, 7, 8, violet[3]); b.r(4, 11, 1, 8, violet[4]); for (const [x, y] of [[0, 4], [5, 0], [10, 3], [3, 7], [8, 7]]) { b.r(x, y, 5, 5, green[2]); b.r(x + 1, y + 1, 2, 2, green[3]); } });
      a.r(0, 49, 84, 2, INK);
    } },
  'leaflet-rack': { w: 32, h: 54, depth: 12,
    base(a, o) {
      a.shade(3, 47, 31, 8);
      a.box(0, 0, 32, 52, metal, 2); a.r(2, 52, 5, 2, INK); a.r(25, 52, 5, 2, INK); a.r(2, 2, 28, 5, o.accent[1]); a.r(6, 4, 20, 1, o.accent[4]);
      for (let j = 0; j < 3; j++) for (let i = 0; i < 3; i++) {
        const c = [clay, blue, teal, gold, violet, red][(i * 2 + j + o.v) % 6], x = 3 + i * 9, y = 9 + j * 14;
        a.r(x, y, 8, 12, INK); a.r(x + 1, y + 1, 6, 9, c[2]); a.r(x + 1, y + 1, 6, 1, c[3]); a.r(x + 2, y + 4, 4, 1, paper[4]); a.r(x - 1, y + 9, 10, 3, metal[3]); a.r(x - 1, y + 9, 10, 1, metal[4]);
      }
    } },
  'gpu-screen': { w: 74, h: 38, depth: 0,
    base(a) { a.box(0, 0, 74, 38, metal, 1); a.r(3, 3, 68, 32, INK); a.r(4, 4, 66, 30, '#101a2e'); a.r(30, 0, 14, 1, metal[4]); },
    // Load above, memory below, each the figure that nvidia-smi gave. Dark when there is none.
    live(l, { gpu }) {
      if (!gpu) return;
      [[gpu.util / 100, teal], [gpu.used / gpu.total, blue]].forEach(([part, ramp], j) => {
        const y = 14 + j * 14, on = Math.round(part * 11);
        for (let i = 0; i < 11; i++) { l.r(6 + i * 6 - (i > 5 ? 1 : 0), y, 4, 5, i < on ? ramp[2] : blue[0]); if (i < on) l.r(6 + i * 6 - (i > 5 ? 1 : 0), y, 4, 1, ramp[3]); }
      });
    } },
};
