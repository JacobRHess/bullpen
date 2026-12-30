import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Swarm, lift, toss } from '../src/bullpen/static/chudlings.js';
import { besideLead, crateAt, noteAt, noteText, spotsAt, toolOf } from '../src/bullpen/static/chudling-life.js';
import { asText, countByLead, grouped, handedIn, jobsByLead } from '../src/bullpen/static/finds.js';
import { findRoute, itemRect, planOffice } from '../src/bullpen/static/layout.js';

const leads = ['l1', 'l2', 'l3'].map((id) => ({ id, kind: 'claude', state: 'working' })), plan = planOffice(leads);
const inYard = () => [{ x: plan.hall.yard.x + 60, y: plan.hall.yard.y + 40 }];
const seatOf = (w) => plan.seats[w.helps];
const route = (from, to) => [...findRoute(plan, from, to).slice(1), to];
const ways = {
  home: (w) => (seatOf(w) ? spotsAt(seatOf(w)) : null),
  routeOut: (w) => (seatOf(w) ? route(plan.hall.nest, besideLead(seatOf(w))) : inYard()),
  routeBack: (c) => (seatOf(c.w) ? route(c, besideLead(seatOf(c.w))) : inYard()),
  errand: inYard,
  toward: (_, boss) => [{ x: boss.x, y: boss.y }],
  toLead: (c) => (seatOf(c.w) ? route(c, besideLead(seatOf(c.w))) : []),
  leadAt: (w) => (seatOf(w) ? { id: w.helps, x: seatOf(w).x, y: seatOf(w).y } : null),
};
const helper = (id, more = {}) => ({ id: `crew:${id}`, kind: 'claude', name: 'Looking for a bug', state: 'working', activity: 'Reading a.py', parent: 'manager', helps: 'l1', ...more });
const bounds = { x0: 0, x1: plan.w, y0: 0, y1: plan.h };
const sync = (swarm, workers, { found = {}, failed = [], first = false, still = false, now = 1e6 } = {}) => swarm.sync(workers, {
  yard: plan.hall.yard, bounds, nest: plan.hall.nest, ways, colourOf: () => [], first, still, moved: false, now,
  reports: new Map(workers.concat(failed.map((id) => ({ id }))).concat(Object.keys(found).map((id) => ({ id }))).map(({ id }) => [id, { found: found[id] ?? 0, failed: failed.includes(id) }])),
});
const run = (swarm, seconds, each = () => {}) => { for (let t = 0; t < seconds; t += 0.05) { swarm.step(0.05, t, new Set()); each(t); } };
const one = (swarm, id = 'crew:a') => swarm.all.get(id);

test('the tool follows from the step, and nothing is made up', () => {
  const tool = (activity, more = {}) => toolOf({ id: 'claude-sub:a', name: 'Fix the bug', state: 'working', activity, ...more });
  assert.deepEqual(['Reading a.py', 'Searching files', 'Editing a.py', 'Run the tests', 'Running a command', 'Look at the bug'].map((a) => tool(a)), ['book', 'glass', 'wrench', 'net', 'wrench', 'net']);
  assert.equal(tool(null), null);
  assert.equal(tool('Latest news'), null);
  assert.equal(tool('Reading a.py', { state: 'idle' }), null);
  assert.equal(tool('Reading a.py', { stale: 5 }), null);
  assert.equal(toolOf(helper('a', { activity: 'Searching files' })), 'net');
  assert.equal(toolOf(helper('a', { activity: 'Searching files', name: 'Looking for loose ends' })), 'glass');
  assert.equal(toolOf(helper('a', { activity: 'Writing its report' })), 'pen');
});

test('eight helpers of one lead each have a spot of their own at its desk', () => {
  const swarm = new Swarm(), all = [...'abcdefgh'].map((id) => helper(id));
  sync(swarm, all, { first: true });
  const spots = all.map((w) => one(swarm, w.id).perch);
  assert.equal(new Set(spots).size, 8);
  assert.deepEqual(new Set(spots.map((s) => s.pose)), new Set(['sit', 'look', 'peek', 'stand']));
  const { x, y, label } = plan.seats.l1;
  for (const s of spots) assert.ok(Math.abs(s.x - x) < 50 && s.y > y - 70 && s.y < label.y + label.h + 20);
});

test('a new helper comes out of the nest, reaches its desk and settles there', () => {
  const swarm = new Swarm();
  sync(swarm, []);
  sync(swarm, [helper('a')]);
  let settled = 0;
  run(swarm, 25, () => { settled += one(swarm).perch ? 1 : 0; });
  assert.ok(settled > 60, `${settled}`);
});

test('it latches on once, when it reaches its lead, and again only at another lead', () => {
  const swarm = new Swarm();
  let latched = 0, before = 0;
  const count = () => { const { latch, perch } = one(swarm); if (latch > before) { latched++; assert.ok(perch); } before = latch; };
  sync(swarm, []);
  sync(swarm, [helper('a')]);
  run(swarm, 120, count);
  assert.equal(latched, 1);
  sync(swarm, [helper('a', { helps: 'l2' })]);
  run(swarm, 60, count);
  assert.equal(latched, 2);
  const seated = new Swarm();
  sync(seated, [helper('a')], { first: true });
  run(seated, 1);
  assert.equal(one(seated).latch, 0, 'one that sat there before the page opened has long been tied');
});

test('findings that grow are carried to the lead at once, also from an errand, and only once', () => {
  const swarm = new Swarm(), landed = [];
  sync(swarm, [helper('a')], { first: true, found: { 'crew:a': 1 } });
  run(swarm, 0.5);
  assert.equal(one(swarm).deliver, false, 'what was found before the page opened is no news');
  const fly = swarm.papers.throwTo.bind(swarm.papers);
  swarm.papers.throwTo = (lead, ...way) => { landed.push(lead); fly(lead, ...way); };
  swarm.go(one(swarm), inYard());
  sync(swarm, [helper('a')], { found: { 'crew:a': 3 } });
  run(swarm, 15);
  sync(swarm, [helper('a')], { found: { 'crew:a': 3 } });
  run(swarm, 5);
  assert.deepEqual(landed, ['l1']);
});

test('one that is thrown on its way still delivers', () => {
  const swarm = new Swarm();
  let handed = 0;
  sync(swarm, [helper('a')], { first: true });
  swarm.papers.throwTo = () => handed++;
  sync(swarm, [helper('a')], { found: { 'crew:a': 1 } });
  run(swarm, 0.1);
  lift(one(swarm));
  run(swarm, 0.2);
  assert.equal(one(swarm).perch, null);
  toss(one(swarm), 200, 60);
  run(swarm, 25);
  assert.equal(handed, 1);
});

test('it cheers and slumps once for each step', () => {
  const swarm = new Swarm(), felt = (id, mood) => helper('a', { step: { id, mood } });
  sync(swarm, [felt('1', 'fail')], { first: true });
  assert.equal(one(swarm).mood, null, 'an old step is no news');
  sync(swarm, [felt('2', 'pass')]);
  assert.equal(one(swarm).mood.kind, 'cheer');
  run(swarm, 4);
  sync(swarm, [felt('2', 'pass')]);
  assert.equal(one(swarm).mood, null);
  sync(swarm, [felt('3', 'fail')]);
  assert.equal(one(swarm).mood.kind, 'slump');
});

test('a goodbye takes about 12 seconds: to its lead, a wave, and then it withers', () => {
  for (const from of ['desk', 'nest', 'yard']) {
    const swarm = new Swarm(), seat = plan.seats.l1, at = {};
    sync(swarm, [helper('a')], { first: true });
    if (from !== 'desk') Object.assign(one(swarm), { perch: null, ...(from === 'nest' ? { x: plan.hall.nest.x, y: plan.hall.nest.y + 6 } : inYard()[0]) });
    sync(swarm, [], { found: { 'crew:a': 1 } });
    run(swarm, 14, (t) => {
      const c = one(swarm);
      if (!c) at.gone ??= t;
      else if (Math.hypot(c.x - besideLead(seat).x, c.y - besideLead(seat).y) < 1) at.there ??= t;
      if (c?.bye <= 5) at.withers ??= t;
    });
    assert.ok(at.there < 5 && at.withers > 6.8 && at.withers < 7.3 && at.gone > 11.8 && at.gone < 12.4, `${from} ${JSON.stringify(at)}`);
    assert.equal(swarm.papers.landed.size + swarm.papers.flying.length, 0);
  }
});

test('nobody who is gone can be picked, and whoever comes back is alive again', () => {
  const swarm = new Swarm();
  sync(swarm, [helper('a')], { first: true });
  const { x, y } = one(swarm);
  assert.ok(swarm.at(x, y - 10));
  sync(swarm, []);
  assert.equal(swarm.at(x, y - 10), undefined);
  assert.equal(swarm.stampede(inYard()), 0);
  sync(swarm, [helper('a')]);
  assert.equal(one(swarm).leaving, false);
  run(swarm, 14);
  assert.ok(one(swarm));
});

test('a page that did not look for a while plays no goodbye for the long gone', () => {
  const swarm = new Swarm();
  sync(swarm, [helper('a'), helper('b')], { first: true, now: 1e6 });
  sync(swarm, [helper('b')], { now: 1e6 + 2000 });
  assert.equal(swarm.all.size, 2);
  sync(swarm, [helper('b')], { now: 1e6 + 9000 });
  sync(swarm, [helper('b')], { now: 1e6 + 18000 });
  assert.deepEqual([...swarm.all.keys()], ['crew:b'], 'a hidden page takes no steps, but the time is over');
  sync(swarm, [], { now: 1e6 + 99000 });
  assert.equal(swarm.all.size, 0);
});

test('without motion everybody sits at the desk, and is gone at once when it ends', () => {
  const swarm = new Swarm();
  sync(swarm, [helper('a')], { still: true });
  assert.ok(one(swarm).perch);
  sync(swarm, [helper('a', { helps: 'l2', step: { id: '1', mood: 'pass' } })], { still: true, found: { 'crew:a': 2 } });
  assert.equal(one(swarm).perch, spotsAt(plan.seats.l2)[one(swarm).spot]);
  assert.ok(!one(swarm).mood && !one(swarm).deliver);
  sync(swarm, [], { still: true });
  assert.equal(swarm.all.size, 0);
});

test('one whose lead has left goes to the hall, or to the next lead', () => {
  const swarm = new Swarm();
  sync(swarm, [helper('a'), helper('b')], { first: true });
  sync(swarm, [helper('a', { helps: undefined }), helper('b', { helps: 'l2' })]);
  run(swarm, 25);
  assert.equal(one(swarm).perch, null);
  assert.ok(one(swarm, 'crew:b').perch === null || spotsAt(plan.seats.l2).includes(one(swarm, 'crew:b').perch));
});

test('the count of a lead adds up its helpers, and its note stays on the desk', () => {
  const r = (id, helped, n) => ({ id, helped, state: 'done', findings: Array(n).fill({}) });
  assert.deepEqual([...countByLead([r('1', 'l1', 2), r('2', 'l1', 3), r('3', 'l2', 0), r('4', null, 4)])], [['l1', 5]]);
  const moved = r('5', 'l1', 2);
  moved.findings.push({ helped: 'l2' });
  assert.deepEqual([...countByLead([moved])], [['l1', 2], ['l2', 1]], 'what a lead got stays with it');
  assert.deepEqual(handedIn([{ ...r('1', 'l1', 2), state: 'failed' }]).get('1'), { found: 2, failed: true });
  assert.deepEqual([7, 99, 100].map(noteText), ['7', '99', '99+']);
  const desk = itemRect(plan.seats.l1);
  for (const n of [1, 42, 500]) { const box = noteAt(plan.seats.l1, n); assert.ok(box.x > desk.x + desk.w / 2 - 1 && box.x + box.w <= desk.x + desk.w && box.y + box.h <= desk.y + desk.h); }
});

test('a copied report says who wrote it and which lines do not exist', () => {
  const text = asText({ name: 'Looking', place: 'shop', say: 'Two things.', findings: [{ title: 'A', file: 'a.py', line: 3, exists: true, detail: 'x' }, { title: 'B', file: 'b.py', line: 9, exists: false, detail: 'y' }] });
  assert.match(text, /^Looking, in shop\. Written by a read-only helper/);
  assert.match(text, /1\. A\na\.py, line 3\nx/);
  assert.match(text, /b\.py, line 9\. Bullpen could not find that line/);
});

test('sixty chudlings take little of a frame', () => {
  const swarm = new Swarm(), all = Array.from({ length: 60 }, (_, i) => (i < 8 ? helper(i) : { ...helper(i), id: `claude-sub:${i}`, parent: 'l1', helps: undefined }));
  sync(swarm, all, { first: true });
  const began = performance.now();
  run(swarm, 20);
  const each = (performance.now() - began) / 400;
  assert.ok(each < 5, `${each} ms`);
});

test('one that does a job hammers, and still shows when it only reads', () => {
  const tool = (activity) => toolOf(helper('a', { doing: true, activity }));
  assert.deepEqual(['Editing total.js', 'Heading out', null, 'Reading a.py', 'Writing its report'].map(tool), ['hammer', 'hammer', 'hammer', 'book', 'pen']);
  assert.equal(toolOf(helper('a', { doing: true, activity: 'Editing total.js', stale: 5 })), null);
  assert.notEqual(toolOf(helper('a', { activity: 'Editing total.js' })), 'hammer');
});

const work = { commit: 'a', folder: 'x', files: ['a.py'], count: 1, added: 1, removed: 1 };
const handed = (id, helped, findings, more = {}) => ({ id, helped, helped_name: helped && `Name of ${helped}`, project: 'shop', place: 'shop', findings, ...more });

test('only finished jobs that were not given yet count, for whoever got them', () => {
  const reports = [handed('a', 'l1', [{ work }, { work: null }, { work, given: 5 }]), handed('b', 'l1', [{ work, helped: 'l2' }]), handed('c', null, [{ work }])];
  assert.deepEqual([...jobsByLead(reports)], [['l1', 1], ['l2', 1]]);
});

test('finished jobs are read first, then the pile of each agent, and nothing is listed twice or lost', () => {
  const reports = [handed('a', 'l2', []), handed('b', 'l1', [{}]), handed('c', 'l2', [{}]), handed('d', 'l1', [{ work }]), handed('e', null, [{}]), handed('f', 'l1', [{ work, given: 5 }])];
  const piles = grouped(reports);
  assert.deepEqual(piles.map((g) => [g.name, g.reports.map((r) => r.id).join('')]), [['Finished jobs', 'd'], ['Name of l2', 'ca'], ['Name of l1', 'bf'], ['shop', 'e']]);
});

test('the crate and the note on a desk never cover each other', () => {
  const seat = plan.seats.l1;
  for (const jobs of [1, 9, 12]) for (const found of [1, 18, 100]) {
    const crate = crateAt(seat, jobs), note = noteAt(seat, found);
    assert.ok(crate.x + crate.w < note.x, `${jobs} ${found}`);
  }
});

test('a job that was cut off is not counted as done', () => {
  const work = { files: ['a.js'], count: 1 }, r = (id, f) => ({ id, helped: 'l1', helped_name: 'One', place: 'shop', state: 'done', findings: [{ title: 'x', ...f }] });
  assert.deepEqual([...jobsByLead([r('crew:a', { work, cut: true }), r('crew:b', { work })])], [['l1', 1]]);
});
