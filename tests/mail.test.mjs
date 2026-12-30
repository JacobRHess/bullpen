import assert from 'node:assert/strict';
import test from 'node:test';
import './page.mjs';

globalThis.addEventListener = () => {};
const { Letters, MailAsks, SWITCH, lettersAt, openMail } = await import('../src/bullpen/static/mail.js');
const { askWords, fate, threadsOf, when } = await import('../src/bullpen/static/mail-words.js');
const { allow } = await import('../src/bullpen/static/post.js');

const now = new Date(2026, 11, 26, 12, 0).getTime();
const ann = { address: 'claude:a@pc', kind: 'claude', name: '<img src=x onerror=alert(1)>', computer: 'pc', project: 'shop', sure: true };
const cat = { address: 'claude:c@evo', kind: 'claude', name: 'Cat', computer: 'evo', project: null };
const message = (more = {}) => ({ id: 'm1', at: now, from: ann, to: cat, text: '<script>alert(2)</script>', answers: null, asks: true, chain: 0, steps: [], ...more });
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setImmediate(r)); };

test('where a message is follows from the logs', () => {
  const step = (what, why = '') => ({ at: now, what, why });
  assert.equal(fate(message(), now), 'Waits to be carried to evo');
  assert.equal(fate(message({ steps: [step('carried')] }), now), 'Not read yet');
  assert.match(fate(message({ steps: [step('carried'), step('woke')] }), now), /^Not read yet\. Woken/);
  assert.match(fate(message({ steps: [step('held', 'Too often.')] }), now), /not woken\. Too often\./);
  assert.match(fate(message({ steps: [step('woke'), step('read')] }), now), /^Read /);
  assert.equal(fate(message({ steps: [step('failed', 'It is full.')] }), now), 'Not delivered. It is full.');
  assert.match(when(now - 3 * 864e5, now), /Dec 23/);
});

test('letters fly only for mail that came while the page was open, once, and land', () => {
  const letters = new Letters(), pen = { fillRect() { this.drawn = (this.drawn ?? 0) + 1; } }, spot = (id) => (id === 'gone' ? null : { x: id === 'a' ? 0 : 100, y: 50 });
  letters.sync({ letters: [{ id: 'old', from: 'a', to: 'b' }] }, 0);
  assert.equal(letters.busy, false);
  for (let i = 0; i < 3; i++) letters.sync({ letters: [{ id: 'old', from: 'a', to: 'b' }, { id: 'new', from: 'a', to: 'b' }, { id: 'lost', from: 'a', to: 'gone' }] }, 10);
  assert.equal(letters.flying.length, 2);
  letters.draw(pen, spot, 500, false);
  assert.ok(pen.drawn > 0);
  letters.draw(pen, spot, 5000, false);
  assert.equal(letters.busy, false);
  letters.sync(null, 0);
  letters.sync({ letters: [{ id: 'more', from: 'a', to: 'b' }] }, 6000);
  letters.draw(pen, spot, 6001, true);
  assert.equal(letters.busy, false);
});

test('the window shows words of agents as text, and turns the switch only where one may act', async () => {
  const posts = [], found = { state: 'mail', trouble: '', computers: [{ name: 'evo', reachable: false, why: 'It is off.' }], damaged: 0, folder: '', people: [ann], messages: [message()] };
  globalThis.fetch = async (url, options) => {
    if (options.method === 'POST') { posts.push([url, JSON.parse(options.body)]); return Response.json(url.endsWith('open') ? { opened: true } : { ...found, state: 'wake' }); }
    return Response.json(found);
  };
  const make = document.createElement;
  document.createElement = (tag) => Object.assign(make(tag), tag === 'dialog' ? { showModal() { this.open = true; } } : {});
  await openMail();
  const box = document.body.all('dialog')[0], keys = box.all('button'), wake = keys.find((b) => b.textContent === SWITCH[2][1]);
  assert.ok(box.textContent.includes('<img src=x onerror=alert(1)>') && box.textContent.includes('<script>alert(2)</script>'));
  assert.equal(box.all('img').length + box.all('script').length, 0);
  assert.match(box.textContent, /evo: It is off\./);
  assert.equal(keys.find((b) => b.textContent === 'Mail').getAttribute('aria-pressed'), 'true');
  wake.send('click');
  await settle();
  assert.deepEqual(posts, [['/api/open', { show: '' }]]);
  allow('token');
  wake.send('click');
  await settle();
  assert.deepEqual(posts[1], ['api/mail/switch', { state: 'wake' }]);
  assert.equal(wake.getAttribute('aria-pressed'), 'true');
});

const ask = (more = {}) => ({ id: 't1', why: 'over', names: ['Ann', 'Cat'], workers: ['a'], since: now - 36e5, left: 0, messages: 9, lines: [{ at: now, from: '<b>Ann</b>', text: '<img src=x onerror=alert(3)>' }], ...more });

test('what has to be decided is said in plain words', () => {
  assert.equal(askWords(ask(), now).line, 'Ann and Cat want to write more');
  assert.match(askWords(ask(), now).whole, /9 messages since 11:00.*1h ago.*nobody is woken/);
  assert.equal(askWords(ask({ why: 'soon', left: 9.2 * 6e4 }), now).line, 'Ann and Cat may write for 10 more minutes');
  assert.match(askWords(ask({ names: ['A', 'B', 'C', 'D', 'E'] }), now).line, /^A, B, C and 2 more want/);
  assert.equal(askWords(ask({ why: 'changed', text: 'It was changed.' }), now).whole, 'It was changed.');
});

test('the yellow bar and one notice of the system for each new thing to decide', () => {
  const notices = [], header = document.createElement('header'), need = document.createElement('button');
  header.append(need);
  globalThis.Notification = Object.assign(function Notice(title, { body }) { notices.push([title, body]); return { addEventListener() {} }; }, { permission: 'granted' });
  const bar = new MailAsks(need);
  assert.equal(bar.sync({ asks: [] }, false), 0);
  assert.equal(bar.node.hidden, true);
  assert.equal(bar.sync({ asks: [ask({ why: 'soon', left: 6e5 })] }, false), 1);
  assert.equal(bar.node.hidden, false);
  assert.equal(bar.sync({ asks: [ask({ why: 'soon', left: 5e5 })] }, false), 0);
  assert.equal(bar.sync({ asks: [ask()] }, false), 1);
  assert.equal(notices.length, 2);
  assert.ok(!notices.flat().join(' ').includes('onerror'));
  document.documentElement.dataset.phone = '1';
  assert.equal(bar.sync({ asks: [ask({ id: 't2' })] }, false), 1);
  assert.equal(notices.length, 2);
  delete document.documentElement.dataset.phone;
  assert.equal(bar.sync({ asks: [ask()] }, true), 1);
  assert.equal(bar.node.hidden, true);
  delete globalThis.Notification;
});

test('threads keep their order, and what you wrote to several is one entry', () => {
  const you = (to, at) => message({ id: `u${to.name}`, at, from: { address: null, kind: 'user', name: 'The user', computer: 'pc', project: null, sure: true }, to, text: 'Stop that', thread: 'one', asks: false });
  const all = [message({ id: 'm9', at: now + 9, thread: 'two' }), you(cat, now + 3), you(ann, now + 2), message({ thread: 'one' })];
  const threads = threadsOf(all);
  assert.deepEqual(threads.map((t) => t.key), ['two', 'one']);
  assert.deepEqual(threads[1].entries.map((e) => e.length), [1, 2]);
  assert.equal(threads[1].people.size, 2);
});

test('letters at the desks: what waits for you comes before what an agent has not read', () => {
  const state = { mail: { unread: { a: 2, b: 1 }, asks: [ask()] } }, desk = lettersAt(() => state, () => ['c'], (id) => (id === 'c' ? { words: 'New answer' } : null));
  assert.deepEqual(desk.mail().sort(), ['a', 'b', 'c']);
  assert.deepEqual(desk.mailFor('a'), { words: 'Its mail waits for you', bad: true });
  assert.deepEqual([desk.mailFor('b').words, desk.mailFor('c').words, desk.mailFor('d')], ['1 letter not read', 'New answer', null]);
});

test('only a page that can act decides and writes, and typed words outlive a new look', async () => {
  const posts = [], talk = { id: 't1', names: [], workers: [], since: now, left: 6e4, messages: 1, lines: [], stopped: false, over: false, why: '' };
  let found = { state: 'mail', minutes: 60, trouble: '', computers: [], damaged: 0, folder: '', people: [ann], messages: [message({ thread: 'm1' })], talks: { m1: talk }, asks: [ask()] };
  globalThis.fetch = async (url, options) => {
    if (options.method === 'POST') { posts.push([url, JSON.parse(options.body)]); return Response.json(url.endsWith('say') ? { said: 'Sent to Cat.', view: found } : found); }
    return Response.json(found);
  };
  await openMail();
  const box = document.body.all('dialog')[0], press = (words) => box.all('button').find((b) => b.textContent === words).send('click'), words = box.all('textarea')[0];
  assert.equal(box.all('img').length, 0);
  assert.match(box.textContent, /written by the agents:/);
  words.value = 'Use 8080';
  found = { ...found, messages: [message({ id: 'm2', at: now + 1, thread: 'm1' }), ...found.messages] };
  await openMail();
  assert.equal(box.all('textarea')[0], words);
  assert.equal(words.value, 'Use 8080');
  press('Another hour');
  await settle();
  press('Stop them');
  await settle();
  press('Send');
  await settle();
  press('15 min');
  await settle();
  assert.deepEqual(posts, [['api/mail/decide', { id: 't1', act: 'more' }], ['api/mail/decide', { id: 't1', act: 'stop' }], ['api/mail/say', { to: [ann.address, cat.address], text: 'Use 8080' }], ['api/mail/switch', { minutes: 15 }]]);
  assert.equal(words.value, '');
});
