import assert from 'node:assert/strict';
import test from 'node:test';
import './page.mjs';

globalThis.addEventListener = () => {};

const { nearest, since, size, stretches, openGraphs } = await import('../src/bullpen/static/graphs.js');
const row = (at, v) => [at, v, v, v, v];

test('a time without readings breaks the line on every range', () => {
  for (const every of [5, 15, 60, 240]) {
    const gap = every === 5 ? 4 : 2, points = [row(0, 1), row(every, 2), row(every * (1 + gap), 3)];
    assert.deepEqual(stretches(points, 0, every), [[[0, 1], [every, 2]], [[every * (1 + gap), 3]]]);
  }
});

test('one missing figure breaks only its own line, and is not drawn as zero', () => {
  const points = [row(0, 1), [15, null, 5, 5, 5], row(30, 2)];
  assert.deepEqual(stretches(points, 0, 15), [[[0, 1]], [[30, 2]]]);
  assert.equal(stretches(points, 1, 15).length, 1);
});

test('nothing is read off where there was no reading', () => {
  assert.equal(nearest([row(0, 1), row(300, 2)], 150, 15), null);
  assert.equal(nearest([row(0, 1), row(300, 2)], 295, 15)[0], 300);
  assert.equal(nearest([], 5, 15), null);
});

test('sizes are said only where they are known', () => {
  const c = { totals: { ram: 64 * 2 ** 30 } };
  assert.equal(size(c, 2, 50), '32 of 64 GB');
  assert.equal(size(c, 3, 50), '');
  assert.equal(size(c, 0, 50), '');
  assert.equal(size(c, 2, null), '');
});

test('a reading from another day is said with its day', () => {
  const now = new Date(2026, 11, 25, 20, 0).getTime() / 1000;
  assert.doesNotMatch(since(now - 3600, now), /Dec/);
  assert.match(since(now - 3 * 86400, now), /Dec 22/);
});

test('the window shows the latest reading, and says since when there is none', async () => {
  const box = document.getElementById('graphs');
  box.showModal = () => { box.open = true; };
  const known = { totals: {}, average: [20, 20, 20, null], peak: [90, 90, 90, null], points: [row(985, 20)] };
  globalThis.fetch = async () => Response.json({ at: 1000, seconds: 3600, every: 15, computers: [{ ...known, name: 'This PC', last: 999, now: [77, 77, 77, null] }, { ...known, name: '<b>EVO</b>', last: 500, now: null }] });
  openGraphs();
  await new Promise((done) => setImmediate(() => setImmediate(done)));
  await new Promise((done) => setImmediate(done));
  const said = box.textContent;
  assert.match(said, /77%/);
  assert.match(said, /Average 20%, peak 90%/);
  assert.doesNotMatch(said, /Each point/);
  assert.match(said, /<b>EVO<\/b>No reading since/);
});
