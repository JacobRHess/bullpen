// The chat itself, against an invented server whose replies can be late, lost or refused.
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { press, sent } from './mini-dom.mjs';

const LEAD = { id: 'claude:lead:1', kind: 'claude', name: 'Lead', state: 'idle' }, OTHER = { id: 'codex:o', kind: 'codex', name: 'Other', state: 'idle' };
const LITTLE = { id: 'claude-sub:c', kind: 'claude', name: 'Little', state: 'working', parent: LEAD.id };
const HELPER = { id: 'crew:h', kind: 'claude', name: 'Helper', state: 'working', parent: 'manager' };
const CHAT = { way: 'chat', why: '', hint: '', costs: '', most: 800, lead: null, to: null, load: null, models: [], helper: null };
const GONE = { ...CHAT, way: 'none', why: 'This worker is no longer in the office.' };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let pages = 0, onScreen = null;

async function open(worker) {
  const server = { looks: {}, chats: {}, calls: [], on: {}, n: 0 };
  const plain = {
    'talk/look': (b) => server.looks[b.worker] ?? CHAT,
    'talk/chat': (b) => ({ messages: server.chats[b.worker] ?? [] }),
    'talk/open': () => ({ workers: Object.keys(server.chats).filter((id) => server.chats[id].some((m) => !m.replyDone)) }),
    'talk/say': (b) => { server.arrive(b); return { messages: server.chats[b.worker], again: false }; },
    'crew/release': () => ({ say: 'One went out.', released: ['crew:new'] }),
  };
  server.arrive = ({ worker: id, text, once }, more = {}) => {
    const m = { id: `m${++server.n}`, at: Date.now(), text, once, lead: null, to: null, about: null, result: 'sent', message: '', reply: null, replyDone: false, cancel: null, until: null, ...more };
    server.chats[id] = [...(server.chats[id] ?? []), m];
    return m;
  };
  server.count = (route) => server.calls.filter(([r]) => r === route).length;
  globalThis.fetch = async (url, { body }) => {
    const route = url.slice('api/'.length), asked = JSON.parse(body);
    server.calls.push([route, asked]);
    const found = structuredClone(await (server.on[route] ?? plain[route])(asked, plain[route]));
    return { status: 200, json: async () => ({ result: 'ok', ...found }) };
  };
  document.activeElement = document.body;
  sent.length = 0;
  const talk = await import(`../src/bullpen/static/talk.js?${++pages}`);
  talk.startTalk({ claimed: Promise.resolve('token'), prose: (t) => { const n = document.createElement('div'); n.append(t); return n; } });
  await wait(5);
  const find = (test) => talk.talkBox.all(test)[0], cls = (c) => find((n) => n.className.split(' ').includes(c));
  const page = {
    talk, server, cls,
    box: find((n) => n.tagName === 'TEXTAREA'), form: cls('talk-form'), send: find((n) => n.type === 'submit'),
    get log() { return cls('talk-log').textContent; }, get trouble() { return cls('talk-trouble').textContent; },
    link: (words) => find((n) => n.tagName === 'BUTTON' && n.textContent === words && !n.hidden),
    type(text) { this.box.value = text; this.box.fire('input'); },
    async say(text) { this.type(text); this.box.focus(); press('Enter'); await wait(5); },
    async show(w) { talk.openTalk(w); await wait(20); },
  };
  onScreen = page;
  talk.movedTo?.([LEAD, OTHER, LITTLE, HELPER]);
  if (worker) await page.show(worker);
  return page;
}

// The pages of earlier tests must not go on asking the server of the next one.
afterEach(async () => { onScreen?.talk.closeTalk(); globalThis.fetch = () => new Promise(() => {}); await wait(5); });

test('holding Enter, or pressing it twice in a hurry, releases nobody and loads nothing', async () => {
  const p = await open();
  p.server.looks[HELPER.id] = { ...CHAT, way: 'helper', helper: { project: 'shop' } };
  p.server.looks[OTHER.id] = { ...CHAT, load: { model: 'big:8b', gb: 5 } };
  for (const [w, route] of [[HELPER, 'crew/release'], [OTHER, 'talk/say']]) {
    await p.show(w);
    p.type('Find slow code');
    press('Enter');
    assert.equal(document.activeElement, p.send);
    press('Enter', { repeat: true });
    press('Enter');
    await wait(5);
    assert.equal(p.server.count(route), 0, 'one press costs nothing');
    await wait(650);
    press('Enter', { repeat: true });
    assert.equal(p.server.count(route), 0, 'also when the key is held for long');
    press('Enter');
    await wait(5);
    assert.equal(p.server.count(route), 1, 'a press of the button itself does it');
  }
});

test('the warning that a message may have been sent stays, and the loss of the server ends when it is back', async () => {
  const p = await open(LEAD);
  await p.say('One');
  const dead = () => { throw new TypeError('no'); };
  Object.assign(p.server.on, { 'talk/say': dead, 'talk/chat': dead });
  await p.say('Ship it');
  await wait(60);
  assert.match(p.trouble, /not certain that it was sent/);
  assert.equal(p.box.value, 'Ship it');
  p.type('Ship it ');
  await wait(1600);
  assert.match(p.trouble, /cannot show what came of your messages/);
  p.server.on = {};
  await wait(1600);
  assert.equal(p.trouble, '');
});

test('a message whose confirmation was lost is not sent twice', async () => {
  const p = await open(LEAD);
  p.server.on['talk/say'] = (b) => { p.server.arrive(b); throw new TypeError('lost'); };
  p.server.on['talk/chat'] = () => { throw new TypeError('lost'); };
  await p.say('Deploy it');
  await p.say('Deploy it');
  const names = p.server.calls.filter(([r]) => r === 'talk/say').map(([, b]) => b.once);
  assert.ok(names[0] && names[0] === names[1], 'the server can tell that it is the same one');
  await p.say('Deploy that');
  assert.notEqual(p.server.calls.filter(([r]) => r === 'talk/say').at(-1)[1].once, names[0]);
  p.server.on = {};
  await wait(1600);
  assert.equal(p.box.value, '', 'it turned up in the chat, so it is out of the box');
  assert.equal(p.trouble, '');
});

test('what is being typed stays when the other one leaves, and can go to the lead', async () => {
  const p = await open();
  p.server.looks[LITTLE.id] = { ...CHAT, lead: LEAD.name, to: LEAD.id };
  await p.show(LITTLE);
  p.type('Half a sent');
  p.server.looks[LITTLE.id] = GONE;
  p.talk.movedTo([LEAD, OTHER]);
  p.talk.updateTalk({ ...LITTLE, state: 'idle' });
  await wait(10);
  assert.ok(!p.form.hidden && !p.box.disabled && p.send.disabled);
  assert.equal(document.activeElement, p.box);
  p.link('Take it to its lead').fire('click');
  assert.equal(sent.findLast((e) => e.type === 'bullpen-show').detail.id, LEAD.id);
  await p.show(LEAD);
  assert.equal(p.box.value, 'Half a sent');
  assert.equal(p.server.count('talk/say'), 0, 'only the user sends');
});

test('a box that comes back after a hitch has the focus again', async () => {
  const p = await open(OTHER);
  p.server.looks[OTHER.id] = { ...GONE, why: 'No service.' };
  p.talk.updateTalk({ ...OTHER, state: 'working' });
  await wait(10);
  assert.ok(p.form.hidden);
  document.activeElement = document.body;
  p.server.looks[OTHER.id] = CHAT;
  p.talk.updateTalk({ ...OTHER, state: 'idle' });
  await wait(10);
  assert.ok(!p.form.hidden);
  assert.equal(document.activeElement, p.box);
});

test('Edit it keeps the draft', async () => {
  const p = await open(LEAD);
  p.server.on['talk/say'] = (b) => { p.server.arrive(b, { result: 'skipped', message: 'Why.', replyDone: true }); return { messages: p.server.chats[b.worker], again: false }; };
  await p.say('yes');
  p.type('A long new draft');
  p.link('Edit it').fire('click');
  assert.equal(p.box.value, 'yes\nA long new draft');
});

test('what it asks permission for is shown as it is, and only a press answers it', async () => {
  const p = await open(OTHER), ask = { id: 'per_1', wants: 'It wants to run this command', detail: 'ls <b>-l</b>', whole: true };
  p.server.on['talk/allow'] = (b) => { Object.assign(p.server.chats[b.worker][0], { ask: null, reply: 'Done.', replyDone: true }); return { messages: p.server.chats[b.worker] }; };
  p.server.arrive({ worker: OTHER.id, text: 'Look' }, { ask });
  await p.show(OTHER);
  assert.match(p.log, /It wants to run this command:ls <b>-l<\/b>/);
  assert.match(p.log, /It waits for you/);
  assert.equal(p.server.count('talk/allow'), 0);
  p.link('Allow once').fire('click');
  await wait(20);
  assert.deepEqual(p.server.calls.find(([r]) => r === 'talk/allow')[1], { worker: OTHER.id, ask: 'per_1', yes: true });
  assert.match(p.log, /Done\./);
  assert.ok(!p.link('Refuse'));
});

test('a command that is longer than its box is allowed only after its end was on the screen', async () => {
  const p = await open(OTHER), detail = 'echo safe\n'.repeat(40) + 'rm -rf /', ask = { id: 'per_1', wants: 'It wants to run this command', detail, whole: true };
  const pre = () => p.talk.talkBox.all((n) => n.tagName === 'PRE')[0], allows = () => p.server.count('talk/allow');
  const make = document.createElement;
  document.createElement = (tag) => Object.assign(make(tag), tag === 'pre' ? { clientHeight: 220, scrollHeight: 900 } : {});
  try {
    p.server.arrive({ worker: OTHER.id, text: 'Look' }, { ask });
    await p.show(OTHER);
    assert.ok(p.link('Allow once').disabled && !p.link('Refuse').disabled);
    assert.match(p.log, /Scroll to the end to allow it/);
    assert.equal(pre().tabIndex, 0, 'the keys can scroll it');
    p.link('Allow once').fire('click');
    pre().scrollTop = 500;
    pre().fire('scroll');
    assert.ok(p.link('Allow once').disabled, 'part of the way is not enough');
    pre().scrollTop = 680;
    pre().fire('scroll');
    assert.ok(!p.link('Allow once').disabled);
    await p.show(LEAD);
    await p.show(OTHER);
    assert.equal(pre().scrollTop, 0, 'drawn again');
    assert.ok(!p.link('Allow once').disabled, 'it was read');
    p.server.chats[OTHER.id][0].ask = { ...ask, detail: `${detail} --no-preserve-root` };
    await p.show(LEAD);
    await p.show(OTHER);
    assert.ok(p.link('Allow once').disabled, 'other words under the same id were not');
    assert.equal(allows(), 0);
    p.link('Refuse').fire('click');
    await wait(5);
    assert.equal(allows(), 1);
  } finally { document.createElement = make; }
});

test('a command that is not on the screen cannot be allowed', async () => {
  const p = await open(OTHER), make = document.createElement;
  document.createElement = (tag) => Object.assign(make(tag), tag === 'pre' ? { clientHeight: 0, scrollHeight: 0 } : {});
  try {
    p.server.arrive({ worker: OTHER.id, text: 'Look' }, { ask: { id: 'per_1', wants: 'It wants to run this command', detail: 'x', whole: true } });
    await p.show(OTHER);
    assert.ok(p.link('Allow once').disabled);
  } finally { document.createElement = make; }
});

test('text that came so far stands before the permission box, which is last', async () => {
  const p = await open(OTHER);
  p.server.arrive({ worker: OTHER.id, text: 'Look' }, { reply: 'Let me look first.', ask: { id: 'per_1', wants: 'It wants to run this command', detail: 'ls', whole: true } });
  await p.show(OTHER);
  assert.match(p.log, /Let me look first\..*It wants to run this command:ls.*Refuse$/);
});

test('the transcript and the messages are one conversation that says nothing twice', async () => {
  const p = await open(OTHER), at = Date.now(), item = (key, words, more) => ({ key, data: words, build: () => { const n = document.createElement('p'); n.append(words); return n; }, ...more });
  p.server.arrive({ worker: OTHER.id, text: 'Look  here' }, { reply: 'Found it.', replyDone: true });
  p.server.arrive({ worker: OTHER.id, text: 'And then?' }, { result: 'waiting', message: 'It is working.' });
  await p.show(OTHER);
  p.talk.tellStory(OTHER.id, [item('a', 'Look here', { at, told: 'Look here' }), item('b', 'Found it.', { at, said: 'Found it.' }), item('c', 'Working', { live: true })]);
  assert.match(p.log, /^Look hereFound it\.WorkingYou.*And then\?It is working\./);
  p.talk.tellStory(LEAD.id, []);
  assert.match(p.log, /Found it/, 'the story of another agent never lands here');
});

test('a command that is cut can be refused but not allowed', async () => {
  const p = await open(OTHER);
  p.server.arrive({ worker: OTHER.id, text: 'Look' }, { ask: { id: 'per_1', wants: 'It wants to run this command', detail: 'x', whole: false } });
  await p.show(OTHER);
  assert.ok(!p.link('Allow once') && p.link('Refuse'));
});

const find = (n, more = {}) => ({ title: `Bug ${n}`, file: 'a.py', line: n, detail: `<b>${n}</b>`, exists: true, ...more });
const report = (id, helped, ...findings) => ({ id, helped, findings });

test('what helpers found for it is given only by a press, and only once', async () => {
  const p = await open(OTHER);
  p.server.on['talk/give'] = (b) => { p.server.arrive({ worker: b.worker, text: 'Notes' }); return { messages: p.server.chats[b.worker] }; };
  assert.ok(p.cls('talk-found').hidden);
  p.talk.offerFinds([report('crew:1', OTHER.id, find(1), find(2, { given: 5 }), find(3, { helped: LEAD.id }), find(4)), report('crew:2', LEAD.id, find(5))]);
  const words = p.cls('talk-found').textContent;
  assert.match(words, /Chudlings found 2 things for it.*Bug 1.*<b>1<\/b>.*Bug 4/);
  assert.doesNotMatch(words, /Bug [235]/);
  assert.equal(p.server.count('talk/give'), 0);
  p.link('Give it both').fire('click');
  await wait(20);
  assert.deepEqual(p.server.calls.find(([r]) => r === 'talk/give')[1], { worker: OTHER.id, findings: [['crew:1', 0], ['crew:1', 3]] });
  assert.ok(p.cls('talk-found').hidden, 'the office may still show them as not given');
  assert.match(p.log, /Notes/);
});

test('findings that did not go stay, and one of many goes alone', async () => {
  const p = await open(OTHER);
  p.server.on['talk/give'] = () => { throw new TypeError('lost'); };
  p.talk.offerFinds([report('crew:1', OTHER.id, find(1), find(2), find(3), find(4))]);
  assert.ok(p.link('Give it these 3'));
  p.link('Give it this').fire('click');
  await wait(20);
  assert.deepEqual(p.server.calls.find(([r]) => r === 'talk/give')[1].findings, [['crew:1', 0]]);
  assert.match(p.trouble, /not certain/);
  assert.match(p.cls('talk-found').textContent, /found 4 things/);
});

test('a late reply about the chat does not wipe a message that was sent meanwhile', async () => {
  const p = await open();
  let free;
  p.server.on['talk/chat'] = (b, plain) => { const old = structuredClone(plain(b)); delete p.server.on['talk/chat']; return new Promise((r) => { free = () => r(old); }); };
  await p.show(OTHER);
  await p.say('Are you there');
  free();
  await wait(20);
  assert.match(p.log, /Are you there/);
  p.server.chats[OTHER.id][0] = { ...p.server.chats[OTHER.id][0], reply: 'Yes.', replyDone: true };
  await wait(1700);
  assert.match(p.log, /Yes\./);
});

test('a slow agent holds up nobody else', async () => {
  const p = await open(OTHER);
  p.server.on['talk/chat'] = (b, plain) => (b.worker === OTHER.id ? new Promise(() => {}) : plain(b));
  await p.say('Slow');
  await p.show(LEAD);
  await p.say('Quick');
  p.server.chats[LEAD.id][0] = { ...p.server.chats[LEAD.id][0], reply: 'Here.', replyDone: true };
  await wait(1700);
  assert.match(p.log, /Here\./);
});

test('a message to a second agent goes while the first is still going out', async () => {
  const p = await open(LEAD);
  p.server.on['talk/say'] = (b, plain) => (b.worker === LEAD.id ? new Promise(() => {}) : plain(b));
  await p.say('To the lead');
  await p.say('Another to the lead');
  assert.match(p.trouble, /still going out/);
  await p.show(OTHER);
  await p.say('To the other');
  assert.equal(p.trouble, '');
  assert.match(p.log, /To the other.*Arrived/);
});

test('with the chat closed the list says that a message waits, and that an answer came, until it is read', async () => {
  const p = await open(LEAD);
  p.server.on['talk/say'] = (b) => { p.server.arrive(b, { result: 'waiting', message: 'It is working.', cancel: 'x' }); return { messages: p.server.chats[b.worker], again: false }; };
  await p.say('Later please');
  p.talk.closeTalk();
  assert.equal(p.talk.mailFor(LEAD.id).words, 'Message waits');
  const [m] = p.server.chats[LEAD.id];
  p.server.chats[LEAD.id] = [{ ...m, result: 'sent', message: '', reply: 'Done.', replyDone: true }];
  await wait(1600);
  assert.equal(p.talk.mailFor(LEAD.id).words, 'New answer');
  assert.ok(sent.some((e) => e.type === 'bullpen-mail') && p.talk.withMail().includes(LEAD.id));
  await p.show(LEAD);
  assert.equal(p.talk.mailFor(LEAD.id), null);
});

test('what came of a message to a subagent that has left is found at its lead', async () => {
  const p = await open();
  p.server.looks[LITTLE.id] = { ...CHAT, lead: LEAD.name, to: LEAD.id };
  await p.show(LITTLE);
  p.server.on['talk/say'] = (b) => { p.server.arrive(b, { result: 'waiting', message: 'It is working.', lead: LEAD.name, to: LEAD.id }); return { messages: p.server.chats[b.worker], again: false }; };
  await p.say('Skip the old cards');
  assert.match(p.log, /Waits for its lead, Lead\./);
  p.talk.closeTalk();
  p.server.chats[LITTLE.id][0] = { ...p.server.chats[LITTLE.id][0], result: 'skipped', message: 'It was finished.', replyDone: true };
  await wait(1600);
  p.talk.movedTo([LEAD, OTHER]);
  assert.equal(p.talk.mailFor(LEAD.id).words, 'Not sent');
  assert.equal(p.talk.mailFor(LITTLE.id), null);
});

test('an open chat and the marks show what another page sent', async () => {
  const p = await open(LEAD);
  p.server.arrive({ worker: LEAD.id, text: 'From page two' });
  p.server.arrive({ worker: OTHER.id, text: 'Also from page two' }, { result: 'waiting', message: 'It is working.' });
  await wait(5300);
  assert.match(p.log, /From page two/);
  assert.equal(p.talk.mailFor(OTHER.id).words, 'Message waits');
});

test('going to the lead without words leaves its draft alone', async () => {
  const p = await open(LEAD);
  p.type('For the lead');
  p.server.looks[LITTLE.id] = { ...CHAT, lead: LEAD.name, to: LEAD.id };
  await p.show(LITTLE);
  p.server.looks[LITTLE.id] = GONE;
  p.talk.updateTalk({ ...LITTLE, state: 'idle' });
  await wait(10);
  assert.ok(p.form.hidden, 'without words there is no dead box');
  p.link('Talk to its lead').fire('click');
  await p.show(LEAD);
  assert.equal(p.box.value, 'For the lead');
});

test('one that can only be watched leads to the one that answers', async () => {
  const p = await open(LEAD);
  p.server.looks[OTHER.id] = { ...GONE, why: 'It can only be watched.', to: LEAD.id, instead: LEAD.name };
  await p.show(OTHER);
  await wait(10);
  p.link(`Talk to ${LEAD.name}`).fire('click');
  assert.equal(sent.findLast((e) => e.type === 'bullpen-show').detail.id, LEAD.id);
});

test('one that runs through Remote Control can be opened in Claude', async () => {
  const page = 'https://claude.ai/code/session_01abcdefgh';
  for (const [n, address, there] of [[1, page, true], [2, 'javascript:alert(1)', false], [3, undefined, false]]) {
    const w = { id: `far:evo:claude:r${n}`, kind: 'claude', name: 'Remote', state: 'waiting', page: address };
    const p = await open(LEAD);
    p.server.looks[w.id] = { ...GONE, why: 'Open it in Claude.' };
    await p.show(w);
    await wait(10);
    const link = p.talk.talkBox.all((n) => n.tagName === 'A' && n.textContent === 'Open it in Claude')[0];
    assert.equal(!link.hidden, there);
    if (there) assert.equal(link.href, page);
  }
});

test('a window without the go-between offers the command that helps, and copies nothing else', async () => {
  const w = { id: 'far:evo:claude:r9:7', kind: 'claude', name: 'Far', state: 'idle' }, copied = [];
  Object.defineProperty(globalThis, 'navigator', { value: { clipboard: { writeText: async (t) => { copied.push(t); } } }, configurable: true });
  const p = await open(LEAD);
  assert.equal(p.link('Copy the command'), undefined);
  p.server.looks[w.id] = { ...GONE, why: 'Close it there.', copy: 'claude --resume r9' };
  await p.show(w);
  await wait(10);
  p.link('Copy the command').fire('click');
  await wait(5);
  assert.deepEqual(copied, ['claude --resume r9']);
  assert.ok(p.link('Copied'));
});
