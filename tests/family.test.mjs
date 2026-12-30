import assert from 'node:assert/strict';
import { test } from 'node:test';
import { topLead, under } from '../src/bullpen/static/family.js';

const w = (id, parent) => ({ id, parent });

test('a team lists everyone below its lead, and each knows who is at the top', () => {
  const all = [w('boss'), w('a', 'boss'), w('b', 'a'), w('c', 'boss'), w('other'), w('lost', 'gone')];
  assert.deepEqual(under(all, 'boss').map((x) => x.id), ['a', 'b', 'c']);
  assert.equal(topLead(all, all[2]).id, 'boss');
  assert.equal(topLead(all, all[5]).id, 'lost');
});

test('parents that form a ring end instead of hanging the page', () => {
  const ring = [w('a', 'c'), w('b', 'a'), w('c', 'b'), w('self', 'self')];
  assert.deepEqual(under(ring, 'a').map((x) => x.id), ['b', 'c']);
  assert.deepEqual(under(ring, 'self'), []);
  assert.ok(['a', 'b', 'c'].includes(topLead(ring, ring[1]).id));
  assert.equal(topLead(ring, ring[3]).id, 'self');
});
