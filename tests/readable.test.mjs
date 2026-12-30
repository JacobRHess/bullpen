import test from 'node:test';
import assert from 'node:assert/strict';
import { blocks, told } from '../src/bullpen/static/readable.js';
import { matches } from '../src/bullpen/static/history.js';

const step = (sort, failed = false) => ({ sort, failed });

test('several things it did become one plain sentence', () => {
  assert.equal(told([step('read')]), 'Read a file');
  assert.equal(told([step('read'), step('read'), step('search'), step('found'), step('test')]), 'Read 2 files, searched the files 2 times and ran a test or check');
  assert.equal(told([step('edit'), step('run', true)]), 'Changed a file. One more step did not work');
  assert.equal(told([step('run', true), step('run', true)]), 'Tried 2 steps that did not work');
  assert.equal(told([step('say'), step('say')]), 'Answered 2 times');
  assert.equal(told([step(undefined), step('never heard of')]), 'Ran 2 commands');
});

test('Markdown is split into blocks and nothing is lost', () => {
  const text = '# Title\nFirst line\nsecond line\n\n- one\n  more\n- two\n\n3. three\n\n```js\n# not a title\n\n- not a list\n```\nEnd';
  assert.deepEqual(blocks(text), [
    { tag: 'h4', text: 'Title' }, { tag: 'p', text: 'First line\nsecond line' }, { tag: 'ul', items: ['one\nmore', 'two'], first: 1 },
    { tag: 'ol', items: ['three'], first: 3 }, { tag: 'pre', text: '# not a title\n\n- not a list' }, { tag: 'p', text: 'End' }]);
  assert.deepEqual(blocks('```\nnever closed'), [{ tag: 'pre', text: 'never closed' }]);
  assert.deepEqual(blocks(''), []);
});

test('a search looks at name, project, tool and summary', () => {
  const m = { title: 'Fix the till', project: 'shop', tool: 'codex', summary: null };
  assert.ok(matches(m, 'TILL codex') && matches(m, '') && matches(m, ' shop '));
  assert.ok(!matches(m, 'till garden'));
});
