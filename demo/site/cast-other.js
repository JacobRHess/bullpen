// Everyone except the Claude Code crew. Each drawer follows the signature described in cast-kit.js.
import { INK, RAMP } from './palette.js';
import { arms, armsBehind, block, eyes, headBehind, legs, shift, standardSpot } from './cast-kit.js';

const { wood, darkwood, metal, plastic, paper, red, blue, gold, clay, teal, violet } = RAMP;

const SHELL = [metal[1], metal[3], '#e6ebf0', '#ffffff', '#ffffff'];
const HOODIE = ['#17141c', plastic[0], plastic[1], plastic[2], plastic[3]];
const JACKET = [darkwood[0], wood[0], wood[1], wood[2], wood[3]];
const TIN = [metal[0], metal[1], metal[2], metal[3], metal[4]];
const BLACK = ['#121018', '#1f1c28', '#34303f', '#4a4655', '#6a6578'];
const SKIN = [wood[0], wood[2], wood[3], wood[4], '#f3d3a6'];
const PALE = [wood[1], wood[3], '#efc39a', '#f9dcb8', '#fff0d8'];
const FUR = [metal[1], metal[2], '#a3a7b5', '#c3c7d1', '#e2e5ea'];
const SCREEN = '#0c211d';
// Nothing sits on the crown of the head, so what sticks out of it can show.
const BAREHEADED = new Set(['none', 'sweatband']);
const BRASS = [gold[0], gold[0], gold[1], gold[2], gold[4]];

// Rounded mass lit from the top left. top and bottom list the inset of each row from that edge inwards.
function round(r, x, y, w, h, ramp, top, bottom = top) {
  for (let i = 0; i < h; i++) {
    const inset = Math.max(top[i] ?? 0, bottom[h - 1 - i] ?? 0);
    const x0 = x + inset, n = w - inset * 2, low = h - 1 - i;
    r(x0, y + i, n, 1, low < 2 ? ramp[1] : ramp[2]);
    if (low >= 2) { r(x0, y + i, i < h / 2 ? 2 : 1, 1, ramp[3]); r(x0 + n - 2, y + i, 2, 1, ramp[1]); }
    if (i === 0) r(x0, y, n, 1, ramp[3]);
  }
}

// An open mouth, for whoever calls out or yawns.
const shout = (h, x, y) => { h(x, y, 4, 3, red[0]); h(x + 1, y + 2, 2, 1, red[3]); };

// Paints rows of characters; each character is a key into colours, anything else is left alone.
function art(r, x, y, rows, colours) {
  rows.forEach((row, j) => [...row].forEach((key, i) => { if (key in colours) r(x + i, y + j, 1, 1, colours[key]); }));
}

function figure(r, ctx, { limbs, leg, torso, head, behind, over }) {
  const b = shift(r, 0, ctx.m.body), h = shift(r, 0, ctx.m.head);
  const early = armsBehind(ctx);
  if (ctx.dir === 'e' && ctx.pose === 'raise') limbs = { ...limbs, headRight: 33, top: 25 };
  behind?.(b, h);
  legs(r, ctx, leg);
  if (early) arms(b, ctx, limbs);
  if (headBehind(ctx)) { head(h); torso(b); } else { torso(b); head(h); }
  if (!early) arms(b, ctx, limbs);
  over?.(b, h);
}

function codex(r, ctx) {
  const { dir, shut, frame, pose } = ctx;
  const glow = teal[3], bright = teal[4];
  const face = (h, x) => {
    const lean = pose === 'lean';
    if (shut) { h(x, 19, 4, 1, teal[2]); h(x + 6, 19, 4, 1, teal[2]); return; }
    art(h, x, 15, lean ? ['', '', 'aaaa', '...a'] : ['aa...', '.aa..', '..aa.', '.aa..', 'aa...'], { a: glow });
    h(x, lean ? 17 : 15, 1, 1, bright);
    if (pose !== 'type' || frame === 0) { h(x + 6, 19, 4, 1, glow); h(x + 6, 19, 1, 1, bright); }
  };
  figure(r, ctx, {
    leg: { ramp: TIN, shoe: teal },
    limbs: { ramp: SHELL, hand: teal },
    torso: (b) => {
      block(b, 12, 26, 16, 11, SHELL);
      if (dir === 'n') {
        block(b, 14, 27, 12, 9, teal, { lip: 1 });
        b(16, 29, 8, 5, teal[0]);
        [16, 19, 22].forEach((x) => b(x, 30, 2, 3, glow));
        b(18, 26, 4, 1, metal[2]);
      } else {
        const x = dir === 'e' ? 19 : 14, w = dir === 'e' ? 8 : 12;
        block(b, x, 28, w, 6, teal, { lip: 1 });
        b(x + 2, 30, 4, 1, bright); b(x + 2, 32, w - 6, 1, bright);
        b(12, 35, 16, 1, metal[3]);
        if (dir === 'e') { b(10, 28, 3, 7, teal[1]); b(10, 28, 3, 1, teal[2]); }
      }
    },
    head: (h) => {
      h(17, 25, 6, 2, metal[1]);
      if (BAREHEADED.has(ctx.look.hat)) { const x = dir === 'e' ? 13 : 19; h(x, 6, 2, 5, metal[3]); h(x + 1, 6, 1, 5, metal[1]); h(x - 1, 3, 4, 4, teal[2]); h(x - 1, 3, 4, 1, teal[3]); h(x - 1, 4, 1, 1, bright); }
      round(h, 10, 10, 20, 16, SHELL, [2, 1]);
      if (dir === 'n') {
        h(13, 13, 14, 1, metal[4]);
        block(h, 14, 14, 12, 8, metal, { at: 1, lip: 1 });
        [16, 18, 20].forEach((y) => h(16, y, 8, 1, metal[0]));
        h(23, 12, 3, 1, teal[2]); h(13, 23, 14, 1, metal[3]);
        [[12, 12], [27, 12], [12, 22], [27, 22]].forEach(([x, y]) => h(x, y, 1, 1, metal[3]));
      } else {
        const x = dir === 'e' ? 17 : 12, w = dir === 'e' ? 13 : 16;
        h(x, 13, w, 10, metal[0]); h(x, 13, w, 1, metal[1]);
        h(x + 1, 14, w - (dir === 'e' ? 1 : 2), 8, SCREEN);
        for (let y = 14; y < 22; y += 2) h(x + 1, y, w - 2, 1, '#113029');
        face(h, dir === 'e' ? 19 : 15);
        h(x + 2, 24, 3, 1, metal[3]);
      }
      if (dir === 'e') { block(h, 11, 15, 5, 6, teal, { lip: 1 }); h(13, 17, 1, 2, teal[0]); }
      else { block(h, 8, 15, 3, 6, teal, { lip: 1 }); block(h, 29, 15, 3, 6, teal, { lip: 1 }); }
    },
  });
  return standardSpot(ctx, {
    eyes: dir === 'n' ? [] : dir === 'e' ? [[19, 4], [25, 4]] : [[15, 4], [21, 4]],
  });
}

function opencode(r, ctx) {
  const { dir, shut, pose, look } = ctx, trim = look.accent;
  const eye = (h, x) => {
    if (shut) h(x, 19, 4, 1, plastic[4]);
    else if (pose === 'lean') { h(x, 18, 4, 1, plastic[2]); h(x, 19, 4, 1, plastic[4]); }
    else { h(x, 16, 4, 4, plastic[4]); h(x + 1 + ctx.glance, 17, 2, 2, HOODIE[0]); }
  };
  figure(r, ctx, {
    leg: { ramp: blue, shoe: plastic },
    limbs: { ramp: HOODIE, hand: SKIN },
    torso: (b) => {
      block(b, 12, 26, 16, 11, HOODIE);
      b(12, 35, 16, 1, HOODIE[0]);
      for (let x = 13; x < 27; x += 2) b(x, 36, 1, 1, HOODIE[3]);
      if (dir === 'n') {
        art(b, 14, 28, ['aaa......aaa', 'a..........a', 'a..........a', 'a..........a', 'aaa......aaa'], { a: plastic[4] });
        b(18, 29, 4, 3, trim[2]); b(18, 29, 4, 1, trim[3]);
      } else if (dir === 's') {
        b(15, 26, 1, 5, plastic[4]); b(24, 26, 1, 4, plastic[4]); b(15, 31, 1, 1, trim[2]); b(24, 30, 1, 1, trim[2]);
        b(15, 32, 10, 1, HOODIE[1]); b(14, 33, 1, 2, HOODIE[1]); b(25, 33, 1, 2, HOODIE[1]);
      } else { b(25, 26, 1, 5, plastic[4]); b(25, 31, 1, 1, trim[2]); b(22, 32, 5, 1, HOODIE[1]); }
    },
    head: (h) => {
      // The hood runs to a point.
      if (BAREHEADED.has(look.hat)) { const x = dir === 'e' ? 11 : 17; h(x + 1, 7, 6, 2, HOODIE[2]); h(x, 9, 9, 1, HOODIE[2]); h(x + 2, 5, 3, 2, HOODIE[2]); h(x + 1, 4, 2, 2, HOODIE[2]); h(x + 1, 4, 1, 4, HOODIE[3]); h(x + 6, 7, 1, 2, HOODIE[1]); }
      if (dir === 'e') {
        h(7, 18, 4, 6, HOODIE[1]); h(6, 21, 3, 4, HOODIE[1]); h(7, 18, 2, 1, HOODIE[3]);
        round(h, 9, 9, 21, 17, HOODIE, [6, 3, 2, 1], [2, 1]);
        h(13, 12, 1, 10, HOODIE[1]); h(14, 22, 2, 2, HOODIE[1]);
        h(18, 12, 13, 12, plastic[4]); h(18, 23, 13, 1, plastic[3]); h(18, 12, 1, 12, plastic[3]);
        h(20, 14, 11, 8, HOODIE[0]);
        eye(h, 21); eye(h, 27);
        return;
      }
      round(h, 9, 9, 22, 17, HOODIE, [7, 4, 2, 1], [2, 1]);
      if (dir === 'n') {
        h(19, 9, 1, 13, HOODIE[1]); h(20, 9, 1, 13, HOODIE[3]);
        h(12, 14, 1, 7, HOODIE[3]); h(27, 14, 1, 7, HOODIE[0]);
        h(12, 21, 3, 1, HOODIE[1]); h(25, 21, 3, 1, HOODIE[1]);
        round(h, 13, 21, 14, 7, HOODIE, [0, 0], [5, 3, 2, 1]);
        h(13, 21, 14, 1, HOODIE[0]); h(14, 22, 12, 1, HOODIE[3]);
      } else {
        h(12, 12, 16, 12, plastic[4]); h(12, 23, 16, 1, plastic[3]); h(27, 13, 1, 11, plastic[3]);
        h(14, 14, 12, 8, HOODIE[0]);
        eye(h, 15); eye(h, 21);
      }
    },
  });
  return standardSpot(ctx, {
    top: 9 + ctx.m.head, left: 9, right: 31,
    eyes: dir === 'n' ? [] : dir === 'e' ? [[21, 4], [27, 4]] : [[15, 4], [21, 4]],
  });
}

function ollama(r, ctx) {
  const { dir } = ctx;
  const wool = [paper[0], paper[1], '#f0e8d8', '#fffaf0', '#ffffff'];
  const ear = (h, x, lean) => {
    h(x, 5, 3, 6, wool[2]); h(x + lean, 2, 2, 4, wool[2]); h(x + lean, 2, 1, 4, wool[3]);
    if (dir !== 'n') { h(x + 1, 6, 1, 4, clay[4]); h(x + lean, 4, 1, 2, clay[4]); }
    else h(x + 2, 5, 1, 6, wool[1]);
  };
  const curls = (g, x, y, w, rows) => {
    for (let j = 0; j < rows; j++) for (let i = (j % 2) * 2; i < w - 2; i += 5) { g(x + i, y + j * 3, 2, 1, wool[1]); g(x + i + 1, y + j * 3 - 1, 2, 1, wool[3]); }
  };
  figure(r, ctx, {
    leg: { ramp: wool, shoe: darkwood },
    limbs: { ramp: wool, hand: darkwood, headRight: 28 },
    behind: (b) => { if (dir === 'e') { round(b, 7, 28, 8, 6, wool, [2, 1]); } },
    torso: (b) => {
      round(b, 10, 25, 20, 13, wool, [2, 1]);
      curls(b, 12, 35, 18, 1);
      round(b, 11, 25, 18, 9, red, [2, 1], [0, 0]);
      b(11, 28, 18, 1, gold[4]);
      b(11, 29, 18, 3, blue[2]);
      for (let x = 12; x < 28; x += 4) { b(x, 30, 3, 1, paper[4]); b(x + 1, 29, 1, 3, paper[4]); }
      b(11, 32, 18, 1, gold[4]);
      for (let x = 11; x < 29; x += 2) b(x, 34, 1, 1, red[2]);
      if (dir === 'n') { round(b, 17, 34, 6, 5, wool, [1], [1]); }
    },
    head: (h) => {
      const nx = dir === 'e' ? 15 : 15;
      round(h, nx, 17, 10, 11, wool, [0, 0], [0, 0]);
      curls(h, nx, 21, 10, 2);
      if (dir === 'e') {
        ear(h, 13, -1); ear(h, 19, 0);
        round(h, 12, 8, 15, 12, wool, [2, 1], [2, 1]);
        round(h, 22, 12, 11, 7, [paper[0], paper[1], paper[2], paper[3], paper[4]], [1], [2, 1]);
        h(31, 13, 1, 2, darkwood[1]); h(27, 17, 5, 1, darkwood[2]);
        round(h, 12, 6, 12, 5, wool, [2, 1], [1]); h(14, 9, 3, 1, wool[1]); h(19, 8, 3, 1, wool[1]);
        curls(h, 13, 14, 7, 2);
        if (ctx.shut) h(21, 13, 3, 1, INK);
        else { h(21, 11, 2, 3, INK); h(21, 11, 1, 1, '#ffffff'); }
      } else {
        ear(h, 11, -1); ear(h, 26, 1);
        round(h, 11, 8, 18, 13, wool, [2, 1], [4, 2, 1]);
        if (dir === 's') {
          round(h, 15, 13, 10, 7, [paper[0], paper[1], paper[2], paper[3], paper[4]], [2, 1], [2, 1]);
          h(18, 14, 1, 1, darkwood[1]); h(21, 14, 1, 1, darkwood[1]); h(19, 16, 2, 1, darkwood[1]); h(18, 17, 4, 1, darkwood[2]);
          eyes(h, ctx, { left: 13, right: 25, y: 11, w: 2, h: 3, glint: '#ffffff' });
        } else curls(h, 13, 14, 15, 3);
        round(h, 13, 5, 14, 6, wool, [3, 1], [1]);
        h(15, 9, 3, 1, wool[1]); h(20, 8, 3, 1, wool[1]); h(24, 9, 2, 1, wool[1]);
      }
      const cx = 14, cw = 12;
      h(cx, 23, cw, 2, red[2]); h(cx, 23, cw, 1, red[3]); h(cx + 1, 25, 2, 2, teal[2]); h(cx + 9, 25, 2, 2, teal[2]);
      if (dir !== 'n') { const x = dir === 'e' ? 21 : 19; h(x, 25, 2, 2, gold[2]); h(x, 25, 1, 1, gold[4]); }
    },
  });
  return null;
}

function lmstudio(r, ctx) {
  const { dir } = ctx;
  const hair = violet, coat = [paper[0], paper[1], '#f1eadb', '#fffaf0', '#ffffff'];
  const bun = (h, x) => { round(h, x, 5, 8, 7, hair, [2, 1]); h(x + 2, 7, 3, 1, hair[3]); h(x + 3, 9, 3, 1, hair[1]); };
  const cup = (h, x, w) => { block(h, x, 14, w, 8, blue, { lip: 1 }); h(x + 1, 16, Math.max(1, w - 2), 3, blue[0]); };
  const bars = (b, x, y, hs) => hs.forEach((n, i) => { b(x + i * 2, y + 5 - n, 1, n, [teal[3], teal[3], blue[3], blue[3], red[3]][i % 5]); });
  figure(r, ctx, {
    leg: { ramp: blue, shoe: BLACK },
    limbs: { ramp: coat, hand: PALE, headLeft: 9, headRight: 31 },
    torso: (b) => {
      block(b, 12, 26, 16, 12, coat);
      if (dir === 'n') {
        b(19, 34, 1, 4, coat[1]);
        block(b, 13, 27, 14, 7, BLACK, { at: 1, lip: 1, cut: 0 });
        bars(b, 15, 28, [2, 4, 5, 3, 4, 2]);
      } else if (dir === 's') {
        b(16, 26, 8, 12, blue[1]); b(17, 26, 6, 1, PALE[1]); b(15, 26, 1, 6, coat[1]); b(24, 26, 1, 6, coat[1]);
        b(16, 28, 8, 7, blue[0]); [[17, 29], [20, 32]].forEach(([x, y], i) => { b(x + 1, 29, 1, 5, blue[3]); b(x, y, 3, 2, i ? red[3] : teal[3]); });
        b(25, 31, 2, 1, coat[1]); b(25, 30, 1, 1, red[2]);
      } else { b(25, 26, 3, 12, blue[1]); b(24, 27, 1, 11, coat[1]); }
    },
    head: (h) => {
      if (dir === 'e') {
        bun(h, 10);
        round(h, 10, 14, 19, 12, PALE, [0], [2, 1]);
        round(h, 9, 9, 20, 7, hair, [4, 2, 1], [0]);
        h(9, 15, 8, 11, hair[2]); h(9, 15, 1, 11, hair[3]); h(10, 24, 7, 2, hair[1]); h(12, 19, 1, 5, hair[1]);
        h(24, 16, 5, 1, hair[1]); h(12, 11, 7, 1, hair[3]);
        eyes(h, ctx, { left: 18, right: 22, y: 17, h: 4, w: 2, glint: '#ffffff', east: 3 });
        h(24, 23, 3, 1, clay[1]);
        h(17, 8, 3, 7, BLACK[2]); h(17, 8, 1, 7, BLACK[4]);
        block(h, 14, 14, 8, 8, blue, { cut: 2, lip: 1 }); h(16, 16, 4, 4, blue[0]); h(17, 17, 2, 2, blue[3]);
        h(20, 22, 1, 2, BLACK[2]); h(21, 24, 6, 1, BLACK[2]); h(27, 23, 2, 2, BLACK[4]);
        return;
      }
      bun(h, 8); bun(h, 24);
      round(h, 10, 9, 20, 17, dir === 'n' ? hair : PALE, [4, 2, 1], [3, 1]);
      if (dir === 'n') {
        h(19, 10, 1, 14, hair[1]); h(20, 11, 1, 12, hair[3]);
        [[13, 13, 8], [16, 14, 9], [23, 14, 9], [26, 13, 8]].forEach(([x, y, n]) => h(x, y, 1, n, hair[1]));
        h(14, 12, 1, 7, hair[3]); h(24, 13, 1, 6, hair[3]);
      } else {
        round(h, 10, 9, 20, 7, hair, [4, 2, 1], [0]);
        h(13, 15, 5, 2, hair[2]); h(22, 15, 6, 2, hair[2]); h(18, 14, 4, 1, hair[1]); h(14, 11, 7, 1, hair[3]);
        h(10, 15, 2, 9, hair[1]); h(28, 15, 2, 9, hair[1]);
        eyes(h, ctx, { left: 14, right: 24, y: 17, glint: '#ffffff' });
        h(13, 22, 2, 1, clay[3]); h(25, 22, 2, 1, clay[3]); if (ctx.pose === 'raise') shout(h, 18, 22); else h(19, 23, 3, 1, clay[1]);
      }
      h(12, 8, 16, 2, BLACK[2]); h(13, 8, 14, 1, BLACK[4]); h(9, 10, 3, 5, BLACK[2]); h(28, 10, 3, 5, BLACK[2]); h(9, 10, 1, 5, BLACK[4]);
      cup(h, 7, 4); cup(h, 29, 4);
      if (dir === 's') { h(9, 22, 1, 2, BLACK[2]); h(10, 24, 6, 1, BLACK[2]); h(16, 23, 2, 2, BLACK[4]); }
    },
  });
  return null;
}

function comfyui(r, ctx) {
  const { dir, pose, m } = ctx;
  const hair = [darkwood[0], darkwood[0], '#3f2a31', darkwood[1], darkwood[2]];
  const splat = (b, spots) => spots.forEach(([x, y, w, h, c]) => { b(x, y, w, h, c); b(x + w, y + 1, 1, 1, c); });
  const brushTool = (g, x, y) => {
    g(x, y + 4, 1, 9, wood[3]); g(x, y + 4, 2, 2, metal[4]); g(x, y + 1, 2, 3, red[3]); g(x, y, 1, 1, red[4]);
  };
  const beret = (h) => {
    const side = dir === 'n' ? -1 : 1;
    const x = dir === 'e' ? 7 : side > 0 ? 8 : 6;
    round(h, x, 6, 26, 8, red, [6, 3, 1], [2, 1]);
    h(x + 6, 7, 8, 1, red[3]); h(x + 4, 8, 5, 1, red[4]); h(x + 15, 10, 7, 1, red[1]);
    h(19, 4, 2, 3, red[2]); h(19, 4, 1, 2, red[3]);
    h(11, 13, 18, 1, red[0]);
  };
  figure(r, ctx, {
    leg: { ramp: plastic, shoe: darkwood },
    limbs: { ramp: blue, hand: SKIN, headLeft: 10, headRight: 31 },
    torso: (b) => {
      block(b, 11, 26, 18, 13, blue);
      if (dir === 'n') {
        b(13, 26, 2, 5, paper[3]); b(25, 26, 2, 5, paper[3]);
        b(11, 31, 18, 2, paper[3]); b(11, 32, 18, 1, paper[1]);
        art(b, 14, 29, ['.aa......aa.', 'aaaa.bb.aaaa', 'aa.aabbaa.aa', '.aaaabbaaaa.', '...aa..aa...', '..aa....aa..', '..a......a..'], { a: paper[4], b: paper[1] });
      } else {
        const x = dir === 'e' ? 19 : 14, w = dir === 'e' ? 9 : 12;
        b(x, 28, w, 11, paper[3]); b(x, 28, w, 1, paper[4]); b(x + w - 1, 29, 1, 10, paper[1]); b(x, 38, w, 1, paper[1]);
        splat(b, dir === 'e' ? [[21, 31, 2, 2, red[2]], [24, 34, 2, 2, teal[2]]] : [[15, 31, 2, 2, red[2]], [21, 30, 2, 2, gold[2]], [19, 34, 2, 2, teal[2]], [23, 34, 1, 2, violet[2]]]);
      }
    },
    head: (h) => {
      round(h, 10, 9, 20, 17, SKIN, [2, 1], [3, 1]);
      if (dir === 'n') {
        round(h, 9, 11, 22, 14, hair, [1], [3, 1]);
        [[11, 16], [15, 18], [20, 16], [24, 19], [27, 16], [17, 21], [22, 22], [13, 21]].forEach(([x, y]) => { h(x, y, 2, 1, hair[4]); h(x + 2, y + 1, 1, 1, hair[4]); });
        for (let x = 12; x < 28; x += 4) h(x, 25, 2, 1, hair[2]);
      } else if (dir === 'e') {
        round(h, 9, 12, 9, 13, hair, [0], [2, 1]);
        [[11, 16], [13, 19], [11, 21]].forEach(([x, y]) => h(x, y, 2, 1, hair[4]));
        h(16, 17, 3, 4, SKIN[2]); h(17, 18, 1, 2, SKIN[0]);
        h(30, 19, 2, 3, SKIN[2]); h(30, 21, 2, 1, SKIN[1]);
        eyes(h, ctx, { left: 18, right: 23, y: 16, glint: '#ffffff' });
        h(24, 22, 6, 1, hair[2]); h(23, 21, 2, 1, hair[2]); h(26, 24, 3, 2, hair[2]);
      } else {
        h(9, 13, 3, 8, hair[2]); h(28, 13, 3, 8, hair[2]); h(9, 15, 1, 2, hair[4]); h(29, 17, 1, 2, hair[4]);
        h(14, 15, 3, 1, hair[2]); h(23, 15, 3, 1, hair[2]);
        eyes(h, ctx, { left: 14, right: 24, y: 16, glint: '#ffffff' });
        h(19, 19, 2, 2, SKIN[1]);
        if (pose === 'raise' || ctx.act === 'stretch') shout(h, 18, 22);
        else h(15, 22, 10, 1, hair[2]); h(14, 21, 2, 1, hair[2]); h(24, 21, 2, 1, hair[2]); h(18, 25, 4, 1, hair[2]); h(19, 24, 2, 1, hair[2]);
        h(12, 21, 2, 1, clay[3]); h(26, 21, 2, 1, clay[3]);
      }
      beret(h);
    },
    over: (b) => {
      if (dir === 's' && pose !== 'asleep' && ctx.act !== 'sip') art(b, 15, 25, ['aa......aa', 'aaaa..aaaa', 'abaabbaaba', 'aaaa..aaaa', 'aa......aa'], { a: gold[2], b: gold[1] });
      if (pose === 'stand' || pose === 'walk') {
        if (dir === 's') {
          const d = m.arm[0];
          round(b, 3, 33 + d, 10, 8, wood, [2, 1]); b(5, 35 + d, 2, 2, red[2]); b(8, 34 + d, 2, 2, teal[2]); b(9, 37 + d, 2, 2, blue[2]); b(5, 38 + d, 2, 1, paper[4]);
        } else if (dir === 'n') { const y = 38 + m.arm[1]; b(29, y, 2, 2, metal[4]); b(29, y + 2, 2, 2, red[3]); b(30, y + 2, 1, 3, red[2]); }
        else if (ctx.act?.startsWith('paint')) { const y = ctx.act === 'paint1' ? 28 : 31; b(20, y - 1, 9, 1, blue[1]); b(20, y, 9, 3, blue[2]); b(20, y, 9, 1, blue[3]); b(28, y - 1, 3, 4, SKIN[3]); b(31, y, 3, 1, wood[3]); b(34, y - 1, 1, 3, metal[4]); b(35, y - 1, 2, 3, red[2]); b(35, y - 1, 1, 1, red[4]); b(37, y, 1, 1, red[2]); }
      } else if (pose === 'type' && dir === 'n') brushTool(b, 33, 11 + m.arm[1]);
    },
  });
  return null;
}

function copilot(r, ctx) {
  const { dir, shut, pose } = ctx;
  const glass = (h, x, tint) => {
    h(x, 15, 8, 8, BRASS[3]); h(x, 15, 8, 1, BRASS[4]); h(x, 22, 8, 1, BRASS[2]); h(x, 15, 1, 1, JACKET[2]); h(x + 7, 15, 1, 1, JACKET[2]);
    h(x + 1, 16, 6, 6, tint[1]);
    if (shut) { h(x + 1, 19, 6, 1, tint[4]); return; }
    h(x + 1, 16, 6, pose === 'lean' ? 1 : 0, tint[0]);
    h(x + 1, 18, 6, 4, tint[2]); h(x + 3, 18, 2, 3, INK);
    h(x + 5, 16, 1, 1, tint[4]); h(x + 4, 17, 1, 1, tint[4]); h(x + 5, 17, 1, 1, tint[3]);
  };
  const sky = [blue[0], blue[2], blue[3], '#cfe9f3', '#ffffff'], rose = [red[0], violet[2], violet[3], violet[4], '#ffffff'];
  const fleece = (b, x, w) => { b(x, 25, w, 4, paper[3]); b(x, 28, w, 1, paper[1]); for (let i = 0; i < w - 1; i += 3) { b(x + i, 25, 2, 1, paper[4]); b(x + i + 1, 27, 1, 1, paper[1]); } };
  figure(r, ctx, {
    leg: { ramp: violet, shoe: BLACK },
    limbs: { ramp: JACKET, hand: paper, headLeft: 9, headRight: 31 },
    behind: (b) => { if (dir === 'e') { b(6, 27, 7, 3, violet[2]); b(6, 27, 7, 1, violet[3]); b(4, 29, 4, 3, violet[1]); } },
    torso: (b) => {
      block(b, 12, 26, 16, 10, JACKET);
      b(12, 36, 16, 1, JACKET[0]);
      if (dir === 'n') {
        art(b, 12, 30, ['aaaaa......aaaaa', '.aaaaaabbaaaaaa.', '..aaaaabbaaaaa..', '.....aabbaa.....'], { a: BRASS[4], b: violet[3] });
        fleece(b, 11, 18);
      } else {
        const x = dir === 'e' ? 24 : 19;
        b(x, 28, 1, 8, metal[4]); b(x + 1, 28, 1, 8, JACKET[0]);
        if (dir === 's') { b(14, 31, 4, 1, BRASS[4]); b(15, 32, 2, 1, BRASS[3]); b(23, 32, 4, 3, JACKET[1]); }
        fleece(b, 12, 16);
        if (dir === 's') { b(16, 25, 8, 3, violet[2]); b(16, 25, 8, 1, violet[3]); b(21, 28, 3, 5, violet[2]); b(23, 28, 1, 5, violet[1]); }
      }
    },
    head: (h) => {
      if (dir === 'n') {
        round(h, 10, 9, 20, 17, JACKET, [5, 3, 2, 1], [2, 1]);
        h(17, 9, 1, 16, JACKET[1]); h(22, 9, 1, 16, JACKET[1]);
        for (let y = 11; y < 25; y += 3) { h(16, y, 1, 1, JACKET[4]); h(23, y, 1, 1, JACKET[4]); }
        h(10, 16, 20, 4, BLACK[1]); h(10, 16, 20, 1, BLACK[3]); block(h, 17, 15, 6, 6, BRASS, { cut: 0, lip: 1 }); h(19, 17, 2, 2, BLACK[1]);
      } else if (dir === 'e') {
        round(h, 10, 15, 20, 11, PALE, [0], [2, 1]);
        round(h, 9, 9, 21, 9, JACKET, [6, 3, 2, 1], [0]); h(18, 9, 1, 7, JACKET[1]); h(24, 14, 6, 1, JACKET[1]);
        h(9, 17, 9, 9, JACKET[2]); h(9, 17, 1, 9, JACKET[3]); h(12, 25, 6, 2, JACKET[1]); h(16, 20, 2, 6, JACKET[1]);
        h(9, 16, 13, 4, BLACK[1]); h(9, 16, 13, 1, BLACK[3]);
        glass(h, 20, rose); glass(h, 25, sky);
        h(28, 23, 3, 1, clay[4]); h(24, 24, 4, 1, clay[1]);
      } else {
        round(h, 10, 9, 20, 17, PALE, [4, 2, 1], [3, 1]);
        round(h, 9, 9, 22, 8, JACKET, [6, 3, 2, 1], [0]);
        h(19, 9, 1, 6, JACKET[1]); h(20, 9, 1, 6, JACKET[3]);
        h(9, 16, 3, 10, JACKET[2]); h(9, 16, 1, 10, JACKET[3]); h(28, 16, 3, 10, JACKET[1]); h(9, 26, 2, 1, JACKET[1]); h(29, 26, 2, 1, JACKET[1]);
        h(9, 17, 22, 4, BLACK[1]);
        glass(h, 11, sky); glass(h, 21, rose); h(19, 18, 2, 2, BRASS[3]);
        h(17, 24, 6, 1, clay[1]); h(22, 23, 1, 1, clay[1]);
      }
      if (dir !== 'e') { block(h, 7, 16, 3, 6, JACKET, { at: 1, lip: 1 }); block(h, 30, 16, 3, 6, JACKET, { at: 1, lip: 1 }); }
      else { block(h, 11, 16, 5, 6, JACKET, { at: 3, lip: 1 }); }
    },
  });
  return null;
}

function chatgpt(r, ctx) {
  const { dir, shut, pose } = ctx;
  const bubble = [metal[2], metal[4], '#f1f3f6', '#ffffff', '#ffffff'];
  figure(r, ctx, {
    leg: { ramp: TIN, shoe: BLACK },
    limbs: { ramp: BLACK, hand: bubble, headLeft: 9, headRight: 32 },
    torso: (b) => {
      block(b, 12, 26, 16, 11, BLACK);
      for (let x = 13; x < 27; x += 2) b(x, 36, 1, 1, BLACK[3]);
      if (dir === 'n') { b(19, 28, 1, 8, BLACK[1]); b(20, 28, 1, 8, BLACK[3]); }
      else { const x = dir === 'e' ? 22 : 18; b(x, 31, 4, 3, bubble[2]); b(x, 34, 1, 1, bubble[2]); }
      block(b, 15, 25, 10, 3, BLACK, { at: 3, lip: 1 });
    },
    head: (h) => {
      const away = dir === 'n';
      [[7, 11], [6, 11], [5, 10], [4, 9], [3, 7], [3, 4]].forEach(([x, w], i) => {
        const y = 21 + i;
        h(away ? 40 - x - w : x, y, w, 1, bubble[2]); h(away ? 39 - x : x, y, 1, 1, bubble[away ? 1 : 3]);
      });
      h(away ? 33 : 3, 26, 4, 1, bubble[1]);
      round(h, 8, 8, 24, 17, bubble, [3, 1, 1], [3, 1, 1]);
      h(away ? 27 : 8, 21, 5, 2, bubble[2]);
      if (away) {
        [[12, 13, 15], [12, 16, 11], [12, 19, 13]].forEach(([x, y, w]) => { h(x, y, w, 1, metal[3]); });
        h(24, 16, 3, 1, teal[2]);
        return;
      }
      const s = dir === 'e' ? 5 : 0;
      [13 + s, 24 + s - (s ? 1 : 0)].forEach((x) => {
        if (shut) { h(x, 17, 4, 1, BLACK[1]); return; }
        if (pose === 'lean') { h(x, 16, 4, 1, BLACK[1]); h(x, 17, 1, 1, BLACK[1]); h(x + 3, 17, 1, 1, BLACK[1]); return; }
        h(x + ctx.glance, 14, 3, 4, BLACK[1]); h(x + ctx.glance, 14, 1, 1, '#ffffff');
      });
      if (pose === 'raise') shout(h, 18 + s, 19); else h(18 + s, 20, 4, 1, BLACK[2]); h(17 + s, 19, 1, 1, BLACK[2]); h(22 + s, 19, 1, 1, BLACK[2]);
      h(11 + s, 19, 2, 1, clay[4]); h(27 + (s ? 2 : 0), 19, 2, 1, clay[4]);
      if (dir === 'e') { h(11, 13, 4, 1, metal[4]); h(11, 16, 3, 1, metal[4]); }
    },
  });
  return standardSpot(ctx, {
    top: 8 + ctx.m.head, left: 9, right: 31, eyeY: 14 + ctx.m.head,
    eyes: dir === 'n' ? [] : dir === 'e' ? [[18, 3], [28, 3]] : [[13, 3], [24, 3]],
  });
}

function gemini(r, ctx) {
  const { dir, mirror } = ctx;
  const [near, far] = dir === 'n' || mirror ? [violet, blue] : [blue, violet];
  const star = (g, x, y, c = gold[4]) => { g(x, y - 1, 1, 3, c); g(x - 1, y, 3, 1, c); };
  const bell = (h, x, y) => { h(x, y, 3, 3, BRASS[3]); h(x, y, 2, 1, BRASS[4]); h(x + 1, y + 2, 2, 1, BRASS[2]); };
  const horn = (h, ramp, flip) => {
    const at = (x, y, w, n, c) => h(flip ? 39 - x - w + 1 : x, y, w, n, c);
    at(9, 7, 7, 6, ramp[2]); at(6, 5, 7, 5, ramp[2]); at(4, 7, 4, 6, ramp[2]);
    at(7, 5, 5, 1, ramp[3]); at(4, 8, 1, 4, ramp[3]); at(7, 10, 2, 2, ramp[1]); at(6, 12, 2, 1, ramp[1]);
    bell(h, flip ? 33 : 4, 13);
  };
  figure(r, ctx, {
    leg: { ramp: near, shoe: BRASS },
    limbs: { ramp: near, hand: PALE, headLeft: 9, headRight: 31 },
    torso: (b) => {
      block(b, 11, 26, 18, 13, near);
      if (dir !== 'e') {
        b(20, 26, 8, 13, far[2]); b(20, 26, 8, 1, far[3]); b(28, 27, 1, 10, far[1]); b(20, 37, 8, 2, far[1]);
        star(b, 14, 30); star(b, 24, 34); b(17, 34, 1, 1, paper[4]); b(26, 30, 1, 1, paper[4]); b(22, 29, 1, 1, paper[4]);
      } else { star(b, 24, 34); b(14, 32, 1, 1, paper[4]); b(26, 30, 1, 1, paper[4]); }
      b(11, 38, 18, 1, BRASS[3]);
      const pts = dir === 'e' ? [13, 18, 23] : [12, 17, 22];
      b(12, 26, 16, 1, paper[4]); pts.forEach((x) => { b(x, 27, 5, 1, paper[3]); b(x + 1, 28, 3, 1, paper[2]); });
    },
    head: (h) => {
      horn(h, near, false); horn(h, far, true);
      round(h, 10, 9, 20, 17, near, [5, 3, 2, 1], [3, 1]);
      if (dir !== 'e') {
        round(h, 20, 9, 10, 17, far, [0], [0]);
        [5, 3, 2, 1].forEach((n, i) => h(30 - n, 9 + i, n, 1, null)); [3, 1].forEach((n, i) => h(30 - n, 25 - i, n, 1, null));
        h(20, 9, 1, 17, far[3]); h(19, 10, 1, 15, near[1]);
      }
      if (dir === 'n') { star(h, 14, 17); star(h, 25, 21); h(16, 21, 1, 1, paper[4]); h(24, 14, 1, 1, paper[4]); return; }
      const x = dir === 'e' ? 17 : 12, w = dir === 'e' ? 13 : 16;
      round(h, x, 13, w, 12, PALE, [2, 1], [3, 1]);
      h(x + 2, 13, w - 4, 1, BRASS[3]);
      eyes(h, ctx, { left: dir === 'e' ? 15 : 14, right: dir === 'e' ? 22 : 24, y: 16, glint: '#ffffff', east: 4 });
      const c = dir === 'e' ? 23 : 18;
      if (ctx.pose === 'raise') shout(h, c, 21); else h(c, 22, 4, 1, clay[1]); h(c + 4, 21, 1, 1, clay[1]);
      h(dir === 'e' ? 28 : 13, 21, 2, 1, clay[3]); if (dir === 's') h(25, 21, 2, 1, clay[3]);
      if (dir === 'e') { star(h, 13, 18); h(12, 22, 1, 1, paper[4]); }
    },
  });
  return null;
}

function cursor(r, ctx) {
  const { dir, m, seated } = ctx;
  const pointer = ['a.....', 'aa....', 'aaa...', 'aaaa..', 'aaaaa.', 'aaa...', 'a.aa..', '...a..'];
  const ear = (h, x, w = 10) => {
    round(h, x, 4, w, 10, FUR, [3, 1, 1], [3, 1, 1]);
    if (dir === 'n') { h(x + 3, 7, w - 6, 4, FUR[1]); return; }
    h(x + 2, 7, w - 4, 4, clay[4]); h(x + 3, 6, w - 6, 6, clay[4]); h(x + 3, 6, w - 6, 1, red[3]);
  };
  const plug = (g, x, y) => { g(x, y, 5, 4, BLACK[2]); g(x, y, 5, 1, BLACK[4]); g(x + 1, y - 3, 3, 3, metal[4]); g(x + 2, y - 2, 1, 1, metal[1]); };
  const tail = (b) => {
    const sway = ctx.pose === 'walk' ? Math.sign(m.stride) : 0;
    if (dir === 'e') {
      b(6, 35, 8, 2, BLACK[3]); b(5, 27 + sway, 2, 9 - sway, BLACK[3]); plug(b, 3, 24 + sway);
    } else {
      const y = seated ? 34 : 36;
      b(27, y, 9, 2, BLACK[3]); b(34, 29 + sway, 2, y - 28 - sway, BLACK[3]); plug(b, 33, 25 + sway);
    }
  };
  figure(r, ctx, {
    leg: { ramp: FUR, shoe: red },
    limbs: { ramp: BLACK, hand: FUR, headLeft: 10, headRight: 31 },
    behind: (b) => { if (dir !== 'n') tail(b); },
    torso: (b) => {
      block(b, 12, 26, 16, 12, BLACK);
      if (dir === 'n') {
        art(b, 17, 28, pointer, { a: '#ffffff' });
        tail(b);
      } else art(b, dir === 'e' ? 21 : 17, 28, pointer, { a: '#ffffff' });
    },
    head: (h) => {
      const wheel = (x, y) => { h(x, y, 2, 4, BLACK[2]); h(x, y + 1, 2, 1, plastic[3]); };
      if (dir === 'e') {
        ear(h, 20, 7);
        round(h, 9, 10, 20, 15, FUR, [5, 3, 2, 1], [3, 2, 1]);
        round(h, 23, 16, 11, 8, [FUR[1], FUR[2], FUR[3], FUR[4], FUR[4]], [3, 1], [3, 1]);
        h(33, 17, 3, 3, red[3]); h(33, 17, 2, 1, red[4]); h(27, 22, 5, 1, FUR[0]); h(29, 23, 2, 2, '#ffffff');
        h(24, 20, 2, 1, FUR[1]); h(24, 22, 2, 1, FUR[1]);
        ear(h, 9, 11);
        if (ctx.shut) h(21, 18, 4, 1, INK); else { h(22, 15, 2, 4, INK); h(22, 15, 1, 1, '#ffffff'); }
        h(20, 10, 1, 4, FUR[1]);
        return;
      }
      ear(h, 4); ear(h, 26);
      round(h, 10, 10, 20, 16, FUR, [5, 3, 2, 1], [4, 2, 1]);
      if (dir === 'n') {
        h(19, 10, 2, 9, FUR[1]); h(13, 19, 14, 1, FUR[1]); wheel(19, 12); h(18, 11, 1, 6, FUR[1]); h(21, 11, 1, 6, FUR[1]);
        return;
      }
      h(19, 10, 2, 2, FUR[1]); wheel(19, 11);
      eyes(h, ctx, { left: 13, right: 25, y: 15, glint: '#ffffff' });
      round(h, 14, 18, 12, 7, [FUR[1], FUR[2], FUR[3], FUR[4], FUR[4]], [3, 1], [2, 1]);
      h(18, 18, 4, 2, red[3]); h(18, 18, 2, 1, red[4]); h(19, 20, 2, 1, red[2]); h(17, 22, 6, 1, FUR[0]); h(18, 23, 4, 2, '#ffffff'); h(20, 23, 1, 2, FUR[2]);
      [[11, 20], [11, 22], [26, 20], [26, 22]].forEach(([x, y]) => h(x, y, 3, 1, FUR[1]));
    },
  });
  return null;
}

function generic(r, ctx) {
  const { dir, shut, pose, look, frame } = ctx, trim = look.accent;
  const key = (b, x) => {
    const wide = pose === 'type' && frame === 1;
    if (dir === 'n') {
      b(19, 31, 2, 3, BRASS[2]);
      if (wide) { b(15, 28, 10, 7, INK); b(16, 29, 8, 5, BRASS[3]); b(16, 29, 8, 1, BRASS[4]); b(18, 31, 1, 1, TIN[0]); b(21, 31, 1, 1, TIN[0]); }
      else { b(13, 27, 14, 9, INK); b(12, 29, 16, 5, INK); round(b, 13, 28, 7, 7, BRASS, [2, 1]); round(b, 20, 28, 7, 7, BRASS, [2, 1]); b(15, 30, 2, 3, TIN[0]); b(23, 30, 2, 3, TIN[0]); b(19, 30, 2, 3, BRASS[1]); }
    } else { b(x + 4, 31, 5, 2, BRASS[2]); round(b, x, 27, 5, 10, BRASS, [1], [1]); b(x + 2, 29, 1, 2, TIN[0]); b(x + 2, 33, 1, 2, TIN[0]); }
  };
  figure(r, ctx, {
    leg: { ramp: [metal[0], metal[0], metal[1], metal[2], metal[3]], shoe: trim },
    limbs: { ramp: TIN, hand: trim },
    behind: (b) => { if (dir === 'e') key(b, 5); },
    torso: (b) => {
      block(b, 12, 26, 16, 11, TIN);
      b(12, 34, 16, 2, trim[2]); b(12, 34, 16, 1, trim[3]);
      if (dir === 'n') key(b);
      else if (dir === 's') {
        round(b, 14, 27, 7, 7, paper, [2, 1]); b(17, 29, 1, 2, INK); b(18, 30, 1, 1, red[2]);
        b(23, 28, 3, 1, metal[0]); b(23, 30, 3, 1, metal[0]); b(23, 32, 3, 1, metal[0]);
      } else { b(23, 28, 3, 1, metal[0]); b(23, 30, 3, 1, metal[0]); b(23, 32, 3, 1, metal[0]); }
    },
    head: (h) => {
      h(17, 25, 6, 2, metal[1]);
      h(19, 7, 2, 4, metal[3]); h(20, 7, 1, 4, metal[2]); round(h, 17, 3, 6, 5, trim, [1], [1]); h(18, 4, 1, 1, trim[4]);
      round(h, 10, 10, 20, 16, TIN, [6, 4, 2, 1, 1], [0, 0]);
      h(10, 22, 20, 2, trim[2]); h(10, 22, 20, 1, trim[3]); h(13, 12, 4, 1, metal[4]); h(12, 13, 2, 2, metal[4]);
      if (dir === 'n') {
        block(h, 15, 13, 10, 7, metal, { at: 1, cut: 0, lip: 1 });
        [[16, 14], [23, 14], [16, 18], [23, 18]].forEach(([x, y]) => h(x, y, 1, 1, metal[4])); h(18, 16, 4, 1, metal[0]);
      } else {
        const x = dir === 'e' ? 21 : 14, w = dir === 'e' ? 11 : 12;
        round(h, x, 12, w, 9, [metal[0], metal[0], metal[0], metal[1], metal[1]], [2, 1]);
        const e = dir === 'e' ? x + 5 : 17;
        if (shut) h(e, 17, dir === 'e' ? 5 : 6, 1, blue[3]);
        else {
          const top = pose === 'lean' ? 16 : 14, n = pose === 'lean' ? 3 : 5;
          h(e, top, dir === 'e' ? 5 : 6, n, blue[3]); h(e + 1, top, 3, n - 1, '#dff1f6'); h(e + 2, 16, 2, 2, INK); h(e + 1, top, 1, 1, '#ffffff');
        }
        if (dir === 'e') { round(h, 13, 15, 6, 6, TIN, [1]); h(15, 17, 2, 2, metal[0]); }
      }
      for (let x = dir === 'e' ? 12 : 11; x < 29; x += 4) h(x, 24, 1, 1, metal[4]);
      if (dir !== 'e') { block(h, 8, 15, 3, 5, TIN, { at: 1, lip: 1 }); block(h, 29, 15, 3, 5, TIN, { at: 1, lip: 1 }); }
    },
  });
  return null;
}

// The parts of each that take on their team's colour, as ramps to swap for it. The rest keeps the tool recognisable.
export const TEAM_WEAR = { codex: [SHELL[0], SHELL[1], SHELL[2], SHELL[3]], opencode: plastic.slice(0, 4) };
export const CAST_OTHER = { codex, opencode, ollama, lmstudio, comfyui, copilot, chatgpt, gemini, cursor, generic };
