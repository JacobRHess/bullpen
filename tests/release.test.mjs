import assert from 'node:assert/strict';
import { test } from 'node:test';
import { atRest, releaser } from '../src/bullpen/static/release.js';

const later = () => new Promise((done) => setImmediate(done));

function button(answers, out = 0) {
  const seen = { asked: 0, shown: [], told: [] }, open = [];
  const press = releaser({
    each: 4, usd: 0.5, most: 8, doers: 0, doer: 0, out: () => out, show: (...words) => seen.shown.push(words.join(' / ')), tell: (words) => seen.told.push(words),
    ask: () => { const answer = answers[seen.asked++]; return new Promise((yes, no) => open.push(() => (answer instanceof Error ? no(answer) : yes({ released: Array(answer).fill('crew:x'), say: `${answer} went out.` })))); },
  });
  return { press, seen, answer: async () => { open.shift()(); await later(); } };
}

test('one press is one request, and it says what a second one would add', async () => {
  const b = button([4]);
  assert.ok(b.press());
  assert.deepEqual(b.seen.shown, ['Opening the gate / Again: 8 in all, up to about $4']);
  await b.answer();
  assert.equal(b.seen.asked, 1);
  assert.deepEqual(b.seen.told, ['4 went out.']);
  assert.equal(b.seen.shown.at(-1), '4 more on the way');
});

test('two presses are added up, and a third while they are on their way does nothing', async () => {
  const b = button([4, 4]);
  assert.deepEqual([b.press(), b.press(), b.press()], [true, true, false]);
  assert.equal(b.seen.shown.at(-1), 'Opening the gate / 8 in all, up to about $4');
  await b.answer();
  assert.deepEqual(b.seen.told, []);
  await b.answer();
  assert.equal(b.seen.asked, 2);
  assert.deepEqual(b.seen.told, ['8 chudlings went out in all, up to about $4. 4 went out. 4 went out.']);
  assert.equal(b.seen.shown.at(-1), '8 more on the way');
  assert.ok(b.press(), 'and the button works again');
});

test('a failed press is said and does not hide who is out already', async () => {
  const b = button([4, new Error('No room.'), new Error('Closed.')]);
  b.press(); b.press();
  await b.answer(); await b.answer();
  assert.deepEqual(b.seen.told, ['4 went out. The other press sent nobody. No room.']);
  assert.equal(b.seen.shown.at(-1), '4 more on the way');
  b.press();
  await b.answer();
  assert.equal(b.seen.told.at(-1), 'The swarm was not released. Closed.');
  assert.equal(b.seen.shown.at(-1), 'Nobody came out');
});

test('the button never offers more than may go out', async () => {
  const terms = { each: 4, usd: 0.5, most: 8, doers: 0, doer: 0 };
  assert.deepEqual([0, 5, 8].map((out) => atRest(out, terms)[1]), ['4 more, up to about $2', '3 more, up to about $1.50', 'All 8 are out']);
  const b = button([2], 6);
  assert.deepEqual([b.press(), b.press()], [true, false], 'a second press could send nobody');
  assert.deepEqual(b.seen.shown, ['Opening the gate / 2 in all, up to about $1']);
  const full = button([0], 8);
  full.press();
  assert.equal(full.seen.shown[0], 'Opening the gate / All 8 are out');
});

test('the price counts those that follow to do the jobs', () => {
  assert.equal(atRest(0, { each: 8, usd: 0.5, most: 8, doers: 6, doer: 0.75 })[1], '8 more, up to about $8.50');
});
