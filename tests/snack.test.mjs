import assert from 'node:assert/strict';
import test from 'node:test';
import { Snack } from '../src/bullpen/static/snack.js';

function office(names) {
  const people = names.map((id, i) => ({ id, x: 500 + i * 60, y: 100, still: true })), ends = [];
  let seed = 7;
  const snack = new Snack({
    at: () => ({ x: 70, y: 270 }),
    guests: () => people,
    called: () => { for (const p of people) p.still = !snack.place(p.id); },
    felt: (id, _, kind) => ends.push([id, kind]),
    random: () => (seed = (seed * 16807) % 2147483647) / 2147483647,
  });
  const run = (seconds, look = () => {}) => {
    for (let i = 0; i < seconds * 10; i++) {
      for (const p of people) {
        const to = snack.place(p.id);
        if (!to || p.still) continue;
        const far = Math.hypot(to.x - p.x, to.y - p.y), go = Math.min(far, 8);
        if (far) { p.x += ((to.x - p.x) / far) * go; p.y += ((to.y - p.y) / far) * go; }
        p.still = far <= 8;
      }
      snack.step(0.1);
      look();
    }
  };
  return { snack, people, ends, run };
}

test('the first one there eats it, the one right behind gets nothing', () => {
  const { snack, ends, run } = office(['a', 'b', 'c']);
  let most = 0;
  run(60, () => { most = Math.max(most, snack.runners.length); });
  assert.equal(most, 2);
  assert.deepEqual(ends.map(([, kind]) => kind), ['cheer', 'slump']);
  assert.notEqual(ends[0][0], ends[1][0]);
  assert.deepEqual([snack.out, snack.runners.length], [false, 0]);
});

test('there is one doughnut every few minutes and never a second', () => {
  const { snack, ends, run } = office(['a', 'b']);
  let put = 0, was = false;
  run(3600, () => { if (snack.out && !was) put++; was = snack.out; assert.ok(!snack.out || !snack.runners.some((r) => r.mood === 'cheer')); });
  assert.ok(put >= 9 && put <= 20, String(put));
  assert.equal(ends.filter(([, kind]) => kind === 'cheer').length, put);
});

test('it waits while nobody is free, and who gets work goes back', () => {
  const { snack, people, ends, run } = office([]);
  run(300);
  assert.ok(snack.out);
  people.push({ id: 'late', x: 5000, y: 100, still: true });
  run(10);
  assert.ok(snack.place('late'));
  people.pop();
  run(1);
  assert.equal(snack.place('late'), null);
  assert.ok(snack.out && !ends.length);
});
