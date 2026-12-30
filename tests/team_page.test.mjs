import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { openPage } from './fake-dom.mjs';

const part = (key, state, more = {}) => ({ key, role: key[0].toUpperCase() + key.slice(1), tool: 'claude', about: `Does ${key}`, joins: false, state, why: '', worker: null, branch: `team/${key}`, folder: `C:/work/tide-${key}`, session: `s-${key}`, ...more });
const team = (more = {}) => ({ id: 'a1', name: 'tide', goal: 'A tide table', folder: 'C:/work/tide', mode: 'new', mark: 0, at: 0, joined: false, opening: false,
  parts: [part('page', 'working', { worker: 'w1' }), part('tests', 'working', { worker: 'w2' })], ...more });
const worker = (id, state = 'working') => ({ id, name: id, kind: 'claude', state, activity: null, detail: {} });
const office = (projects, more = {}) => ({ workers: [worker('w1'), worker('w2')], projects, topics: [], errors: {}, ...more });
const over = (more = {}) => ({ ...team({ parts: [part('page', 'stopped'), part('tests', 'stopped')] }), live: false, words: 'a tide table', ...more });
const chat = (turns, more = {}) => ({ turns, busy: false, planning: false, error: null, unanswered: false, replies: 0, ...more });
const said = (id, who, more = {}) => ({ id, who, kind: 'chat', text: id, at: 0, messages: [], choices: [], ...more });

let close = () => {}, fresh = 0;
afterEach(() => close());

// Each test gets modules of its own, because the page keeps what it knows for as long as it is open.
async function open(answers = {}) {
  const base = { 'project/list': () => ({ projects: [] }), 'manager/status': () => chat([]), 'loudspeaker/audience': () => ({ agents: [] }), 'loudspeaker/status': () => ({ text: '', items: [] }), state: () => office([]) };
  const page = openPage((route, body) => { const act = { ...base, ...answers }[route]; if (!act) throw new Error(`no ${route}`); return act(body); });
  const manager = await import('../src/bullpen/static/manager.js'), teams = await import(`../src/bullpen/static/team.js?${++fresh}`);
  manager.connect({ token: 't', card: teams.teamCard });
  close = () => { manager.closeManager(); manager.closeLoudspeaker(); teams.closeTeams(); };
  const news = (state) => { const next = teams.lastTeams(state); teams.updateTeams(next, { select() {} }); return next; };
  return { ...page, manager, teams, news, count: (route) => page.posts.filter(([r]) => r === route).length };
}

test('a team that cannot be read stays with its state, the fault and its Stop button', async () => {
  const p = await open({ 'project/stop': () => ({ say: 'Stopped.', ended: ['page', 'tests'], left: [] }) });
  p.news(office([team()]));
  p.teams.openTeam({ token: 't' });
  await p.settle();
  const broken = office([], { errors: { 'the team': 'OSError: locked' }, workers: [worker('w1'), worker('w2', 'waiting')] });
  const next = p.news(broken);
  assert.match(p.text(), /cannot read this team right now.*OSError: locked/);
  assert.match(p.text(), /Tests needs you/);
  assert.doesNotMatch(p.text(), /no longer at work|window is closed/);
  assert.deepEqual(next.workers.map((w) => w.project?.key), ['page', 'tests']);
  p.enter(p.button('Stop the team'));
  p.enter(p.button('Close 2 windows? Files stay.'));
  await p.settle();
  p.news(broken);
  assert.match(p.text(), /no longer at work/);
  assert.equal(p.button('Stop the team'), null);
});

test('without that fault an empty list ends the team', async () => {
  const p = await open();
  p.news(office([team()]));
  p.teams.openTeam({ token: 't' });
  await p.settle();
  p.news(office([]));
  assert.match(p.text(), /no longer at work/);
});

async function askEveryone(p) {
  p.manager.openLoudspeaker();
  await p.settle();
  p.find('textarea').value = 'I want this project finished: tide';
  p.enter(p.button('Send to 1 agent'));
  await p.settle();
  p.enter(p.button('Tell everyone instead'));
  await p.settle();
}
const hears = { 'loudspeaker/audience': () => ({ agents: [{ id: 'claude:x:1', name: 'x', kind: 'claude', state: 'idle', can: true, why: '' }] }), 'loudspeaker/send': (body) => (body.plain ? { id: 'b1' } : { manager: true }) };

test('"Tell everyone instead" first calls off the team', async () => {
  let busy = true;
  const p = await open({ ...hears, 'manager/status': () => chat([said('wish', 'you')], { busy, planning: busy }), 'manager/stop': () => { busy = false; return chat([said('wish', 'you')]); } });
  await askEveryone(p);
  const told = p.posts.filter(([r]) => ['loudspeaker/send', 'manager/stop'].includes(r));
  assert.deepEqual(told.map(([r, b]) => (b.plain ? `${r} plain` : r)), ['loudspeaker/send', 'manager/stop', 'loudspeaker/send plain']);
});

test('a team that is hired by then is said to be hired, and nobody is told before the next press', async () => {
  const p = await open({ ...hears, 'manager/status': () => chat([said('wish', 'you'), said('hired', 'manager', { project: 'a1' })]) });
  await askEveryone(p);
  assert.equal(p.count('loudspeaker/send') + p.count('manager/stop'), 1);
  assert.match(p.text(), /hired before it could be called off/);
  p.enter(p.button('Tell everyone too'));
  await p.settle();
  assert.equal(p.posts.findLast(([r]) => r === 'loudspeaker/send')[1].plain, true);
});

test('if the team cannot be called off, nobody else is told', async () => {
  const p = await open({ ...hears, 'manager/status': () => chat([said('wish', 'you')], { busy: true }) });
  await askEveryone(p);
  assert.equal(p.count('loudspeaker/send'), 1);
  assert.match(p.text(), /could not be called off/);
});

test('Stop is only pressed for the wish itself', async () => {
  const { fateOf } = await import('../src/bullpen/static/manager.js');
  const wish = said('wish', 'you');
  assert.equal(fateOf(chat([wish], { busy: true }), 'wish'), 'busy');
  assert.equal(fateOf(chat([wish, said('no', 'manager'), said('next', 'you'), said('hired', 'manager', { project: 'b' })], { busy: true }), 'wish'), 'over');
  assert.equal(fateOf(chat([], { busy: true }), 'wish'), 'over');
});

test('one order goes out once, however often the form is opened', async () => {
  let done;
  const p = await open({ 'manager/say': () => new Promise((resolve) => { done = () => resolve(chat([])); }) });
  const form = () => p.teams.openNewProject({ token: 't', text: '' });
  form();
  Object.assign(p.find('textarea'), { value: 'a snake game' }).fire('input');
  p.enter(p.button('Hire the team'));
  p.teams.closeTeams();
  form();
  p.enter(p.button('Telling the manager'));
  await p.settle();
  assert.equal(p.count('manager/say'), 1);
  done();
  await p.settle();
  assert.equal(p.find('h2').textContent, 'Manager');
  form();
  assert.equal(p.find('textarea').value, '');
});

test('an order that failed while the form was closed says so when it is opened again', async () => {
  const p = await open({ 'manager/say': () => { throw new Error('It is busy.'); } }), form = () => p.teams.openNewProject({ token: 't', text: '' });
  form();
  Object.assign(p.find('textarea'), { value: 'a snake game' }).fire('input');
  p.enter(p.button('Hire the team'));
  p.teams.closeTeams();
  await p.settle();
  form();
  assert.match(p.text(), /Nobody was hired\. It is busy\./);
  assert.equal(p.find('textarea').value, 'a snake game');
});

test('after a reload the chat says that a team is over, and how to bring its agents back', async () => {
  const p = await open({ 'project/list': () => ({ projects: [over()] }), 'manager/status': () => chat([said('hired', 'manager', { project: 'a1' }), said('older', 'manager', { project: 'gone' })]) });
  p.manager.openManager();
  await p.settle();
  assert.match(p.text(), /on its way in/);
  p.teams.watchTeams('t');
  await p.settle();
  assert.doesNotMatch(p.text(), /on its way in/);
  assert.match(p.text(), /This team is no longer at work/);
  assert.match(p.text(), /claude --resume s-page/);
  assert.match(p.text(), /no longer has this team on its list/);
});

test('earlier teams can be opened when no team is at work', async () => {
  const p = await open({ 'project/list': () => ({ projects: [over()] }) }), button = p.byId('team-key');
  p.news(office([]));
  assert.equal(button.hidden, true);
  assert.equal(p.teams.hasTeams(), false);
  p.teams.watchTeams('t');
  await p.settle();
  assert.deepEqual([button.hidden, button.textContent, p.teams.hasTeams()], [false, 'Earlier teams', true]);
  p.teams.openTeam({ token: 't' });
  await p.settle();
  assert.equal(p.find('details').open, true);
  assert.match(p.text(), /claude --resume s-page/);
});

test('holding Enter on "Stop the team" only asks', async () => {
  const p = await open({ 'project/stop': () => ({ say: 'Stopped.', ended: [], left: [] }) });
  p.news(office([team()]));
  p.teams.openTeam({ token: 't' });
  await p.settle();
  p.enter(p.button('Stop the team'), 20);
  assert.ok(p.button('Close 2 windows? Files stay.'));
  assert.equal(p.count('project/stop'), 0);
});

test('a reason that the server has already given is not repeated, and one that it left out is added', async () => {
  const why = 'It is not the program that Bullpen started.';
  for (const say of [`The tide team is stopped: 1 window closed. Tests was left alone: ${why}`, 'The tide team is stopped.']) {
    const p = await open({ 'project/stop': () => ({ say, ended: ['page'], left: [{ key: 'tests', why }] }) });
    p.news(office([team()]));
    p.teams.openTeam({ token: 't' });
    await p.settle();
    p.enter(p.button('Stop the team'));
    p.enter(p.button('Close 2 windows? Files stay.'));
    await p.settle();
    assert.equal(p.text().split(why).length, 2);
    close();
  }
});

test('"Add a worker" keeps the message that was not sent, and gives it back', async () => {
  const p = await open(), box = () => p.find('textarea');
  p.news(office([team()]));
  p.manager.openManager();
  Object.assign(box(), { value: 'A long draft I typed' }).fire('input');
  for (let i = 0; i < 2; i++) {
    p.teams.openTeam({ token: 't' });
    p.enter(p.button('Add a worker'));
    assert.equal(box().value, 'Add a worker to tide who ');
  }
  p.enter(p.button('Put it back'));
  assert.equal(box().value, 'A long draft I typed');
  assert.equal(p.button('Put it back'), null);
});
