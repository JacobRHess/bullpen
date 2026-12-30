import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import { DEPARTMENTS } from '../src/bullpen/static/palette.js';
import { planOffice } from '../src/bullpen/static/layout.js';
import { describe, isOver, tally } from '../src/bullpen/static/manager.js';
import { headline } from '../src/bullpen/static/reports.js';
import { readCouncils, wrongCouncils } from '../src/bullpen/static/council-words.js';

const sources = ['staff.js', 'desk.js'].map((name) => readFileSync(new URL(`../demo/${name}`, import.meta.url), 'utf8'));

function openDemo() {
  let now = Date.UTC(2026, 0, 5, 9);
  const world = vm.createContext({ Response, URLSearchParams, Date: class extends Date { static now() { return now; } }, fetch: () => { throw new Error('the demo must not use the network'); } });
  for (const source of sources) vm.runInContext(source, world);
  const ask = async (url, options) => { const r = await world.fetch(url, options); if (!r.ok && options) return { status: r.status, body: await r.text() }; return { status: r.status, body: await r.json() }; };
  return { ask, wait: (seconds) => { now += seconds * 1000; }, now: () => now };
}

test('four minutes of the demo show every department and signal, with people coming and going', async () => {
  const demo = openDemo(), kinds = Object.values(DEPARTMENTS).flatMap((d) => d.kinds);
  const states = new Set(), rooms = new Set(), sizes = new Set();
  let plan, sleepers = 0;
  for (let t = 0; t < 240; t += 2, demo.wait(2)) {
    const { workers } = (await demo.ask('api/state')).body, ids = new Set(workers.map((w) => w.id));
    assert.equal(ids.size, workers.length);
    for (const w of workers) {
      assert.ok(kinds.includes(w.kind));
      assert.ok(!w.parent || ids.has(w.parent));
      assert.ok(!w.since || w.since <= demo.now());
      states.add(w.state);
      if (w.state === 'idle' && demo.now() - w.since > 86400e3) sleepers++;
    }
    plan = planOffice(workers, plan);
    plan.rooms.forEach((r) => rooms.add(r.id));
    sizes.add(workers.length);
  }
  assert.deepEqual([...states].sort(), ['idle', 'open', 'waiting', 'working']);
  assert.deepEqual([...rooms].sort(), Object.keys(DEPARTMENTS).sort());
  assert.ok(sleepers && Math.max(...sizes) >= 30 && Math.min(...sizes) < 25, `${[...sizes]}`);
});

test('a brain only grows while its owner works, and matches the office', async () => {
  const demo = openDemo();
  let before = [], failures = 0, spoken = 0;
  for (let t = 0; t < 110; t += 2, demo.wait(2)) {
    const { steps } = (await demo.ask('api/brain?id=claude:flaky')).body;
    const w = (await demo.ask('api/state')).body.workers.find((x) => x.id === 'claude:flaky');
    assert.deepEqual(steps.slice(0, before.length), before);
    before = steps.filter((s) => !s.running);
    assert.ok(steps.every((s, i) => !i || s.at >= steps[i - 1].at));
    assert.ok(steps.every((s) => Date.parse(s.at) <= demo.now()));
    if (w.state === 'waiting') assert.ok(steps.at(-1).running);
    if (w.state === 'idle') assert.ok(steps.every((s) => !s.running));
    failures += steps.filter((s) => s.failed).length;
    spoken += steps.filter((s) => s.kind === 'thought' && s.text).length;
  }
  assert.ok(failures && spoken);
  assert.equal((await demo.ask('api/brain?id=copilot')).body.steps, null);
  assert.equal((await demo.ask('api/brain?id=nobody')).status, 404);
});

test('the demo pretends to memorize someone idle, and refuses the busy', async () => {
  const demo = openDemo(), file = (id) => demo.ask('api/memorize', { method: 'POST', body: JSON.stringify({ id }) });
  const jobs = async () => (await demo.ask('api/state')).body.memories.map((j) => j.state);
  assert.deepEqual(await jobs(), []);
  assert.equal((await file('claude:shop')).status, 409);
  assert.equal((await file('claude:recipe')).body.state, 'reading');
  assert.equal((await file('claude:recipe')).status, 409);
  demo.wait(3);
  assert.deepEqual(await jobs(), ['writing']);
  demo.wait(6);
  assert.deepEqual(await jobs(), ['saved']);
  assert.equal((await file('claude:recipe')).body.n, 2);
});

test('the demo has a council that answers, votes and ends with a verdict, and takes a new question', async () => {
  const demo = openDemo(), look = async () => readCouncils((await demo.ask('api/council')).body), act = (path, body) => demo.ask(`api/council/${path}`, { method: 'POST', body: JSON.stringify(body) });
  const seen = [];
  for (let t = 0; t < 60; t++, demo.wait(1)) {
    const data = await look(), [c] = data.councils;
    assert.equal(wrongCouncils(data), '');
    if (seen.at(-1) !== c.state) seen.push(c.state);
    if (c.state !== 'answering') assert.ok(c.members.every((m) => m.answer));
    for (const j of c.judgements) assert.ok(!j.order.length || new Set(j.order).size === j.order.length);
  }
  assert.deepEqual(seen, ['answering', 'judging', 'writing', 'done']);
  const [over] = (await look()).councils;
  assert.ok(over.verdict && over.agreed.length && over.disagreed.length);
  assert.deepEqual(over.members.map((m) => m.rank).sort(), [1, 2, 3, 4, 5]);
  assert.equal((await act('start', { question: ' ', members: ['codex', 'claude:one'], project: null })).status, 409);
  assert.equal((await act('start', { question: 'One?', members: ['codex'], project: null })).status, 409);
  const { id } = (await act('start', { question: 'Two?', members: ['codex', 'claude:one'], project: null })).body;
  assert.equal((await act('start', { question: 'Three?', members: ['codex', 'claude:one'], project: null })).status, 409);
  assert.equal((await act('stop', { id })).status, 200);
  assert.equal((await look()).councils.at(-1).state, 'stopped');
});

test('two presses in the demo send eight to different leads, who get their findings', async () => {
  const demo = openDemo(), look = async () => (await demo.ask('api/state')).body, press = () => demo.ask('api/release', { method: 'POST', body: '{}' });
  await press();
  await press();
  assert.equal((await press()).body.released.length, 0);
  const helps = (await look()).workers.filter((w) => w.helps).map((w) => w.helps);
  assert.equal(helps.length, 8);
  assert.ok(new Set(helps).size >= 4);
  demo.wait(15);
  assert.ok((await look()).crew.every((r) => r.new && r.state === 'working' && r.findings.length === 1));
  demo.wait(30);
  const { crew, workers } = await look(), { id } = crew[0];
  assert.ok(crew.length === 8 && crew.every((r) => r.state === 'done') && !workers.some((w) => w.id.startsWith('crew:')));
  await demo.ask('api/reports/seen', { method: 'POST', body: JSON.stringify({ ids: [id] }) });
  assert.equal((await look()).crew[0].new, false);
  await demo.ask('api/reports/dismiss', { method: 'POST', body: JSON.stringify({ id }) });
  assert.equal((await look()).crew.length, 7);
});

const post = (demo, path, body = {}) => demo.ask(`/api/${path}`, { method: 'POST', body: JSON.stringify(body) }).then((r) => (r.status === 200 ? r.body : r));
const typed = async (demo, text, more = {}) => {
  await post(demo, 'manager/say', { text, ...more });
  demo.wait(2);
  return (await post(demo, 'manager/status')).turns.at(-1);
};

test('a chat in the demo gets there, is answered, and waits for the busy', async () => {
  const demo = openDemo(), chat = async (worker) => (await post(demo, 'talk/chat', { worker })).messages.map((m) => m.result);
  assert.equal((await post(demo, 'talk/look', { worker: 'claude:recipe' })).way, 'chat');
  assert.equal((await post(demo, 'talk/look', { worker: 'copilot' })).way, 'none');
  await post(demo, 'talk/say', { worker: 'claude:recipe', text: 'Hi', once: 'a' });
  await post(demo, 'talk/say', { worker: 'claude:recipe', text: 'Hi', once: 'a' });
  assert.deepEqual(await chat('claude:recipe'), ['sending']);
  demo.wait(8);
  const [m] = (await post(demo, 'talk/chat', { worker: 'claude:recipe' })).messages;
  assert.ok(m.replyDone && m.reply);
  const { messages: [late] } = await post(demo, 'talk/say', { worker: 'claude:shop', text: 'Hi' });
  assert.equal(late.result, 'waiting');
  assert.equal((await post(demo, 'waiting/cancel', { id: late.cancel })).cancelled, true);
  assert.deepEqual(await chat('claude:shop'), ['cancelled']);
});

test('the manager of the demo hears the council, a meeting, a message and stop', async () => {
  const demo = openDemo(), state = async () => (await demo.ask('api/state')).body;
  demo.wait(60);
  assert.match((await typed(demo, 'Ask the council whether tabs or spaces are better')).text, /starts in 8 seconds/);
  assert.match((await typed(demo, 'stop')).text, /Nobody was asked/);
  demo.wait(20);
  assert.equal((await state()).council.id, 'c1');
  await typed(demo, 'Ask the council about lunch');
  demo.wait(10);
  assert.equal((await state()).council.question, 'Lunch');

  assert.match((await typed(demo, 'Let garden and weekend talk about the shed')).text, /They meet in 8 seconds/);
  assert.equal((await state()).meeting.stage, 'gathering');
  const stages = new Set();
  for (let t = 0; t < 45; t++, demo.wait(1)) stages.add((await state()).meeting.stage);
  assert.deepEqual([...stages], ['gathering', 'asking', 'summing', 'done']);

  const told = await typed(demo, 'Tell garden to stop at five');
  assert.deepEqual(told.messages.map((m) => [m.id, m.text]), [['claude:recipe', 'Stop at five']]);
  const unsure = await typed(demo, 'Tell nobodyhere to stop');
  assert.ok(unsure.choices.length > 1);
  assert.deepEqual((await typed(demo, 'I mean this one', { about: unsure.choices[0] })).messages.map((m) => m.id), [unsure.choices[0]]);
  assert.equal((await typed(demo, 'Release 3 more chudlings')).released.length, 3);
  assert.match((await typed(demo, 'Call them back')).text, /3 chudlings/);
});

test('in the demo a press stops the council or the meeting, and typed words stop the manager', async () => {
  const demo = openDemo();
  demo.wait(60);
  await typed(demo, 'Ask the council about lunch');
  assert.deepEqual((await post(demo, 'manager/status')).going, [{ what: 'council', in: 8 }]);
  const off = await post(demo, 'manager/calloff', { what: 'council' });
  assert.equal(off.going, undefined);
  assert.match(off.turns.at(-1).text, /Nobody was asked/);
  await typed(demo, 'Let garden and weekend talk about the shed');
  assert.equal((await post(demo, 'manager/calloff', { what: 'meeting' })).going, undefined);
  await post(demo, 'manager/say', { text: 'Tell garden to stop at five' });
  assert.equal((await post(demo, 'manager/hush', { text: 'NO WAIT STOP' })).heard, 'stop');
  demo.wait(5);
  assert.equal((await post(demo, 'manager/status')).turns.at(-1).text, 'NO WAIT STOP');
});

test('in the demo somebody being saved can still be kept open', async () => {
  const demo = openDemo(), send = (path, body) => demo.ask(path, { method: 'POST', body: JSON.stringify(body) });
  const { body: { n } } = await send('api/memorize', { id: 'claude:recipe' });
  assert.equal((await send('api/memorize/keep', { n })).body.keep, 'kept');
  assert.equal((await send('api/memorize/keep', { n })).status, 409);
  demo.wait(9);
  const state = (await demo.ask('api/state')).body;
  assert.equal(state.memories[0].closed, false);
  assert.ok(state.workers.some((w) => w.id === 'claude:recipe'));
});

test('an answer in the demo lets the one who asked go on', async () => {
  const demo = openDemo(), flaky = async () => (await demo.ask('api/state')).body.workers.find((w) => w.id === 'claude:flaky').state;
  demo.wait(20);
  const { prompt } = await post(demo, 'answer/view', { worker: 'claude:flaky' });
  assert.equal(prompt.kind, 'permission');
  assert.equal(await flaky(), 'waiting');
  await post(demo, 'answer/reply', { worker: 'claude:flaky', fingerprint: prompt.fingerprint, option: '1' });
  assert.equal(await flaky(), 'working');
});

test('the loudspeaker and the report of the demo fit the page', async () => {
  const demo = openDemo();
  demo.wait(20);
  const { agents } = await post(demo, 'loudspeaker/audience'), { id } = await post(demo, 'loudspeaker/send', { ids: null, text: 'Commit' });
  assert.ok(agents.some((a) => !a.can && a.why));
  demo.wait(30);
  assert.ok((await post(demo, 'loudspeaker/status', { id })).items.every((i) => i.replyDone));
  await post(demo, 'manager/report/write');
  demo.wait(4);
  const facts = await post(demo, 'manager/report');
  assert.match(headline(facts.agents), /needs? you/);
  assert.ok(!facts.summary.busy && facts.agents.some((a) => a.line));
});

test('the front desk of the demo answers every request its panels make', async () => {
  const demo = openDemo(), ask = async (route, body = {}) => { const r = await demo.ask(`/api/${route}`, { method: 'POST', body: JSON.stringify(body) }); assert.equal(r.status, 200, route); assert.ok(r.body.result, route); return r.body; };
  const sources = ['manager.js', 'crew.js', 'talk.js'].map((f) => readFileSync(new URL(`../src/bullpen/static/${f}`, import.meta.url), 'utf8')).join('');
  const routes = new Set([...sources.matchAll(/post\('([a-z/]+)'/g)].map(([, route]) => route));
  assert.ok(routes.size >= 8);
  for (const route of ['manager/report', 'manager/report/seen', 'manager/stop', 'manager/reset', 'manager/summary', 'manager/again', ...routes]) {
    if (!['loudspeaker/status', 'waiting/cancel', 'loudspeaker/send'].includes(route)) await ask(route, { count: 1, project: null, task: null, id: null, worker: 'claude:recipe', text: 'Hi' });
  }
  assert.equal((await demo.ask('/api/loudspeaker/status', { method: 'POST', body: '{"id":"gone"}' })).status, 404);
  assert.match(headline((await ask('manager/report')).agents), /working/);
});

test('a message in the demo goes out, waits for the busy, can be called off and is answered', async () => {
  const demo = openDemo(), ask = async (route, body = {}) => (await demo.ask(`/api/${route}`, { method: 'POST', body: JSON.stringify(body) })).body;
  assert.equal((await ask('manager/say', { text: 'Tell everyone to finish and commit' })).busy, true);
  demo.wait(3);
  const [, told] = (await ask('manager/status')).turns;
  assert.ok(told.messages.length > 5 && told.messages.every((m) => m.text === 'Finish and commit' && describe(m).words));
  await ask('waiting/cancel', { id: told.messages.find((m) => m.cancel).cancel });
  demo.wait(25);
  const { turns, replies } = await ask('manager/status');
  assert.ok(isOver({ items: turns[1].messages }) && replies > 3);
  assert.match(tally(turns[1].messages), /replied.*1 stopped/);
  await ask('manager/say', { text: 'Release 2 more chudlings' });
  demo.wait(3);
  assert.equal((await ask('manager/status')).turns.at(-1).released.length, 2);
  await ask('manager/say', { text: 'Call them back' });
  demo.wait(3);
  await ask('manager/status');
  assert.ok((await ask('crew/status')).helpers.every((h) => h.state === 'recalled'));
});

test('the invented team arrives, asks, is hired by one sentence and is gone when it is stopped', async () => {
  const demo = openDemo(), team = async () => (await demo.ask('api/state')).body.projects;
  const send = (path, body) => demo.ask(path, { method: 'POST', body: JSON.stringify(body) });
  assert.deepEqual(await team(), []);
  demo.wait(12);
  const { workers, projects: [harbor], topics } = (await demo.ask('api/state')).body;
  assert.equal(harbor.parts.length, 4);
  for (const p of harbor.parts.filter((x) => x.worker)) assert.equal(workers.find((w) => w.id === p.worker).project.key, p.key);
  assert.ok(topics.some((t) => t.name === 'harbor') && !topics.some((t) => t.name.includes('-wt-')));
  demo.wait(25);
  assert.equal((await team())[0].parts.find((p) => p.state === 'waiting').role, 'Tests');
  assert.equal((await send('/api/manager/say', { text: 'Start another team for this new project: a game' })).body.planning, true);
  assert.equal((await send('/api/manager/say', { text: 'Start another team for this new project: a second game' })).status, 409);
  demo.wait(4);
  const { turns } = (await send('/api/manager/status', {})).body;
  assert.deepEqual((await team()).map((p) => p.mark), [0, 1]);
  assert.equal(turns.at(-1).project, (await team())[1].id);
  assert.equal((await send('/api/manager/say', { text: 'I want a third project' })).body.planning, false);
  demo.wait(2);
  assert.match((await send('/api/manager/status', {})).body.turns.at(-1).text, /Two teams/);
  assert.equal((await send('/api/project/stop', { id: 'harbor' })).body.ended.length, 4);
  assert.deepEqual((await team()).map((p) => p.name), ['my-project']);
  assert.deepEqual((await send('/api/project/list', {})).body.projects.map((p) => p.live), [false, true]);
  assert.equal((await send('/api/loudspeaker/send', { ids: null, text: 'I want this project: a map' })).body.manager, true);
  demo.wait(4);
  assert.equal((await team()).length, 2);
});

test('the demo has local AIs that answer and a table talk that ends with a summary', async () => {
  const demo = openDemo(), post = async (path, body = {}) => (await demo.ask(`api/${path}`, { method: 'POST', body: JSON.stringify(body) })).body;
  const models = (await post('locals/view')).computers.flatMap((c) => c.models), { id } = await post('locals/new', { model: models[1].id });
  assert.ok((await post('locals/look', { model: models[2].id })).before.may.length);
  await post('locals/say', { chat: id, text: 'Hello' });
  demo.wait(2);
  assert.ok((await post('locals/chat', { chat: id })).writing.text);
  demo.wait(3);
  assert.equal((await post('locals/chat', { chat: id })).messages.length, 2);
  await post('table/start', { ids: models.slice(0, 2).map((m) => m.id), topic: 'Sundays?', rounds: 2, minutes: 30 });
  assert.equal((await demo.ask('api/state')).body.table.active, true);
  demo.wait(9);
  assert.equal((await post('table/say', { text: 'We have no staff.' })).table.count, 3);
  demo.wait(60);
  assert.ok((await post('table/status')).table.summary.open.length);
});
