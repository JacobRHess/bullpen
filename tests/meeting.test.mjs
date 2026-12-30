import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { SPOT, gist, placeAt, wrap } from '../src/bullpen/static/meeting-art.js';
import { MeetingSpot, inMeeting, isOn, needsYou, personWords, speaker, stageWords } from '../src/bullpen/static/meeting.js';

const read = (path) => readFileSync(new URL(`../src/bullpen/${path}`, import.meta.url), 'utf8');
const person = (id, more = {}) => ({ id, name: id, here: true, asked: false, note: '', said: [], ...more });
const said = (round, text, at) => ({ round, text, at });
const meeting = (stage, people, more = {}) => ({ id: 'm', topic: 'Tea?', rounds: 2, round: 0, stage, line: '', starts_in: 0, people, left: [], summary: null, error: '', ...more });
const spot = { x: 128, y: 200 }, mono = (words) => words.length;

test('everybody stands at the table, apart from each other and facing it', () => {
  for (let many = 2; many <= 5; many++) {
    const all = Array.from({ length: many }, (_, i) => placeAt(spot, i, many));
    for (const [i, a] of all.entries()) {
      assert.ok(Math.abs(a.x - spot.x) <= SPOT.w / 2 && Math.abs(a.y - spot.y) <= SPOT.h / 2);
      assert.equal(a.dir, a.x < spot.x - 25 ? 'e' : a.x > spot.x + 25 ? 'w' : a.y < spot.y ? 's' : 'n');
      for (const b of all.slice(i + 1)) assert.ok(Math.abs(a.x - b.x) >= 18, `${many}: ${JSON.stringify([a, b])}`);
    }
  }
});

test('a bubble holds the first sentence, or whole words and an ellipsis', () => {
  assert.equal(gist('Load the text first, then the rest.  The pictures\ncan wait.'), 'Load the text first, then the rest.');
  assert.equal(gist('**Tea** `now`'), 'Tea now');
  const long = gist('word '.repeat(60));
  assert.ok(long.length <= 111 && long.endsWith('word…'));
  assert.ok(gist('x'.repeat(500)).length <= 111);
});

test('a bubble never gets wider or taller than it may, whatever an agent writes', () => {
  for (const words of ['one two three four five six seven eight nine ten', 'x'.repeat(200), 'a '.repeat(90).trim(), 'short', `ok ${'y'.repeat(60)} ok`]) {
    const lines = wrap(words, 12, mono);
    assert.ok(lines.length <= 3 && lines.every((l) => l.length <= 12 && l.length), JSON.stringify(lines));
    if (lines.join('').replace(/\s/g, '') !== words.replace(/\s/g, '')) assert.ok(lines.at(-1).endsWith('…'));
  }
});

test('the newest words are up first, then the round takes turns', () => {
  const m = meeting('asking', [person('a', { said: [said(0, 'A', 1000), said(1, 'A again', 60_000)] }), person('b', { said: [said(0, 'B', 2000), said(1, 'B again', 70_000)] })], { round: 1 });
  assert.equal(speaker(m, 70_100).text, 'B again');
  assert.equal(speaker(m, 75_100).text, 'A again');
  assert.equal(speaker(m, 80_100).text, 'B again');
  assert.equal(speaker(m, 69_000).text, 'B again');
  assert.equal(speaker(meeting('asking', [person('a')]), 0), null);
});

test('the panel says how far the meeting is and what became of each', () => {
  const people = [person('a', { said: [said(0, 'A', 1)] }), person('b', { asked: true }), person('c', { here: false, note: 'This session has closed.' })], m = meeting('asking', people);
  assert.equal(stageWords(m), 'First answers: 1 of 2 in');
  assert.deepEqual(people.map((p) => personWords(p, m).words), ['Said one thing', 'Thinking', 'This session has closed.']);
  assert.equal(stageWords(meeting('gathering', people, { starts_in: 1 })), 'Starts in 1 second');
  assert.throws(() => stageWords(meeting('singing', people)));
  assert.equal(personWords(people[1], meeting('stopped', people)).words, 'Did not answer');
});

test('page and server agree on the limits and on when a meeting is going on', () => {
  const server = read('manager/meeting.py'), page = read('static/meeting.js');
  for (const name of ['FEWEST', 'MOST', 'MAX_TOPIC']) assert.equal(page.match(new RegExp(`\\b${name} = (\\d+)`))[1], server.match(new RegExp(`^${name} = (\\d+)`, 'm'))[1], name);
  const active = [...server.match(/^ACTIVE = [({](.*)[)}]/m)[1].matchAll(/"(\w+)"/g)].map((m) => m[1]);
  assert.deepEqual(['gathering', 'asking', 'summing', 'done', 'stopped', 'failed'].filter((stage) => isOn({ stage })).sort(), active.sort());
  assert.equal(isOn(undefined), false);
});

test('what agents say never becomes HTML', () => {
  assert.doesNotMatch(read('static/meeting.js') + read('static/meeting-art.js'), /innerHTML|insertAdjacentHTML|outerHTML|document\.write|\beval\b/);
});

test('who needs the user is named before anything else, and only while the meeting waits for it', () => {
  const m = meeting('asking', [person('a', { asked: true }), person('b'), person('c', { here: false })]), workers = ['a', 'b', 'c'].map((id) => ({ id, state: id === 'b' ? 'idle' : 'waiting' }));
  assert.deepEqual(needsYou(m, workers), ['a']);
  assert.deepEqual(needsYou({ ...m, stage: 'summing' }, workers), []);
});

test('somebody whose message was held back is not said to have it', () => {
  const p = person('a', { note: 'It was not sent.' });
  assert.equal(personWords(p, meeting('stopped', [p])).words, 'It was not sent.');
});

test('another try at the summary says what it uses, next to its button', () => {
  const page = read('static/meeting.js');
  assert.match(page, /uses one more short Claude call/);
  assert.match(page, /panel\.cost\.hidden = panel\.retry\.hidden/);
});

test('somebody at the table who needs the user is marked, and no speech bubble covers the mark', () => {
  const spot = Object.create(MeetingSpot.prototype), workers = [{ id: 'a', state: 'idle' }, { id: 'b', state: 'waiting' }, { id: 'c', state: 'waiting' }];
  let spoke = 0;
  const speak = () => spot.speak({ fillRect() {}, fillText() {} }, { pen: { size() { spoke++; }, measure: mono }, head: () => ({ x: 100, y: 200 }), toScreen: (p) => p, s: 1, size: 10, bounds: { w: 500 } });
  Object.assign(spot, { workers: () => workers, hall: () => ({ council: { x: 260 }, yard: { y: 100 } }), asked: new Set(), strip: { draw() {} } });
  spot.sync(meeting('asking', [person('a', { said: [said(0, 'Tea.', 1)] }), person('b', { asked: true })]));
  assert.deepEqual(spot.waiting, ['b']);
  speak();
  assert.equal(spoke, 0);
  workers[1].state = 'working';
  speak();
  assert.deepEqual([spot.waiting, spoke], [[], 1]);
});

test('on a phone the line about the meeting stands below the office and not on it', () => {
  assert.match(read('static/meeting.js'), /hang\(this\.node, \(\) => document\.querySelector\('main'\)\)/);
  assert.match(read('static/strips.js'), /phone\.matches\) document\.querySelector\('aside'\)\.prepend/);
  assert.match(read('static/style.css').split('@media (max-width: 800px)')[1], /#meeting-strip \{ position: static;/);
});

test('what an agent said in a meeting is shown without its Markdown signs', () => {
  assert.match(read('static/meeting.js'), /pieces\(visible\(s\.text\)\)/);
});

test('only those who sit in a meeting that goes on are in it', () => {
  const people = [person('a'), person('b', { here: false })];
  assert.deepEqual(['a', 'b', 'c'].map((id) => inMeeting(id, meeting('asking', people))), [true, false, false]);
  assert.equal(inMeeting('a', meeting('done', people)), false);
  assert.equal(inMeeting('a', null), false);
});
