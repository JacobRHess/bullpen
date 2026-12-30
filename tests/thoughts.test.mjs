import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { ICON, KINDS, NAMES, drawIcon } from '../src/bullpen/static/thought-icons.js';
import { Thoughts, Turns } from '../src/bullpen/static/thoughts.js';
import { unmarked, wrap } from '../src/bullpen/static/words.js';

const measure = (text) => text.length * 10;
const VIEW = { width: 1600, height: 900 };
const person = (id, x, y, more = {}) => ({ id, x, y, low: y + 60, w: 180, h: 60, letters: 20, full: false, ...more });
const apart = (a, b) => a.x >= b.x + b.w || b.x >= a.x + a.w || a.y >= b.y + b.h || b.y >= a.y + a.h;

function assertClear(placed) {
  placed.forEach((a, i) => placed.slice(i + 1).forEach((b) => assert.ok(apart(a.box, b.box), `${a.id} covers ${b.id}`)));
  for (const { box } of placed) assert.ok(box.x >= 0 && box.y >= 0 && box.x + box.w <= VIEW.width && box.y + box.h <= VIEW.height);
}

test('text is broken into lines that fit, and says when it was cut', () => {
  assert.deepEqual(wrap('one two three', 80, 3, measure), ['one two', 'three']);
  assert.deepEqual(wrap('one two three four', 80, 2, measure), ['one two', 'three…']);
  const long = wrap('x'.repeat(40), 100, 9, measure);
  assert.equal(long.join(''), 'x'.repeat(40));
  assert.ok(long.every((l) => measure(l) <= 100));
  assert.ok(wrap('y'.repeat(4000), 100, 3, measure).every((l) => measure(l) <= 100));
});

test('sixty in a crowd never cover each other, and everybody gets a turn', () => {
  const turns = new Turns(), had = new Set();
  let most = 0;
  for (let now = 0; now < 180e3; now += 100) {
    const crowd = Array.from({ length: 60 }, (_, i) => person(`c${i}`, 150 + (i % 12) * 115 + 30 * Math.sin(now / 900 + i), 200 + Math.floor(i / 12) * 130 + 12 * Math.cos(now / 700 + i)));
    const placed = turns.seat(crowd, { now, ...VIEW });
    assertClear(placed);
    placed.forEach((p) => had.add(p.id));
    most = Math.max(most, placed.length);
  }
  assert.equal(had.size, 60);
  assert.ok(most > 5 && most * 180 * 60 <= VIEW.width * VIEW.height * 0.18, `${most}`);
});

test('the puffs of one bubble never run through another', () => {
  const turns = new Turns(), row = Array.from({ length: 14 }, (_, i) => person(`r${i}`, 150 + i * 60, 400, { w: 100 }));
  for (let now = 0; now < 60e3; now += 100) {
    const placed = turns.seat(row, { now, ...VIEW });
    for (const p of placed) for (const o of placed) if (o !== p) assert.ok(!(o.box.x < p.x && o.box.x + o.box.w > p.x && o.box.y > p.box.y && o.box.y < p.y), `${p.id} through ${o.id}`);
  }
});

test('one that has the room to itself keeps its bubble', () => {
  const turns = new Turns(), alone = [person('a', 800, 400)];
  for (let now = 0; now < 60e3; now += 500) assert.equal(turns.seat(alone, { now, ...VIEW }).length, 1);
});

test('the ones being looked at are always there, whole, and the others make way', () => {
  const turns = new Turns(), crowd = [person('a', 700, 300), person('b', 760, 300), person('c', 730, 330)];
  turns.seat(crowd, { now: 0, ...VIEW });
  const looked = [person('b', 760, 300, { full: true, w: 360, h: 200 }), person('c', 730, 330, { full: true, w: 360, h: 200 }), crowd[0]];
  const placed = turns.seat(looked, { now: 10, ...VIEW });
  assert.deepEqual(placed.filter((p) => p.full).map((p) => p.id), ['b', 'c']);
  assertClear(placed);
  const corner = turns.seat([person('d', 5, 20, { full: true, w: 360, h: 200 })], { now: 20, ...VIEW });
  assert.equal(corner.length, 1);
  assertClear(corner);
});

test('a bubble rather hangs where it hides nothing important', () => {
  const avoid = [{ x: 0, y: 0, w: 780, h: 900 }];
  const [{ box }] = new Turns().seat([person('a', 800, 400)], { now: 0, avoid, ...VIEW });
  assert.ok(box.x > 740);
});

test('without motion all that fit come at once', () => {
  const row = [100, 500, 900, 1300].map((x, i) => person(`p${i}`, x, 400));
  assert.equal(new Turns().seat(row, { now: 0, ...VIEW }).length, 1);
  assert.equal(new Turns().seat(row, { now: 0, atOnce: true, ...VIEW }).length, 4);
});

test('every kind the server can send has a name and a picture', () => {
  const source = readFileSync(new URL('../src/bullpen/thoughts.py', import.meta.url), 'utf8');
  const sent = [...source.matchAll(/": "([a-z]+)",$/gm)].map((m) => m[1]), said = [...source.matchAll(/(?:return|else|kind =|sort =|if .* and \.*) "([a-z]+)"/g)].map((m) => m[1]);
  assert.ok(sent.length > 10 && said.length > 5);
  for (const kind of [...sent, ...said, 'test', 'wait', 'say', 'found', 'failed']) assert.ok(KINDS.includes(kind) && NAMES[kind], kind);
  for (const kind of KINDS) {
    const seen = [];
    drawIcon({ fillRect: (x, y) => seen.push([x, y]), set fillStyle(c) { assert.match(c ?? '', /^#[0-9a-f]{6}$/, kind); } }, kind, 0, 0);
    assert.ok(seen.length > 30 && seen.every(([x, y]) => x < ICON && y < ICON), kind);
  }
  assert.throws(() => drawIcon({}, 'nonsense', 0, 0), /Unknown kind/);
});

test('an emoji is never cut in half', () => {
  for (const face of ['\u{1F600}', '\u{1F469}\u200D\u{1F680}', '\u{1F44D}\u{1F3FD}']) for (const width of [50, 70, 150, 170]) {
    for (const most of [2, 99]) for (const line of wrap(face.repeat(30), width, most, measure)) {
      assert.ok(line.isWellFormed());
      assert.equal(line.replaceAll(face, '').replace('…', ''), '');
    }
  }
});

test('the marks around words go, and the same signs in code stay', () => {
  for (const [marked, plain] of JSON.parse(readFileSync(new URL('./marks.json', import.meta.url), 'utf8'))) assert.equal(unmarked(marked), plain);
});

// Just enough of a browser for the parts that draw nothing.
function browser(storage) {
  const element = () => ({ getContext: () => new Proxy({}, { get: () => () => {}, set: () => true }), setAttribute() {}, append() {}, addEventListener(_, run) { this.click = run; } });
  globalThis.document = { createElement: element };
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, get: storage });
}

test('a browser that blocks storage still gets its bubbles and a working button', (t) => {
  const warned = t.mock.method(console, 'warn', () => {});
  browser(() => { throw new DOMException('denied', 'SecurityError'); });
  const thoughts = new Thoughts(() => {}), button = thoughts.button();
  assert.equal(thoughts.on, true);
  button.click();
  assert.equal(thoughts.on, false);
  assert.match(button.title, /does not let the page remember/);
  assert.equal(warned.mock.callCount(), 2);
  const kept = {};
  browser(() => ({ getItem: (k) => kept[k] ?? null, setItem: (k, v) => { kept[k] = v; } }));
  new Thoughts(() => {}).button().click();
  assert.equal(new Thoughts(() => {}).on, false);
});

test('a bubble that opens under the mouse stays under it, wherever the mouse touched it', () => {
  browser(() => ({ getItem: () => null }));
  const crowd = Array.from({ length: 30 }, (_, i) => person(`g${i}`, 60 + (i % 10) * 160, 90 + Math.floor(i / 10) * 260));
  const small = new Turns().seat(crowd, { now: 0, atOnce: true, ...VIEW });
  assert.ok(small.length > 8);
  for (const { id, box } of small) for (const [ax, ay] of [[0, 0], [1, 0], [0, 1], [1, 1], [0.5, 0.5]]) for (const [w, h] of [[360, 160], [150, 50]]) {
    const turns = new Turns(), thoughts = new Thoughts(() => {}), x = box.x + ax * (box.w - 1), y = box.y + ay * (box.h - 1);
    thoughts.boxes = turns.seat(crowd, { now: 0, atOnce: true, ...VIEW });
    for (let now = 10; now < 40e3; now += 400) {
      assert.equal(thoughts.at(x, y), id);
      const looked = crowd.map((p) => (p.id === id ? { ...p, x: p.x + now / 400, w, h, full: true, grip: thoughts.grip } : p));
      thoughts.boxes = turns.seat(looked.sort((a, b) => b.full - a.full), { now, ...VIEW });
      assertClear(thoughts.boxes);
      for (const o of thoughts.boxes) if (o.id !== id) assert.ok(apart(o.box, box), `${o.id} moved in under the mouse on ${id}`);
    }
  }
});

test('whoever needs the user has a bubble all the time, and everybody else still gets a turn', () => {
  const view = { width: 780, height: 700 }, turns = new Turns(), had = new Map();
  let frames = 0, crowd, fixed;
  for (let now = 0; now < 300e3; now += 100, frames++) {
    crowd = Array.from({ length: 40 }, (_, i) => person(`n${i}`, 60 + (i % 8) * 95, 120 + Math.floor(i / 8) * 110, { w: 240, h: 60, urgent: i === 17 }));
    const placed = turns.seat(crowd, { now, ...view });
    fixed = placed.filter((p) => p.urgent);
    for (const p of placed) had.set(p.id, (had.get(p.id) ?? 0) + 1);
  }
  assert.equal(had.get('n17'), frames);
  // Only who has no place at all beside that bubble goes without.
  for (const p of crowd) assert.equal(had.has(p.id), p.urgent || turns.slot(p, undefined, fixed, [], view.width, view.height) !== null, p.id);
});

test('in a crowd a bubble is only a picture, except for who needs the user and who is looked at', () => {
  const pen = new Proxy({}, { get: (_, k) => (k === 'measureText' ? (t) => ({ width: t.length * 8 }) : () => {}), set: () => true });
  globalThis.document = { createElement: () => ({ getContext: () => pen }) };
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, get: () => ({ getItem: () => null }) });
  const out = { canvas: { width: 1600, height: 960 }, fillRect() {}, drawImage() {} }, thoughts = new Thoughts(() => {});
  const wide = (busy, looked = []) => {
    const ids = [...Array.from({ length: busy }, (_, i) => `w${i}`), 'ask'];
    const people = ids.map((id, i) => ({ x: 150 + i * 280, top: 400, low: 460, w: { id, state: id === 'ask' ? 'waiting' : 'working', thought: { kind: id === 'ask' ? 'ask' : 'think', by: 'thought', text: 'The total is off by one' } } }));
    thoughts.draw(out, people, { from: { x: 0, y: 0 }, s: 1, dpr: 1, looked, avoid: [], calm: true, now: 0, foot: 60 });
    assert.equal(thoughts.boxes.length, ids.length);
    assert.ok(ids.every((id) => thoughts.shows(id)));
    return Object.fromEntries(thoughts.boxes.map((b) => [b.id, b.box.w > 60]));
  };
  assert.deepEqual(wide(2), { w0: true, w1: true, ask: true });
  assert.deepEqual(wide(4, ['w1']), { w0: false, w1: true, w2: false, w3: false, ask: true });
  assert.equal(wide(3).w0, false, 'one less does not make them all change back');
  assert.equal(wide(2).w0, true);
});

test('several who need the user take turns among themselves', () => {
  const turns = new Turns(), had = new Set();
  for (let now = 0; now < 60e3; now += 100) turns.seat([700, 720, 740].map((x) => person(`u${x}`, x, 100, { urgent: true })), { now, ...VIEW }).forEach((p) => had.add(p.id));
  assert.equal(had.size, 3);
});

test('next to somebody whose bubble always comes back, the one between two gets a turn', () => {
  const turns = new Turns(), had = new Set(), row = [person('left', 300, 400, { letters: 0 }), person('mid', 400, 400, { w: 380 }), person('right', 500, 400, { letters: 90 })];
  for (let now = 0; now < 60e3; now += 100) turns.seat(row, { now, ...VIEW, height: 470 }).forEach((p) => had.add(p.id));
  assert.equal(had.size, 3);
});
