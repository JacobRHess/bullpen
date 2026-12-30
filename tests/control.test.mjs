import assert from 'node:assert/strict';
import test from 'node:test';
import './page.mjs';

const { allow } = await import('../src/bullpen/static/post.js');
const { ControlView, gb, loadWords, modelWords, programWords, span } = await import('../src/bullpen/static/control.js');
const GB = 2 ** 30;
const settle = () => new Promise((done) => { let n = 6; const go = () => (n-- ? setImmediate(go) : done()); go(); });

const program = (more) => ({ key: 'comfyui', name: 'ComfyUI', about: 'Makes pictures.', state: 'on', for: 7200, memory: GB, acts: ['stop', 'restart'], kept: false, ...more });
const evo = (more) => ({ slug: 'evo', name: 'EVO', known: true, trouble: '', at: 1000, programs: [program()], models: [{ name: '<b>fast</b>', size: 34 * GB, loaded: null, busy: false, fit: { can: false, words: 'It does not fit.', go: [] } }], agents: [], chip: { load: { busy: 3, used: GB, total: 120 * GB }, memory: null, uses: ['Nobody.'], waits: [] }, comfy: { running: 1, waiting: 2 }, holds: 9 * GB, elsewhere: [], tools: { claude: 'yes', codex: 'out', opencode: 'no' }, projects: ['work'], desks: [], errors: [], ...more });

function serve(view) {
  const asked = [];
  globalThis.fetch = async (url, options) => {
    if (!options?.method) return Response.json(view.data);
    asked.push([url, JSON.parse(options.body), options.headers]);
    const answer = view.answer(JSON.parse(options.body));
    return Response.json(answer, { status: answer.result === 'ok' ? 200 : 409 });
  };
  return asked;
}
const find = (node, words) => node.all('button').find((b) => b.textContent === words);

test('sizes and times are said in plain words, and what is unknown is said to be', () => {
  assert.equal(gb(23 * GB), '23 GB');
  assert.equal(gb(GB / 4), '256 MB');
  assert.deepEqual([span(20), span(600), span(7200), span(3 * 86400)], ['under a minute', '10 min', '2 hours', '3 days']);
  const loaded = { left: null, memory: 20 * GB, chip: 12 * GB };
  const words = modelWords({ loaded, busy: null });
  assert.match(words, /8\.0 GB of it outside the graphics chip/);
  assert.match(words, /cannot see until when/);
  assert.match(words, /cannot see whether it is answering/);
  assert.match(modelWords({ loaded: { ...loaded, left: 1e9 }, busy: true }), /stays until you unload it, answering now/);
  assert.equal(programWords(program({ state: 'off', for: null, memory: 5 })), '');
  assert.match(loadWords({ load: null, memory: null }), /cannot read the graphics chip/);
});

test('a page that can only look has no buttons that act', async () => {
  serve({ data: { computers: [evo()], log: [] } });
  const view = new ControlView();
  view.start();
  await settle();
  view.stop();
  assert.equal(find(view.computers, 'Stop'), undefined);
  assert.equal(view.only.hidden, false);
  assert.match(view.computers.textContent, /<b>fast<\/b>/, 'a name is only text');
});

test('a question is shown under its program, and only a second press goes on', async () => {
  allow('its-token');
  const server = { data: { computers: [evo()], log: [] }, answer: ({ sure }) => (sure ? { result: 'ok', doing: 'd1' } : { result: 'ok', ask: { id: 'q1', words: 'Stop ComfyUI? It is making a picture.' } }) };
  const asked = serve(server), view = new ControlView();
  view.start();
  await settle();
  assert.ok(find(view.computers, 'Clear its queue (2)') && find(view.computers, 'Stop its job'));
  assert.equal(find(view.computers, 'Load').disabled, true);
  find(view.computers, 'Stop').send('click');
  await settle();
  assert.match(view.computers.textContent, /It is making a picture/);
  assert.equal(find(view.computers, 'Stop'), undefined);
  server.data = { computers: [evo()], log: [{ id: 'd1', at: 1, words: 'Stop ComfyUI on the EVO', by: 'button', state: 'doing', result: '', computer: 'evo', what: 'comfyui' }] };
  find(view.computers, 'Yes, do it').send('click');
  await settle();
  assert.deepEqual(asked.map(([, body]) => body), [{ computer: 'evo', act: 'stop', what: 'comfyui' }, { computer: 'evo', act: 'stop', what: 'comfyui', sure: 'q1' }]);
  assert.equal(asked[0][2]['X-Bullpen-Token'], 'its-token');
  assert.match(view.computers.textContent, /under way/);
  assert.equal(find(view.computers, 'Stop'), undefined, 'not twice while it is being done');
  server.data = { computers: [evo()], log: [{ ...server.data.log[0], state: 'failed', result: 'Did not stop: it is active again.', ended: Date.now() }] };
  await view.ask();
  view.stop();
  assert.match(view.computers.textContent, /Did not stop/);
  assert.match(view.log.textContent, /Not done\. Did not stop/);
});

test('why nothing was done is said, and "Leave it" takes the question away', async () => {
  const server = { data: { computers: [evo()], log: [] }, answer: () => ({ result: 'rejected', message: 'EVO does not answer.' }) };
  serve(server);
  const view = new ControlView();
  view.start();
  await settle();
  find(view.computers, 'Restart').send('click');
  await settle();
  assert.match(view.computers.textContent, /EVO does not answer/);
  server.answer = () => ({ result: 'ok', ask: { id: 'q', words: 'Sure?' } });
  find(view.computers, 'Restart').send('click');
  await settle();
  find(view.computers, 'Leave it').send('click');
  view.stop();
  assert.ok(find(view.computers, 'Restart'));
});

test('a computer that is off keeps what was seen of it, with the time', async () => {
  serve({ data: { computers: [evo({ trouble: 'EVO does not answer.' }), { slug: 'x', name: 'X', known: false, trouble: '', at: null }], log: [] } });
  const view = new ControlView();
  view.start();
  await settle();
  view.stop();
  assert.match(view.computers.textContent, /EVO does not answer\. This was seen at/);
  assert.match(view.computers.textContent, /XLooking/);
});
