import assert from 'node:assert/strict';
import { test } from 'node:test';
import { MOST_SEATS, headOf, mouthOf, seating } from '../src/bullpen/static/council-art.js';
import { firsts, gist, keepLost, latest, outfit, progress, readCouncils, usual, wrap, wrongCouncils } from '../src/bullpen/static/council-words.js';
import { spans } from '../src/bullpen/static/prose.js';

const member = (id, more = {}) => ({ id, name: id.toUpperCase(), kind: 'claude', state: 'answering', answer: null, error: null, rank: null, ...more });
const council = (more = {}) => ({ id: 'c', question: 'Q', project: null, state: 'answering', members: [member('a'), member('b'), member('c')], judgements: [], verdict: null, agreed: [], disagreed: [], cost_usd: null, minutes: 0, saved: null, at: 5, ...more });
const said = (councils) => ({ available: [{ id: 'a', name: 'A', kind: 'codex' }], councils, limits: { words: 10 } });

test('everybody at the table has a seat of their own, inside the chamber', () => {
  for (let n = 0; n <= MOST_SEATS + 2; n++) {
    const { seats, taken } = seating(n);
    assert.equal(taken.length, Math.min(n, MOST_SEATS));
    assert.equal(new Set(taken).size, taken.length);
    assert.ok(seats.length >= 5 && taken.every((i) => seats[i]));
    for (const s of seats) assert.ok(Math.abs(s.dx) + 20 <= 86 && s.foot > 20 && s.foot < 74, `${n}: ${JSON.stringify(s)}`);
    const row = seats.filter((s) => s.dir === 's').map((s) => s.dx);
    row.slice(1).forEach((dx, i) => assert.ok(dx - row[i] >= 25, `${n} sit too close`));
  }
});

test('a crown and a bubble sit above the head of their member', () => {
  const at = { x: 100, y: 200, w: 172, h: 74 }, members = [{ kind: 'codex' }, { kind: 'claude' }], tip = mouthOf(at, members, 0, false);
  assert.equal(tip.x, 100 + 86 - 34);
  assert.ok(tip.y < 200 + 28 - headOf('codex'));
  assert.ok(mouthOf(at, members, 0, true).y < tip.y);
});

test('what the server sends is checked before it is drawn', () => {
  assert.equal(wrongCouncils(said([council()])), '');
  assert.match(wrongCouncils(null), /no council/);
  assert.match(wrongCouncils({ available: [{ id: 'a', name: 'A', kind: 'robot' }], councils: [], limits: {} }), /members/);
  assert.match(wrongCouncils(said([council({ state: 'dancing' })])), /councils/);
  assert.match(wrongCouncils(said([council({ judgements: null })])), /councils/);
  assert.match(wrongCouncils({ ...said([]), limits: null }), /limits/);
});

test('progress counts only what has come in', () => {
  const half = [member('a', { answer: 'x' }), member('b', { error: 'over its limit', state: 'failed' }), member('c')];
  assert.equal(progress(council()), 'They are thinking');
  assert.equal(progress(council({ members: half })), '1 of 3 have answered, 1 dropped out');
  assert.equal(progress(council({ members: half, state: 'judging' })), 'Voting, 0 of 1 votes are in');
  assert.equal(progress(council({ state: 'done' })), 'Over, without a verdict');
  assert.equal(progress(council({ state: 'done', verdict: 'Yes' })), 'The verdict is in');
});

test('votes, and which council is at the table', () => {
  const votes = firsts(council({ judgements: [{ by: 'a', order: ['b', 'c'] }, { by: 'c', order: ['b', 'a'] }, { by: 'b', order: [] }] }));
  assert.deepEqual([...votes], [['b', 2]]);
  const old = council({ id: 'old', state: 'done', at: 1 }), fresh = council({ id: 'new', state: 'failed', at: 9 }), live = council({ id: 'live', at: 3 });
  assert.equal(latest([fresh, old]).id, 'new');
  assert.equal(latest([live, fresh, old]).id, 'live');
  assert.equal(latest([]), undefined);
});

test('bubbles hold the start of an answer, as plain words in few lines', () => {
  assert.equal(gist('## Keep **both**.\n\n- `one`\n- two'), 'Keep both. one two');
  assert.equal(gist('```js\nx()\n```\nDone'), 'Done');
  const cut = gist('word '.repeat(60));
  assert.ok(cut.length <= 111 && cut.endsWith('word…'));
  const wide = (s) => s.length, rows = wrap('one two three four five six', 9, wide, 2);
  assert.equal(rows[0], 'one two');
  assert.ok(rows.every((r) => r.length <= 9) && rows[1].endsWith('…'));
  assert.deepEqual(wrap('one two', 9, wide, 3), ['one two']);
  assert.ok(wrap('x'.repeat(50), 9, wide, 3).every((r) => r.length <= 9));
});

test('a bubble never says something else than the answer', () => {
  for (const same of ['-40 is right', '> 100 users', '2**10 is 1024 and 3**2 is 9', 'Set __init__ first', '- 40 degrees']) assert.equal(gist(same), same);
  assert.equal(gist('```js\nx()\n```'), 'x()');
  assert.equal(gist('```\n```'), '``` ```');
  assert.equal(gist('---\n# Title\n* one'), 'Title one');
});

test('two stars are bold around words and a power between numbers', () => {
  const plain = (text) => spans(text).map(([kind, bit]) => (kind ? `<${kind}>${bit}</>` : bit)).join('');
  for (const same of ['Use 2**10 and 3**2 together.', 'f(**a) and g(**b)', 'a ** b and c ** d', 'x**2, y**2', '****']) assert.equal(plain(same), same);
  assert.equal(plain('**Fix 3 tests.** Then `2**10` and (**go**).'), '<strong>Fix 3 tests.</> Then <code>2**10</> and (<strong>go</>).');
  assert.equal(plain('**a** **b**'), '<strong>a</> <strong>b</>');
});

test('a council that ended stays readable after a restart, but its folder is not offered', () => {
  const over = council({ state: 'done', verdict: 'Yes', saved: true }), next = { ...said([]), saved: [] };
  assert.deepEqual(keepLost([over], next, 9).councils, [{ ...over, saved: false }]);
  assert.equal(keepLost([over], { ...next, saved: [{ id: 'c' }] }, 9).councils[0].saved, true);
  assert.deepEqual(keepLost([over], { ...next, councils: [over] }, 9).councils, [over]);
  assert.equal(keepLost(Array.from({ length: 20 }, (_, i) => council({ id: `${i}` })), next, 9).councils.length, 5);
});

test('whoever is ticked at first', () => {
  const who = (id, kind, more) => ({ id, kind, name: id, ...more });
  assert.deepEqual(usual([who('a', 'claude', { default: true }), who('b', 'claude'), who('c', 'claude')]), ['a', 'b']);
  assert.deepEqual(usual([who('a', 'claude'), who('b', 'claude'), who('c', 'codex'), who('d', 'opencode')]), ['a', 'c', 'd']);
  assert.deepEqual(usual([who('a', 'claude'), who('c', 'codex'), who('d', 'opencode')], true), ['a', 'c']);
  assert.deepEqual(usual([]), []);
});

test('only a winner wears a crown', () => {
  for (let i = 0; i < 300; i++) assert.notEqual(outfit(`member${i}`).look.hat, 'crown');
});

test('the figures of council.py become a council of the page', () => {
  const seat = (id, letter, verdict) => ({ id, kind: 'claude', name: id, letter, state: 'answered', doing: null, answer: 'x', partial: null, error: null, verdict });
  const raw = {
    now: {
      id: 'n', question: 'Q', project: null, state: 'running', stage: 'chair', started: 60e3, ended: 180e3, cost_usd: 0.1, saved: false, final: null, notes: ['One note.'], chair: { name: 'Chair', state: 'writing', error: null },
      members: [seat('one', 'B', { state: 'judged', ranking: ['A', 'C'], notes: [{ letter: 'A', good: 'g', bad: 'b' }] }), seat('two', 'A', { state: 'failed', error: 'Too slow.' }), seat('three', 'C', null)],
      ranking: [{ id: 'two', letter: 'A', place: 1, points: 100, judges: 1 }, { id: 'three', letter: 'C', place: 2, points: 0, judges: 1 }],
    },
    looking: false, members: [{ id: 'one', kind: 'claude', name: 'one', uses: 'your plan', default: true, with_project: false, up_to_usd: 0.75 }], missing: [], chair: null,
    limits: { least: 2, most: 6, most_local: 2, question: 4000, minutes: 13 }, projects: [], saved: [],
  };
  const data = readCouncils(raw), [c] = data.councils;
  assert.equal(wrongCouncils(data), '');
  assert.deepEqual([c.state, c.minutes, c.members.map((m) => m.rank)], ['writing', 2, [null, 1, 2]]);
  assert.deepEqual(c.judgements.map((j) => [j.by, j.order, j.why]), [['one', ['two', 'three'], 'g']]);
  assert.deepEqual(c.notes, ['One note.', 'two did not vote. Too slow.']);
  assert.deepEqual([data.limits.letters, data.available[0].note, data.available[0].upTo], [4000, 'your plan', 0.75]);
  const over = readCouncils({ ...raw, now: { ...raw.now, state: 'partly', stage: null } }).councils[0];
  assert.equal(progress(over), 'Over, without a verdict');
  assert.deepEqual(readCouncils({ ...raw, now: null }).councils, []);
});
