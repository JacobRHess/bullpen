import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Chart } from '../src/bullpen/static/map-layout.js';
import { blocked, ropePaths } from '../src/bullpen/static/map-ropes.js';
import { GAP_MS, Kin, MOST_STUMPS, STUMP_MS, plateWords, tokenWords } from '../src/bullpen/static/map-kin.js';

const box = (id, boss = null) => ({ id, boss, w: boss ? 114 : 142, h: boss ? 72 : 102 });
function family(lead, teams) {
  return [box(lead), ...teams.flatMap((n, i) => [box(`${lead}${i}`, lead), ...Array.from({ length: n }, (_, j) => box(`${lead}${i}-${j}`, `${lead}${i}`))])];
}
function assertApart(chart, n) {
  const all = [...chart.at];
  assert.equal(all.length, n);
  all.forEach(([a, p], i) => all.slice(i + 1).forEach(([b, q]) => assert.ok(Math.abs(p.x - q.x) >= (p.w + q.w) / 2 || Math.abs(p.y - q.y) >= (p.h + q.h) / 2, `${a} lies over ${b}`)));
}
const w = (id, parent, more = {}) => ({ id, name: id, kind: 'claude', state: 'working', activity: 'Reading files', since: 1000, detail: { started: 1000 }, ...(parent && { parent }), ...more });
const ids = (kin) => [...kin.nodes.keys()].sort();

for (const [name, teams] of [['alone', []], ['one chudling', [0]], ['60 in 3 levels', [9, 8, 7, 6, 5, 4, 3, 2, 2, 1, 1, 0]], ['60 in one ring', Array(60).fill(0)], ['60 below one', [59]]]) {
  for (const aspect of [1.4, 0.7]) test(`nobody overlaps on the map: ${name}, at ${aspect}`, () => {
    const nodes = family('a', teams), chart = new Chart();
    chart.arrange(nodes, aspect);
    assertApart(chart, nodes.length);
    assert.deepEqual([chart.at.get('a').x, chart.at.get('a').y], [0, 0]);
  });
}

test('the whole office fits on one map, and the same people are always laid out the same way', () => {
  const nodes = [...family('a', [3, 0, 2]), ...family('b', [0, 0]), ...'cdefghijk'.split('').map((id) => box(id))], [one, two] = [new Chart(), new Chart()];
  one.arrange(nodes);
  two.arrange(nodes);
  assertApart(one, nodes.length);
  assert.deepEqual([...one.at], [...two.at]);
});

test('nobody on the map moves when others come and go', () => {
  const all = [...family('a', [9, 8, 7, 6, 5, 4, 3, 2, 2, 1, 1, 0]), ...family('b', [2, 2])], chart = new Chart(), seen = new Map();
  for (let n = 1; n <= all.length; n++) {
    chart.arrange(all.slice(0, n));
    for (const [id, b] of chart.at) { if (seen.has(id)) assert.deepEqual(b, seen.get(id)); seen.set(id, { ...b }); }
  }
  assertApart(chart, all.length);
  assert.equal(chart.arrange(all), false);
  const fewer = all.filter((n) => !/^a[0-3]/.test(n.id));
  assert.equal(chart.arrange(fewer), true);
  for (const [id, b] of chart.at) assert.deepEqual(b, seen.get(id));
  assertApart(chart, fewer.length);
});

test('the arrow keys find a way to everybody', () => {
  const nodes = family('a', [4, 2, 0, 3]), chart = new Chart(), reached = new Set(['a']), queue = ['a'];
  chart.arrange(nodes);
  while (queue.length) {
    const from = queue.pop();
    for (const way of [[1, 0], [-1, 0], [0, 1], [0, -1]]) { const to = chart.next(from, ...way); if (to && !reached.has(to)) { reached.add(to); queue.push(to); } }
  }
  assert.equal(reached.size, nodes.length);
});

for (const [name, teams] of [...[6, 10, 14, 20, 30, 60].map((n) => [`${n} in one ring`, Array(n).fill(0)]), ['60 in 3 levels', [9, 8, 7, 6, 5, 4, 3, 2, 2, 1, 1, 0]], ['60 below one', [59]]]) {
  for (const aspect of [1.4, 0.7]) test(`no rope runs under anybody it does not belong to: ${name}, at ${aspect}`, () => {
    const nodes = family('a', teams), chart = new Chart(), feet = ({ x, y, h }) => ({ x, y: y - (h > 72 ? 5 : 10) });
    chart.arrange(nodes, aspect);
    const ties = nodes.filter((n) => n.boss).map((n) => ({ id: n.id, boss: n.boss, from: feet(chart.at.get(n.boss)), to: feet(chart.at.get(n.id)) })), paths = ropePaths(chart.at, ties);
    assert.equal(paths.size, ties.length);
    for (const t of ties) {
      const path = paths.get(t.id);
      assert.ok(!blocked(path, chart.at, t.id, t.boss), `the rope from ${t.boss} to ${t.id}`);
      assert.deepEqual([path[0], path.at(-1)], [t.from, t.to]);
      path.slice(1).forEach((p, i) => assert.ok(Math.hypot(p.x - path[i].x, p.y - path[i].y) < 3));
    }
  });
}

test('a rope goes round whoever stands in the way, and straight if nobody does', () => {
  const at = (y) => ({ x: 0, y, w: 100, h: 60 }), ties = [{ id: 'far', boss: 'lead', from: { x: 0, y: 0 }, to: { x: 0, y: 200 } }];
  const wide = (boxes) => Math.max(...ropePaths(new Map(boxes), ties).get('far').map((p) => Math.abs(p.x)));
  assert.equal(wide([['lead', at(0)], ['far', at(200)]]), 0);
  assert.ok(wide([['lead', at(0)], ['near', at(100)], ['far', at(200)]]) >= 50);
});

test('starting and ending send a messenger, but the first look does not', () => {
  const kin = new Kin();
  assert.deepEqual(kin.observe([w('lead'), w('a', 'lead')], [], 0), []);
  assert.deepEqual(kin.observe([w('lead'), w('a', 'lead'), w('b', 'a')], [], 1), [{ kind: 'start', to: 'b', from: 'a' }]);
  assert.deepEqual(kin.observe([w('lead'), w('a', 'lead')], [], 2), [{ kind: 'report', from: 'b', to: 'a' }]);
  assert.equal(kin.nodes.get('b').ended, 2);
  assert.deepEqual([kin.depth('b'), kin.top('b')], [2, 'lead']);
});

test('one that had long been silent or was lost sight of ends without a report', () => {
  const kin = new Kin();
  kin.observe([w('lead'), w('a', 'lead', { state: 'idle' }), w('b', 'lead', { stale: 5 })], [], 0);
  assert.deepEqual(kin.observe([w('lead')], [], 1), []);
  assert.deepEqual(ids(kin), ['a', 'b', 'lead']);
});

test('those who go together with their lead have not reported', () => {
  const kin = new Kin(), other = w('other');
  kin.observe([other, w('lead'), w('a', 'lead'), w('b', 'lead'), w('b0', 'b')], [], 0);
  assert.deepEqual(kin.observe([other], [], 1), []);
  assert.deepEqual(ids(kin), ['a', 'b', 'b0', 'lead', 'other']);
  const one = new Kin();
  one.observe([w('lead'), w('b', 'lead'), w('b0', 'b')], [], 0);
  assert.deepEqual(one.observe([w('lead')], [], 1), [{ kind: 'report', from: 'b', to: 'lead' }]);
});

test('what happened while there was no contact is not shown as if it had just happened', () => {
  const kin = new Kin(), helper = w('crew:1', 'manager', { helps: 'lead' }), found = (say) => [{ id: 'crew:1', state: 'working', say }];
  kin.observe([w('lead'), w('a', 'lead'), helper], found('one'), 1000);
  const back = 1000 + GAP_MS * 10;
  assert.deepEqual(kin.observe([w('lead'), w('new', 'lead'), helper], found('two'), back), []);
  assert.equal(plateWords(kin.nodes.get('a'), back)[1], 'Ended, last seen 5m ago');
  assert.deepEqual(kin.observe([w('lead'), helper], found('two'), back + 2000), [{ kind: 'report', from: 'new', to: 'lead' }]);
  assert.equal(plateWords(kin.nodes.get('new'), back + 2000)[1], 'Ended under 1m ago');
  kin.observe([w('lead'), w('a', 'lead'), helper], found('two'), back + 4000);
  kin.observe([w('lead'), helper], found('two'), back + 6000);
  assert.equal(plateWords(kin.nodes.get('a'), back + 6000)[1], 'Ended under 1m ago');
});

test('a released helper belongs to the lead it joined, and reports after every round', () => {
  const kin = new Kin(), helper = w('crew:1', 'manager', { helps: 'lead' }), found = (state, say) => [{ id: 'crew:1', state, say }];
  kin.observe([w('lead'), helper], [], 0);
  assert.equal(kin.top('crew:1'), 'lead');
  const home = [{ kind: 'report', from: 'crew:1', to: 'lead' }];
  assert.deepEqual(kin.observe([w('lead'), helper], found('working', 'one'), 1), home);
  assert.deepEqual(kin.observe([w('lead'), helper], found('working', 'one'), 2), []);
  assert.deepEqual(kin.observe([w('lead')], found('done', 'one'), 3), home);
  const called = new Kin();
  called.observe([w('lead'), helper], [], 0);
  assert.deepEqual(called.observe([w('lead')], found('recalled', null), 1), []);
});

test('a stump goes when its time is up, though never from under somebody else', () => {
  const kin = new Kin();
  kin.observe([w('lead'), w('a', 'lead'), w('b', 'a')], [], 0);
  kin.observe([w('lead'), w('b', 'a')], [], 1);
  kin.observe([w('lead'), w('b', 'a')], [], STUMP_MS + 2);
  assert.deepEqual(ids(kin), ['a', 'b', 'lead']);
  kin.observe([w('lead')], [], STUMP_MS + 3);
  assert.deepEqual(ids(kin), ['b', 'lead', 'a'].sort());
  kin.observe([w('lead')], [], STUMP_MS * 2 + 4);
  assert.deepEqual(ids(kin), ['lead']);
});

test('only so many stumps are kept, and somebody who comes back is alive again', () => {
  const kin = new Kin(), team = Array.from({ length: MOST_STUMPS + 10 }, (_, i) => w(`s${i}`, 'lead'));
  kin.observe([w('lead'), ...team], [], 0);
  kin.observe([w('lead')], [], 1);
  assert.equal(kin.nodes.size, MOST_STUMPS + 1);
  kin.observe([w('lead'), team[0]], [], 2);
  assert.equal(kin.nodes.get('s0').ended, null);
});

test('parents in a ring neither hang the map nor lose anybody', () => {
  const kin = new Kin();
  kin.observe([w('a', 'c'), w('b', 'a'), w('c', 'b'), w('self', 'self')], [], 0);
  const nodes = kin.family(null).map((n) => box(n.id, n.boss)), chart = new Chart();
  chart.arrange(nodes);
  assertApart(chart, 4);
});

test('a plate says what is known and nothing else', () => {
  const now = 1000 + 5 * 60e3, plate = (x, ended = null) => plateWords({ w: x, ended }, now);
  assert.deepEqual(plate(w('a', 'lead', { context: 34321 })), ['a', 'Reading files', 'for 5m, 34k tokens']);
  assert.deepEqual(plate(w('a', 'lead', { stale: 1000 })), ['a', 'Not seen for 5m', '']);
  assert.deepEqual(plate(w('a', null, { state: 'idle', activity: null, since: null })), ['a', 'Idle', '']);
  assert.deepEqual(plate(w('a', 'lead'), now - 90e3), ['a', 'Ended 1m ago', '']);
  assert.deepEqual([999, 1000, 999_499, 999_500].map(tokenWords), ['999 tokens', '1k tokens', '999k tokens', '1.0M tokens']);
});
