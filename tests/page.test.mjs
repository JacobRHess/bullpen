import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

// office.js and manager.js need a real page. These only notice when a merge loses one of these lines, which has
// happened. What they do is tried in Chrome.
const read = (name) => readFileSync(new URL(`../src/bullpen/static/${name}`, import.meta.url), 'utf8').replaceAll('\r\n', '\n');
const office = read('office.js'), manager = read('manager.js'), css = read('style.css');
const body = (source, name) => source.match(new RegExp(`function ${name}\\([^]*?\\n}\\n`))[0];

test('an agent dropped on the manager or the loudspeaker is handed over', () => {
  assert.match(body(office, 'letGo'), /if \(desk\) visit\(desk, who\.w\);/);
});

test('a helper with a lead makes its trips at that desk', () => {
  assert.match(office, /if \(homeOf\(c\.w\)\) return through\(c, beside\(seat\), restAt\(c\.w\)\);/);
});

test('Release says so when the server is lost', () => {
  assert.match(office, /if \(!plan \|\| offline\) return released\('Nobody came out'/);
});

test('words typed while the manager is busy are kept, with a reason', () => {
  assert.match(body(manager, 'sayTo'), /'Not sent yet\. The manager is still busy/);
  assert.match(body(manager, 'drawManager'), /panel\.lost \? 'Out of contact'/);
});

test('the reports never push the list of agents away', () => {
  assert.match(css, /#list \{ flex: 1 0 200px;/);
  assert.match(css, /#foot \{ flex: 0 1 auto;/);
  assert.match(css, /#shelf:has\(> \[open\]\) \{ height: 36vh;/);
});

test('a fault is one line that opens, and an open agent does not hide it', () => {
  const html = read('index.html'), at = html.indexOf('id="problem"');
  assert.match(html, /id="problem" role="alert" hidden><details><summary>/);
  assert.ok(at > html.indexOf('id="foot"') && at < html.indexOf('id="shelf"'));
  assert.match(css, /\.thinking #shelf \{ display: none; \}/);
  assert.match(body(read('panel.js'), 'updateProblem'), /hidden = !\(offline \|\| errors\.length\)/);
  assert.doesNotMatch(body(read('panel.js'), 'updateProblem'), /innerHTML/);
});

test('every way in from the panel is a button with a word on it', () => {
  const html = read('index.html');
  for (const [id, words] of [['ask-manager', 'Ask the manager'], ['loudspeaker', 'Loudspeaker'], ['meeting', 'Meeting'], ['council', 'Council'], ['new-project', 'New project'], ['graphs-key', 'Computers'], ['sound', 'Sound off']]) {
    assert.equal(html.match(new RegExp(`<button[^>]*id="${id}"[^]*?</button>`))[0].replace(/<[^>]*>/g, ''), words);
  }
});

test('an agent let go over the Memorizer has to be let go, not thrown', () => {
  assert.match(body(office, 'letGo'), /memorizer\.over\(grab\) && Math\.hypot\(vx, vy\) < THROWN/);
  assert.match(office, /meets: inMeeting,/);
});

test('an agent dropped on the council is told why not', () => {
  assert.match(body(office, 'pull'), /council\.over\(p\) \? 'council'/);
  assert.match(office, /what === 'council' \? `\$\{worker\.name\} cannot sit on the council/);
});

test('a thought bubble never keeps an agent from being picked up', () => {
  assert.match(office, /fingers\.size === 1 && !offline \? someoneAt\(p\) : null/);
});

test('Release on a page that can only look releases nobody, and opens the page that can', () => {
  assert.match(office, /if \(!mayAct\(\)\) return openActing\(\)\.then\(\(why\) => released\('Nobody came out', /);
});

test('Escape closes a panel also when the pressed button took the focus with it', () => {
  assert.match(body(manager, 'dock'), /document\.activeElement !== document\.body\) return;/);
  assert.match(body(manager, 'close'), /removeEventListener\('keydown', escape/);
});

test('words typed while the manager is busy are looked at for a stop', () => {
  assert.match(body(manager, 'sayTo'), /return hush\(panel, typed\);/);
});

test('after a typed stop the order can be put back, not the word stop', () => {
  assert.match(body(manager, 'drawFailure'), /t\.kind !== 'stop'/);
});

test('an open agent leaves the room to its conversation, on a phone all of it', () => {
  const talk = read('talk.css');
  assert.match(read('index.html'), /phone\.css/);
  assert.match(read('phone.css'), /body\.thinking:not\(\.mapping\) main \{ position: absolute;[^}]*visibility: hidden;/);
  assert.match(talk, /#brain\[data-tab=chat\] \.talk \{ flex: 1 1 0; \}/);
  assert.match(talk, /\.talk-log \{ flex: 1 1 0;/);
  assert.match(talk, /body\.thinking aside > header > :not\(#desk-note\)/);
});
