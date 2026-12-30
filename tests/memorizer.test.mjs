import './page.mjs';
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { farewells } from '../src/bullpen/static/farewell.js';
import { Memorizer, refusal } from '../src/bullpen/static/memorizer.js';
import { ONLY_TO_LOOK, allow } from '../src/bullpen/static/post.js';

const w = (state, more = {}) => ({ id: 'claude:a:1', name: 'A', kind: 'claude', state, detail: {}, ...more });
const AT = { x: 100, y: 100, w: 88, h: 60 };
let now = 0, asked = [], timers = [];
performance.now = () => now;
globalThis.setTimeout = (run, ms) => { timers.push({ run, at: now + ms }); return timers.length; };
globalThis.clearTimeout = (n) => { if (timers[n - 1]) timers[n - 1].run = () => {}; };
globalThis.fetch = async (path, { body }) => { asked.push([path, JSON.parse(body)]); return { ok: true, json: async () => ({ n: 1 }) }; };
const rest = () => new Promise((done) => setImmediate(done));
async function wait(ms) {
  for (const end = now + ms; now < end;) {
    now += 50;
    const due = timers.filter((t) => t.at <= now);
    for (const t of due) { t.at = Infinity; t.run(); }
    await rest();
  }
}
function office({ meets = [] } = {}) {
  const out = [], m = new Memorizer({ sendTo() {}, out: (a) => out.push(a), changed() {}, meets: (id) => meets.includes(id), screech() {} });
  const a = { w: w('idle'), x: 140, y: 130, path: [], look: { accent: [] } };
  m.sync(AT, [], [a], true);
  return { m, a, out };
}
beforeEach(() => { asked = []; timers = []; now = 1e6; allow('token'); });

test('someone who needs the user is not called busy', () => {
  assert.match(refusal(w('waiting')), /needs you\. Answer it first/);
  assert.match(refusal(w('working')), /Still busy/);
  assert.equal(refusal(w('idle')), '');
  assert.match(refusal(w('waiting', { parent: 'claude:b:2' })), /with its lead/);
});

test('someone thrown over the machine bounces off and nothing is closed', async () => {
  const { m, a } = office();
  Object.assign(a, { flying: true, tx: 900, ty: -300, vz: 10, z: 30 });
  m.step([a]);
  assert.ok(a.flying && a.tx < 0 && a.ty > 0, 'it turns round');
  assert.match(m.plate(now), /Thrown ones bounce off/);
  await wait(9000);
  assert.deepEqual([asked, m.soon, Boolean(a.inside)], [[], [], false]);
});

test('someone let go over it is saved only after a few seconds to say no', async () => {
  const { m, a } = office();
  assert.ok(m.drop(a));
  await wait(4000);
  m.sync(AT, [], [a], false);
  assert.ok(a.inside && !asked.length);
  await wait(1500);
  assert.deepEqual(asked, [['api/memorize', { id: 'claude:a:1' }]]);
  m.sync(AT, [{ n: 1, at: 5, worker: a.w.id, state: 'reading', keep: 'yes' }], [a], false);
  assert.ok(a.inside);
});

test('"Keep it" in those seconds saves and closes nobody', async () => {
  const { m, a, out } = office();
  m.drop(a);
  await wait(1000);
  await m.keep(farewells(m.soon, [], now)[0]);
  await wait(9000);
  assert.deepEqual([asked, a.inside, out], [[], false, [a]]);
});

test('the button in the brain view waits as well, and says so', async () => {
  const { m, a } = office();
  m.ask(a.w);
  assert.equal(m.about(a.w).ready, false);
  assert.match(m.about(a.w).news, /Keep it/);
  await wait(3000);
  assert.deepEqual(asked, []);
  await wait(3000);
  assert.equal(asked.length, 1);
});

test('whoever starts to work, leaves or is called to a meeting in those seconds is left alone', async () => {
  for (const change of [(o) => { o.a.w = w('working'); }, (o) => { o.gone = true; }, (o) => { o.m.ways.meets = () => true; }]) {
    const o = office();
    o.m.drop(o.a);
    change(o);
    o.m.sync(AT, [], o.gone ? [] : [o.a], false);
    await wait(9000);
    assert.deepEqual([asked, o.m.soon], [[], []]);
  }
});

test('nobody in a meeting goes in, and on a page that can only look nobody does', () => {
  const { m, a } = office({ meets: ['claude:a:1'] });
  assert.equal(m.drop(a), false);
  assert.match(m.plate(now), /in a meeting/);
  allow(null);
  const other = office();
  assert.equal(other.m.drop(other.a), false);
  assert.equal(other.m.plate(now), ONLY_TO_LOOK);
});

test('while it is being saved it can still be kept open, until the closing begins', async () => {
  const { m } = office(), job = { n: 7, at: 5, name: 'A', worker: 'claude:a:1', state: 'writing', keep: 'yes' };
  const [line] = farewells([], [job, { ...job, n: 8, keep: null }, { ...job, n: 9, keep: 'kept' }], now);
  assert.deepEqual([line.words, line.button], ['A closes once it is saved', 'Keep it open']);
  await m.keep(line);
  assert.deepEqual(asked, [['api/memorize/keep', { n: 7 }]]);
  assert.deepEqual(farewells([], [job], now), []);
});
