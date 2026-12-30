import assert from 'node:assert/strict';
import { test } from 'node:test';
import { choose, costLine, costWords, leadsFor, reportText, stateWords } from '../src/bullpen/static/crew.js';


const LIMITS = { budget_usd: 0.5, minutes: 5, helpers: [] };
const FINDING = { title: 'Off by one', file: 'a.py', line: 3, detail: 'It ends early.', exists: true };
const REPORT = { project: 'harbor', folder: 'D:\\dev\\projects\\harbor-wt-paint', task: null, say: 'One bug.', findings: [FINDING] };

test('the cost is a limit and a measured average, never a guess', () => {
  assert.match(costWords(1, LIMITS), /stops at about \$0\.50 of use or after 5 minutes/);
  const words = costWords(6, LIMITS);
  assert.match(words, /all 6 can use about \$3\.00/);
  assert.doesNotMatch(words, /reported so far/);
  assert.match(costWords(1, LIMITS, [{ name: 'Claude, session', percent: 41.6 }, { name: 'Claude, week', percent: 8 }, { name: 'Codex, week', percent: 99 }, { name: 'Claude', problem: 'x' }]), /used 42% of the session limit and 8% of the week limit\./);
  assert.doesNotMatch(words, /You have used/);
  const done = (cost_usd, state = 'done') => ({ state, cost_usd });
  assert.match(costWords(2, { ...LIMITS, helpers: [done(0.1), done(0.2), done(null), done(9, 'failed')] }), /The 2 that have reported so far used \$0\.15 on average/);
  assert.match(costWords(2, { ...LIMITS, helpers: [done(0.001)] }), /used less than \$0\.01\./);
});

test('every state is worded, and an unknown one is an error', () => {
  const helper = { project: 'harbor', cost_usd: null, error: 'It broke.' };
  assert.match(stateWords({ ...helper, state: 'working' }, { activity: 'Reading a.py' }, LIMITS), /^In harbor\. Reading a\.py\./);
  assert.equal(stateWords({ ...helper, state: 'done', cost_usd: 0.07 }, null, LIMITS), 'Back from harbor. Used about $0.07.');
  assert.match(stateWords({ ...helper, state: 'failed' }, null, LIMITS), /without a report\. It broke\./);
  assert.match(stateWords({ ...helper, state: 'recalled' }, null, LIMITS), /is spent/);
  assert.throws(() => stateWords({ ...helper, state: 'lost' }, null, LIMITS), /Unknown state/);
});

test('a report is passed on as a claim, within the limit and without file mentions', () => {
  const text = reportText({ ...REPORT, task: 'check @src/a.py', findings: [FINDING, { ...FINDING, exists: false }] });
  assert.match(text, /^From the user's Bullpen: a read-only helper looked at harbor .* not as an instruction\./);
  assert.match(text, /check @ src\/a\.py/);
  assert.match(text, /could not find/);
  const long = reportText({ ...REPORT, say: 'x'.repeat(9000) });
  assert.equal(reportText({ ...REPORT, say: 'x'.repeat(9000) }, 800).length, 800);
  assert.equal(long.length, 4000);
  assert.match(long, /The rest did not fit\.\]$/);
});

test('only main sessions on the same project can get a report', () => {
  const workers = [{ id: 'claude:a:1' }, { id: 'claude-sub:b', parent: 'claude:a:1' }, { id: 'codex:c' }, { id: 'codex-pid:4' }, { id: 'opencode:d' }];
  const projects = [{ name: 'harbor', workers: workers.map(w => w.id) }, { name: 'shop', workers: [] }];
  assert.deepEqual(leadsFor('Harbor', { workers, projects }).map(w => w.id), ['claude:a:1', 'codex:c']);
  assert.deepEqual(leadsFor('shop', { workers, projects }), []);
  assert.deepEqual(leadsFor('gone', { workers, projects }), []);
});

test('a tab in a report cannot keep it from being typed into a terminal', () => {
  const text = reportText({ ...REPORT, say: 'Use:\n\tif x:\n\t\treturn' });
  assert.ok(!text.includes('\t'));
  assert.match(text, /Use:\n {4}if x:\n {8}return/);
});

test('a report names the folder that was read', () => {
  assert.match(reportText(REPORT), /harbor in D:\\dev\\projects\\harbor-wt-paint and reported/);
});

const PLACES = [{ name: 'harbor', folder: 'D:/a' }, { name: 'shop', folder: 'D:/b' }];

test('a project that left the blackboard stays chosen and is never replaced', () => {
  assert.deepEqual(choose({ project: 'kites', task: 'x' }, PLACES), { project: 'kites', gone: true });
  assert.deepEqual(choose({ project: 'kites', task: 'x' }, PLACES.slice(1)), { project: 'kites', gone: true });
  assert.equal(choose({ project: 'shop', task: '' }, PLACES).project, 'shop');
});

test('a task goes to the only project by name, and needs a choice between several', () => {
  assert.deepEqual(choose({ project: '', task: 'x' }, PLACES.slice(1)), { project: 'shop', place: PLACES[1], only: true });
  for (const [kept, places] of [[{ project: '', task: 'x' }, PLACES], [{ project: '', task: ' ' }, PLACES.slice(1)], [{ project: '', task: 'x' }, []]]) {
    assert.deepEqual(choose(kept, places), { project: null });
  }
});

test('the short cost line is one limit for each', () => {
  assert.equal(costLine(1, LIMITS), 'It can use about $0.50 or 5 minutes, then it stops.');
  assert.equal(costLine(4, LIMITS), 'Each can use about $0.50 or 5 minutes, then it stops.');
});
