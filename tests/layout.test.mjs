import assert from 'node:assert/strict';
import test from 'node:test';
import { DOOR_W, FOOTPRINT, findRoute, hallParts, hits, isFree, itemRect, personRect, planOffice } from '../src/bullpen/static/layout.js';

function dice(seed) {
  let s = seed;
  return (n) => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return Math.floor((s / 2 ** 32) * n);
  };
}

const lead = (id, kind = 'claude') => ({ id, kind, name: id, state: 'working' });
const subs = (parent, n, kind = 'claude') =>
  Array.from({ length: n }, (_, i) => ({ id: `${parent}/sub${i}`, kind, name: `sub ${i}`, state: 'working', parent }));
const team = (id, n, kind) => [lead(id, kind), ...subs(id, n, kind)];

function crowd(total, seed = 7) {
  const roll = dice(seed);
  const kinds = ['claude', 'claude', 'claude', 'claude', 'codex', 'opencode'];
  const out = [lead('main')];
  const services = ['ollama', 'comfyui', 'lmstudio', 'claude-desktop', 'copilot'].slice(0, Math.floor(total / 5));
  for (const kind of services) out.push(lead(`${kind}-1`, kind));
  for (let i = 0; out.length < total; i++) {
    const n = Math.min(total - out.length - 1, roll(3) ? roll(3) : roll(12));
    out.push(...team(`s${i}`, n, kinds[roll(kinds.length)]));
  }
  return out;
}

const seated = (workers) => workers.filter((w) => !w.parent);
const inside = (a, b) => a.x >= b.x && a.y >= b.y && a.x + a.w <= b.x + b.w && a.y + a.h <= b.y + b.h;

function apart(list, what) {
  for (let i = 0; i < list.length; i++) {
    for (let j = i + 1; j < list.length; j++) {
      assert.ok(!hits(list[i].r, list[j].r), `${what} overlap: ${list[i].id} and ${list[j].id}`);
    }
  }
}

function checkRoute(plan, from, to) {
  const path = findRoute(plan, from, to);
  assert.deepEqual(path[0], { x: from.x, y: from.y });
  assert.deepEqual(path.at(-1), { x: to.x, y: to.y });
  const items = Object.values(plan.seats).map(itemRect);
  for (let i = 1; i < path.length; i++) {
    const [a, b] = [path[i - 1], path[i]];
    assert.ok(a.x === b.x || a.y === b.y, 'routes run along the axes');
    const line = { x: Math.min(a.x, b.x) - 0.5, y: Math.min(a.y, b.y) - 0.5, w: Math.abs(a.x - b.x) + 1, h: Math.abs(a.y - b.y) + 1 };
    assert.ok(line.x >= -1 && line.y >= 0 && line.x + line.w <= plan.w && line.y + line.h <= plan.h, 'route leaves the building');
    for (const r of items) assert.ok(!hits(r, line), `route crosses furniture at ${JSON.stringify(line)}`);
    for (const r of plan.rooms) {
      const back = { x: r.x, y: r.y, w: r.w, h: r.wallH };
      const walls = [
        { x: r.x, y: r.y, w: 6, h: r.h },
        { x: r.x + r.w - 6, y: r.y, w: 6, h: r.h },
      ];
      const door = [r.door.x - DOOR_W / 2, r.door.x + DOOR_W / 2];
      const front = { x: r.x, y: r.y + r.h - 6, w: r.w, h: 6 };
      for (const [wall, open] of [[back, r.door.y === r.y], [front, r.door.y === r.y + r.h]]) {
        if (open) walls.push({ ...wall, w: door[0] - r.x }, { ...wall, x: door[1], w: r.x + r.w - door[1] });
        else walls.push(wall);
      }
      for (const w of walls) assert.ok(!hits(w, line), `route crosses a wall of ${r.id}`);
    }
  }
  return path;
}

// The gate, the blackboard, the manager's patch and the floor where subagents roam, all in the open hall.
function checkHall(plan) {
  const { board, manager, memorizer, council, nest, yard, wallH } = plan.hall, [corridor, lobby] = plan.corridors;
  assert.ok(manager.w >= 100 && manager.h >= 60, 'the manager needs 100 by 60');
  assert.ok(memorizer.w >= 92 && memorizer.h >= 60 && inside(memorizer, { x: lobby.x, y: wallH, w: lobby.w, h: lobby.h - wallH }), 'the Memorizer needs its floor');
  assert.ok(council.w >= 172 && council.h >= 74 && inside(council, { x: lobby.x, y: wallH, w: lobby.w, h: corridor.y + corridor.h - wallH }), 'the council chamber needs its floor');
  assert.ok(yard.w >= 360 && yard.h >= 80, `the yard is ${yard.w}x${yard.h}`);
  assert.ok(inside(board, { ...lobby, h: wallH }), 'the blackboard hangs on the wall');
  assert.ok(inside(manager, { x: lobby.x, y: wallH, w: lobby.w, h: lobby.h - wallH }));
  assert.ok(manager.x - board.x - board.w >= 0 && manager.x - board.x - board.w <= 20, 'the manager stands beside the blackboard');
  assert.ok(inside(yard, { x: 0, y: wallH, w: lobby.w, h: corridor.y + corridor.h - wallH }));
  apart([['board', board], ['manager', manager], ['memorizer', memorizer], ['council', council], ['yard', yard], ['nest', { x: nest.x - 46, y: nest.y - 43, w: 92, h: 44 }]].map(([id, r]) => ({ id, r })), 'hall parts');
  for (const part of [manager, memorizer, council, yard, ...hallParts(plan)]) assert.ok(!isFree(plan, { x: part.x + 2, y: part.y + 2, w: part.w - 4, h: part.h - 4 }));
  for (const l of plan.lanes) for (const part of [manager, memorizer, council]) assert.ok(!hits(part, { x: l.x1 - 5, y: l.y1 - 5, w: l.x2 - l.x1 + 10, h: l.y2 - l.y1 + 10 }), 'people walk through the manager, the Memorizer or the council');
}

function check(plan, workers, { aspect = [1.1, 2.4], routes = true } = {}) {
  assert.deepEqual(Object.keys(plan.seats).sort(), seated(workers).map((w) => w.id).sort());
  const ratio = plan.w / plan.h;
  assert.ok(ratio >= aspect[0] && ratio <= aspect[1], `aspect ${ratio.toFixed(2)} for ${workers.length}`);
  apart([...plan.rooms, ...plan.corridors].map((r, i) => ({ id: r.id || `corridor${i}`, r })), 'rooms');
  const whole = { x: 0, y: 0, w: plan.w, h: plan.h };
  for (const r of [...plan.rooms, ...plan.corridors]) assert.ok(inside(r, whole));
  assert.equal([...plan.rooms, ...plan.corridors].reduce((a, r) => a + r.w * r.h, 0), plan.w * plan.h, 'no dead space');

  const seats = Object.entries(plan.seats);
  apart(seats.map(([id, s]) => ({ id, r: itemRect(s) })), 'furniture');
  apart(seats.map(([id, s]) => ({ id, r: personRect(s) })), 'people');
  apart(seats.map(([id, s]) => ({ id, r: s.label })), 'labels');
  const rooms = Object.fromEntries(plan.rooms.map((r) => [r.id, r]));
  for (const [id, s] of seats) {
    for (const v of [s.x, s.y, s.itemX, s.itemY, s.label.x, s.label.y, s.label.w]) assert.ok(Number.isInteger(v), `${id} off the pixel grid`);
    const room = rooms[s.room];
    const floor = { x: room.x + 8, y: room.y + room.wallH, w: room.w - 16, h: room.h - room.wallH - 8 };
    for (const r of [itemRect(s), personRect(s), s.label]) assert.ok(inside(r, floor), `${id} is outside its room`);
    for (const [other, o] of seats) {
      if (other === id) continue;
      assert.ok(!hits(s.label, itemRect(o)), `label of ${id} covers furniture of ${other}`);
      assert.ok(!hits(s.label, personRect(o)), `label of ${id} covers ${other}`);
      assert.ok(!hits(personRect(s), itemRect(o)), `${id} sits in the furniture of ${other}`);
    }
    assert.ok(!hits(s.label, itemRect(s)) && !hits(s.label, personRect(s)));
  }
  checkHall(plan);
  if (routes) {
    for (const [, s] of seats) checkRoute(plan, plan.entrance, s);
    for (const [, s] of seats) checkRoute(plan, { x: plan.hall.nest.x, y: plan.hall.nest.y + 6 }, s);
  }
}

for (const n of [1, 5, 20, 60]) {
  test(`${n} workers`, () => {
    for (let seed = 1; seed <= 12; seed++) {
      const workers = crowd(n, seed);
      check(planOffice(workers), workers);
    }
  });
}

test('every size from 1 to 60 solo sessions keeps its shape', () => {
  for (let n = 1; n <= 60; n++) {
    const workers = Array.from({ length: n }, (_, i) => lead(`solo${i}`));
    check(planOffice(workers), workers, { routes: n % 7 === 0 });
  }
});

test('subagents take no seat, however many there are', () => {
  const plan = planOffice([lead('boss'), lead('other'), lead('third', 'codex')]);
  for (let n = 1; n <= 25; n++) {
    const workers = [...team('boss', n), lead('other'), lead('third', 'codex')];
    assert.deepEqual(planOffice(workers), plan);
    assert.equal(planOffice(workers, plan), plan);
  }
});

test('a subagent alone opens no department', () => {
  const workers = [lead('a'), ...subs('gone', 7, 'codex')], plan = planOffice(workers);
  check(plan, workers);
  assert.deepEqual(plan.rooms.map((r) => r.id), ['claude']);
});

test('nobody loses a seat when the middle of a nested team leaves and the rest grows', () => {
  const nested = { ...lead('deep'), parent: 'boss/sub0' };
  const before = [...team('boss', 2, 'codex'), nested, lead('main')];
  const plan = planOffice(before);
  check(plan, before);
  const after = [lead('boss', 'codex'), { ...nested, parent: 'boss' }, ...subs('boss', 9, 'codex').slice(1), lead('main'), lead('new', 'codex')];
  const next = planOffice(after, plan);
  check(next, after);
  assert.deepEqual(next.seats.boss, plan.seats.boss);
});

test('people are drawn large enough in a full HD window', () => {
  const services = ['ollama', 'comfyui', 'claude-desktop', 'cursor'].map((kind) => lead(kind, kind));
  const scale = (plan) => Math.min(1580 / plan.w, 940 / plan.h);
  const office = (solo, helpers) => [...services, lead('x', 'codex'), ...Array.from({ length: solo }, (_, i) => lead(`s${i}`)), ...subs('s0', helpers)];
  assert.ok(scale(planOffice(office(9, 6))) >= 1.35, `20 workers at ${scale(planOffice(office(9, 6)))}`);
  assert.ok(scale(planOffice(office(40, 0))) >= 0.95, `45 workers at ${scale(planOffice(office(40, 0)))}`);
});

test('a room for one service stays small', () => {
  const services = ['ollama', 'comfyui', 'cursor'].map((kind) => lead(kind, kind));
  const plan = planOffice([...services, ...Array.from({ length: 6 }, (_, i) => lead(`s${i}`))]);
  for (const r of plan.rooms) if (r.id !== 'claude') assert.ok(r.w <= 260, `${r.id} is ${r.w} wide`);
});

test('departments exist only when staffed, except Claude Code', () => {
  const ids = (workers) => planOffice(workers).rooms.map((r) => r.id).sort();
  assert.deepEqual(ids([]), ['claude']);
  assert.deepEqual(ids([lead('o', 'ollama')]), ['claude', 'models']);
  assert.deepEqual(ids([lead('a'), lead('b', 'gemini'), lead('c', 'comfyui')]), ['apps', 'claude', 'images']);
  check(planOffice([]), []);
  check(planOffice([lead('o', 'ollama')]), [lead('o', 'ollama')]);
});

test('services stand at machines, everyone else has a desk', () => {
  const plan = planOffice([lead('a'), lead('o', 'ollama'), lead('l', 'lmstudio'), lead('c', 'comfyui')]);
  assert.deepEqual(['a', 'o', 'l', 'c'].map((id) => plan.seats[id].item), ['desk', 'server-rack', 'gpu-tower', 'easel']);
});

test('bad input is refused', () => {
  assert.throws(() => planOffice([lead('a', 'nonsense')]), /no department/);
  assert.throws(() => planOffice([lead('a'), lead('a')]), /share an id/);
});

test('the same people in any order give the same plan', () => {
  const workers = crowd(30);
  const plan = planOffice(workers);
  assert.deepEqual(planOffice([...workers].reverse()), plan);
  assert.equal(planOffice([...workers].reverse(), plan), plan);
});

test('one arrival or departure moves nobody', () => {
  let grown = 0;
  for (let seed = 1; seed <= 30; seed++) {
    const workers = crowd(8 + seed, seed);
    const plan = planOffice(workers);
    const arrivals = [[lead('new')], team('new', 4), subs('main', 3), [lead('new', 'cursor')]];
    for (const extra of arrivals) {
      const after = [...workers, ...extra];
      const next = planOffice(after, plan);
      check(next, after, { aspect: [1, 2.7], routes: seed % 5 === 0 });
      for (const w of seated(workers)) assert.deepEqual(next.seats[w.id], plan.seats[w.id], `${w.id} moved, seed ${seed}`);
      if (next.w > plan.w || next.h > plan.h) grown++;
    }
    for (const gone of workers.filter((w) => w.kind === 'claude')) {
      const after = workers.filter((w) => w !== gone);
      const next = planOffice(after, plan);
      for (const w of seated(after)) assert.deepEqual(next.seats[w.id], plan.seats[w.id]);
    }
  }
  assert.ok(grown > 0, 'some arrivals should have needed a bigger building');
});

test('a long day of arrivals and departures: seats hold, re-planning is rare', () => {
  let steps = 0;
  let reshuffles = 0;
  for (let seed = 1; seed <= 8; seed++) {
    const roll = dice(seed * 97);
    const kinds = ['claude', 'claude', 'claude', 'codex', 'opencode', 'ollama', 'comfyui', 'cursor'];
    let staff = crowd(10, seed);
    let plan = planOffice(staff);
    for (let i = 0; i < 80; i++) {
      const before = staff;
      const leads = staff.filter((w) => !w.parent);
      const move = roll(5);
      if (move === 0) staff = [...staff, ...team(`n${i}`, roll(4), kinds[roll(kinds.length)])];
      else if (move === 1 && leads.length) {
        const host = leads[roll(leads.length)];
        staff = [...staff, ...subs(host.id, 1 + roll(6), host.kind).map((s) => ({ ...s, id: `${s.id}-${i}` }))];
      } else if (staff.length > 4) {
        const goes = staff[roll(staff.length)];
        staff = staff.filter((w) => w !== goes && (move === 2 || w.parent !== goes.id));
      }
      if (staff.length > 60) staff = staff.slice(20);
      const next = planOffice(staff, plan);
      check(next, staff, { aspect: [1, 2.7], routes: i % 16 === 0 });
      const kept = seated(before).filter((w) => staff.includes(w));
      steps++;
      if (kept.some((w) => next.seats[w.id].x !== plan.seats[w.id].x || next.seats[w.id].y !== plan.seats[w.id].y)) reshuffles++;
      plan = next;
    }
  }
  assert.ok(reshuffles / steps < 0.06, `${reshuffles} of ${steps} steps moved people`);
});

test('routes start anywhere, even where a change of plan left someone', () => {
  const workers = crowd(25);
  const plan = planOffice(workers);
  const seat = plan.seats.main;
  for (let x = 0; x < plan.w; x += 37) {
    for (let y = 0; y < plan.h; y += 41) {
      const path = findRoute(plan, { x, y }, seat);
      assert.deepEqual(path.at(-1), { x: seat.x, y: seat.y });
    }
  }
  assert.equal(findRoute(plan, seat, seat).length, 1);
  checkRoute(plan, seat, plan.entrance);
});

test('isFree guards seats, labels, doors and lanes', () => {
  const plan = planOffice(crowd(25));
  for (const s of Object.values(plan.seats)) {
    assert.ok(!isFree(plan, itemRect(s)) && !isFree(plan, s.label) && !isFree(plan, { x: s.x, y: s.y - 4, w: 2, h: 2 }));
  }
  for (const r of plan.rooms) assert.ok(!isFree(plan, { x: r.door.x - 2, y: r.door.y - 2, w: 4, h: 4 }));
});

test('planning and routing are quick', () => {
  const workers = crowd(60);
  const start = performance.now();
  const plan = planOffice(workers);
  const planned = performance.now();
  for (const s of Object.values(plan.seats)) findRoute(plan, plan.entrance, s);
  const routed = performance.now();
  assert.ok(planned - start < 1000 && routed - planned < 1000, `${planned - start} ms, ${routed - planned} ms`);
});

test('furniture art fits the space kept for it', async () => {
  const { ITEMS } = await import('../src/bullpen/static/furniture.js');
  for (const [name, room] of Object.entries(FOOTPRINT)) {
    assert.ok(ITEMS[name].w <= room.w && ITEMS[name].h <= room.h, `${name} is ${ITEMS[name].w}x${ITEMS[name].h}, space is ${room.w}x${room.h}`);
  }
});

const drawnAt = (plan) => Math.min(1600 / plan.w, 1000 / plan.h);

// Where someone sits in their room. A whole room that shifts takes its people along.
function spot(plan, id) {
  const seat = plan.seats[id], room = plan.rooms.find((r) => r.id === seat.room);
  return [seat.room, seat.x - room.anchor.x, seat.y - room.anchor.y].join();
}

test('a small department that fills up one by one disturbs no other department', () => {
  const kinds = { models: ['ollama', 'lmstudio'], images: ['comfyui'], codex: ['codex'], opencode: ['opencode'], apps: ['cursor', 'gemini'] };
  for (const total of [10, 25, 40]) {
    for (const [room, choice] of Object.entries(kinds)) {
      let staff = crowd(total, total), plan = planOffice(staff);
      for (let i = 0; i < 5; i++) {
        const after = [...staff, lead(`extra${i}`, choice[i % choice.length])], next = planOffice(after, plan);
        check(next, after, { aspect: [1, 2.7], routes: false });
        for (const w of seated(staff)) if (plan.seats[w.id].room !== room) assert.equal(spot(next, w.id), spot(plan, w.id), `${w.id} moved for ${choice} ${i} in an office of ${total}`);
        staff = after;
        plan = next;
      }
    }
  }
});

test('an office that people have left is tidied when asked, and not before', () => {
  const all = crowd(45, 7), few = all.slice(0, 3), full = planOffice(all);
  const waiting = planOffice(few, full);
  assert.ok(waiting.untidy);
  for (const w of seated(few)) assert.equal(spot(waiting, w.id), spot(full, w.id));
  assert.equal(planOffice(few, waiting), waiting);
  const tidied = planOffice(few, waiting, { tidy: true }), fresh = planOffice(few);
  assert.deepEqual([tidied.w, tidied.h, tidied.untidy], [fresh.w, fresh.h, false]);
  assert.equal(planOffice(few, tidied, { tidy: true }), tidied);
});

test('whenever it is tidied, nobody is drawn much smaller than in a fresh building', () => {
  let tidied = 0;
  for (let seed = 1; seed <= 6; seed++) {
    const roll = dice(seed * 31);
    let staff = crowd(30, seed), plan = planOffice(staff);
    for (let i = 0; i < 100; i++) {
      if (roll(3) && staff.length > 3) { const goes = staff[roll(staff.length)]; staff = staff.filter((w) => w !== goes && w.parent !== goes.id); }
      else staff = [...staff, ...team(`n${i}`, roll(4), ['claude', 'codex', 'opencode', 'ollama', 'cursor'][roll(5)])];
      const left = Object.keys(plan.seats).some((id) => !staff.some((w) => w.id === id));
      plan = planOffice(staff, plan, { tidy: true });
      check(plan, staff, { aspect: [1, 2.7], routes: i % 10 === 0 });
      if (!left) continue;
      const ratio = drawnAt(plan) / drawnAt(planOffice(staff));
      assert.ok(ratio >= 0.74, `drawn at ${ratio.toFixed(2)} of the size a fresh building would give, seed ${seed}, step ${i}`);
      tidied++;
    }
  }
  assert.ok(tidied > 100);
});
