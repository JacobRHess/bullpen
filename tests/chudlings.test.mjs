import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Swarm, carry, isLoose, lift, toss, tumble } from '../src/bullpen/static/chudlings.js';
import { spotsAt } from '../src/bullpen/static/chudling-life.js';

const yard = { x: 100, y: 100, w: 200, h: 100 }, bounds = { x0: 0, x1: 400, y0: 0, y1: 300 }, nest = { x: 20, y: 100 };
const inYard = () => [{ x: 200, y: 150 }];
const ways = { home: () => null, routeOut: inYard, routeBack: inYard, errand: inYard, toward: (_, boss) => [{ x: boss.x, y: boss.y }], toLead: () => [{ x: 380, y: 280 }], leadAt: () => ({ id: 'lead', x: 390, y: 280 }) };
const child = (id, state = 'working') => ({ id, kind: 'claude', state, activity: null, parent: 'lead' });
const sync = (swarm, workers, first = false) => swarm.sync(workers, { yard, bounds, nest, ways, colourOf: () => [], first, still: false, moved: false });
const run = (swarm, seconds, dt = 0.05) => { for (let t = 0; t < seconds; t += dt) swarm.step(dt, t, new Set()); };

for (const dt of [1 / 60, 0.1, 0.25]) {
  test(`someone thrown lands inside the building and gets up, at ${Math.round(1 / dt)} frames a second`, () => {
    const o = { x: 200, y: 150 };
    let landed = 0;
    lift(o);
    carry(o, 210, 140);
    assert.ok(isLoose(o) && tumble(o, dt, bounds, () => landed++));
    toss(o, 9000, -4000);
    for (let t = 0; t < 15 && !landed; t += dt) {
      tumble(o, dt, bounds, () => landed++);
      assert.ok(o.x >= 0 && o.x <= 400 && o.y >= 0 && o.y <= 300);
    }
    assert.equal(landed, 1);
    assert.equal(isLoose(o), false);
    assert.equal(tumble(o, dt, bounds, () => landed++), false);
  });
}

test('there is one chudling for every subagent, and one that ends withers away', () => {
  const swarm = new Swarm();
  sync(swarm, [child('a'), child('b')], true);
  assert.equal(swarm.all.size, 2);
  sync(swarm, [child('b')]);
  run(swarm, 1);
  assert.ok(swarm.all.get('a').leaving);
  run(swarm, 12);
  assert.deepEqual([...swarm.all.keys()], ['b']);
});

test('newcomers come out of the nest and leave it', () => {
  const swarm = new Swarm();
  sync(swarm, [child('a')]);
  const c = swarm.all.get('a');
  assert.deepEqual([c.x, c.y], [nest.x, nest.y]);
  run(swarm, 12);
  assert.equal(c.inside, false);
  assert.ok(Math.hypot(c.x - nest.x, c.y - nest.y) > 40);
});

test('releasing the swarm counts who runs, and an empty nest releases nobody', () => {
  const swarm = new Swarm();
  sync(swarm, [], true);
  assert.equal(swarm.stampede(inYard()), 0);
  sync(swarm, [child('a'), child('b')], true);
  assert.equal(swarm.stampede(inYard()), 2);
});

test("a subagent's own subagent is tiny and catches up with it from anywhere", () => {
  const swarm = new Swarm(), late = { ...child('b'), parent: 'a' };
  sync(swarm, [child('a')], true);
  sync(swarm, [child('a'), late]);
  const [a, b] = ['a', 'b'].map((id) => swarm.all.get(id));
  assert.deepEqual([a.tiny, b.tiny], [false, true]);
  run(swarm, 10);
  assert.ok(Math.hypot(a.x - b.x, a.y - b.y) < 60);
  sync(swarm, [late]);
  run(swarm, 13);
  assert.deepEqual([...swarm.all.keys()], ['b']);
});

test('they make room for a meeting, also when nothing may move', () => {
  const table = { x: 90, y: 120, rx: 60, ry: 38 }, yard = { x: 0, y: 60, w: 400, h: 120 };
  for (const still of [true, false]) {
    const swarm = new Swarm(), workers = Array.from({ length: 60 }, (_, i) => ({ id: `c${i}`, state: 'working', activity: '' }));
    swarm.sync(workers, { yard, bounds: yard, nest: { x: 0, y: 0 }, ways, colourOf: () => 'red', first: true, still, moved: false });
    const inside = () => [...swarm.all.values()].filter((c) => Math.hypot((c.x - table.x) / table.rx, (c.y - table.y) / table.ry) < 0.99).length;
    assert.ok(inside() > 0);
    swarm.keepOffFrom(table);
    if (still) assert.equal(inside(), 0);
    const to = swarm.clamp({ x: 91, y: 121 });
    assert.ok(Math.hypot((to.x - table.x) / table.rx, (to.y - table.y) / table.ry) > 0.99);
    swarm.keepOffFrom(null);
    assert.deepEqual(swarm.clamp({ x: 91, y: 121 }), { x: 91, y: 121 });
  }
});

const HOME = { x: 60, y: 260 }, DESK = { item: 'desk', ...HOME, itemX: HOME.x, itemY: HOME.y - 20, label: { y: HOME.y, h: 14 } }, near = () => [{ x: HOME.x + 20, y: HOME.y }, HOME];
const helping = { ...ways, home: (w) => (w.helps ? spotsAt(DESK) : null), routeOut: near, routeBack: near, errand: near };
const helper = (id, helps = 'lead') => ({ ...child(id), parent: 'manager', helps });
const away = (c) => Math.hypot(c.x - HOME.x, c.y - HOME.y);
const settle = (swarm, workers, still) => swarm.sync(workers, { yard, bounds, nest, ways: helping, colourOf: () => [], first: false, still, moved: false });

test('a released chudling stays at the desk of the lead it joined', () => {
  const swarm = new Swarm(), three = ['a', 'b', 'c'].map((id) => helper(id));
  settle(swarm, three, false);
  run(swarm, 20);
  let far = 0;
  for (let i = 0; i < 60; i++) {
    settle(swarm, three.map((w) => ({ ...w, activity: `Reading ${i}` })), false);
    run(swarm, 1);
    // The way round the screen is 70 from the chair.
    far += [...swarm.all.values()].filter((c) => away(c) > 75).length;
  }
  assert.equal(far, 0);
});

test('without motion it stands at that desk too, each in its own place, also if it joins later', () => {
  const swarm = new Swarm();
  settle(swarm, [helper('a'), helper('b'), helper('late', null)], true);
  const [a, b, late] = ['a', 'b', 'late'].map((id) => swarm.all.get(id));
  assert.ok(away(a) < 60 && away(b) < 60 && Math.hypot(a.x - b.x, a.y - b.y) > 10);
  assert.ok(late.y <= yard.y + yard.h && away(late) > 60);
  settle(swarm, [helper('a'), helper('b'), helper('late')], true);
  assert.ok(away(late) < 60);
});
