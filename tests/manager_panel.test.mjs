import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { EXAMPLES, checkText, describe, distinctNames, freshFrom, goingWords, isOver, limitFor, tally, toldWhat, visible } from '../src/bullpen/static/manager.js';
import { hearer } from '../src/bullpen/static/family.js';

const item = (result, more = {}) => ({ id: 'claude:a:1', name: 'A', result, message: '', reply: null, replyDone: false, ...more });

test('only a finished reply counts as replied', () => {
  assert.equal(describe(item('sent', { reply: 'Done.', replyDone: true })).words, 'Replied');
  assert.match(describe(item('sent', { reply: 'Looking' })).words, /still working/);
  assert.match(describe(item('sent')).words, /No reply yet/);
  const none = describe(item('sent', { replyDone: true, message: 'The turn was stopped.' }));
  assert.equal(none.tone, 'warn');
  assert.match(none.words, /no reply to show\. The turn was stopped\./);
});

test('skipped and unconfirmed are never worded as delivered', () => {
  assert.match(describe(item('skipped', { message: 'It is busy.', replyDone: true })).words, /nothing was sent\. It is busy\./);
  assert.match(describe(item('unconfirmed')).words, /Could not confirm/);
});

test('an unknown result is an error, not a guess', () => {
  assert.throws(() => describe(item('delivered')), /Unknown result: delivered/);
});

test('the tally counts every item once', () => {
  const items = [item('sending'), item('sent'), item('sent', { reply: 'x', replyDone: true }), item('sent', { replyDone: true }), item('queued'), item('unconfirmed'), item('skipped', { replyDone: true })];
  assert.equal(tally(items), '1 sending, 1 replied, 1 yet to reply, 1 without a reply, 1 queued, 1 not confirmed, 1 skipped');
});

test('a message is over only when nothing more can come', () => {
  assert.equal(isOver(undefined), false);
  assert.equal(isOver({ items: [item('sent', { reply: 'x' })] }), false);
  assert.equal(isOver({ items: [item('skipped', { replyDone: true })] }), true);
});

test('text limits match the server', () => {
  assert.match(checkText(' \n '), /first/);
  assert.equal(checkText('x'.repeat(4000)), '');
  assert.match(checkText('x'.repeat(4001)), /4001/);
  const python = readFileSync(new URL('../src/bullpen/manager/broadcast.py', import.meta.url), 'utf8');
  const claude = Number(python.match(/^MAX_CLAUDE_TEXT = (\d+)$/m)[1]);
  assert.equal(limitFor([{ id: 'codex:a' }]), 4000);
  assert.equal(limitFor([{ id: 'codex:a' }, { id: 'claude:a:1' }]), claude);
  assert.equal(checkText('x'.repeat(claude), claude), '');
  assert.match(checkText('x'.repeat(claude + 1), claude), /801 .* at most 800 into Claude Code/);
});

test('agents with the same name can be told apart', () => {
  const names = distinctNames([{ id: 'claude:a:11111', name: 'Same' }, { id: 'claude:b:22222', name: 'Same' }, { id: 'claude:c:3', name: 'Other' }]);
  assert.deepEqual([...names.values()], ['Same (id ends in 1111)', 'Same (id ends in 2222)', 'Other']);
  assert.equal(distinctNames([{ id: 'codex:x-9', name: 'Same' }], [{ id: 'codex:x-9', name: 'Same' }]).get('codex:x-9'), 'Same');
  const alike = distinctNames([{ id: 'claude:a:11111', name: 'Same' }, { id: 'claude:b:21111', name: 'Same' }]);
  assert.deepEqual([...alike.values()], ['Same (id ends in 11111)', 'Same (id ends in 21111)']);
  assert.match(distinctNames([{ id: 'codex:x-9', name: 'Same' }], [{ id: 'codex:y-8', name: 'Same' }]).get('codex:x-9'), /id ends in/);
});

test('waiting, stopped and refused messages are never worded as delivered', () => {
  assert.equal(describe(item('waiting')).words, 'Not sent yet');
  assert.match(describe(item('cancelled', { message: 'Stopped before it was sent.' })).words, /^Not sent\./);
  assert.match(describe(item('rejected', { message: 'Only its lead.' })).words, /nothing was sent\. Only its lead\./);
});

test('told counts only what arrived', () => {
  assert.equal(toldWhat([item('waiting'), item('sent')]), 'Telling 2 agents');
  assert.equal(toldWhat([item('sent'), item('queued')]), 'Told 2 agents');
  assert.equal(toldWhat([item('sent'), item('skipped'), item('unconfirmed')]), 'Told 1 of 3 agents');
  assert.equal(toldWhat([item('cancelled')]), 'Told nobody');
  assert.equal(toldWhat([item('unconfirmed')]), 'Told nobody for certain');
});

test('hidden and reordering characters are shown, line breaks and joiners stay', () => {
  assert.equal(visible('a\u202Eb\u200Bc\u0007'), 'a\ufffdb\ufffdc\ufffd');
  assert.equal(visible('a\n\tb\u200dc'), 'a\n\tb\u200dc');
});

test('a message that waits for somebody busy is told apart from one on its way', () => {
  const later = item('waiting', { message: 'It is working.', cancel: 'x' });
  assert.equal(describe(later).words, 'Not sent yet. It is working.');
  assert.equal(tally([later, item('waiting'), item('sent')]), '1 sending, 1 waiting until free, 1 yet to reply');
  assert.equal(toldWhat([later]), '1 agent will hear it when free');
  assert.equal(toldWhat([later, item('sent')]), 'Told 1 of 2 agents, 1 will hear it when free');
  assert.equal(isOver({ items: [later] }), false);
});

test('the box under a brain reaches the agent or its lead, and nobody else', () => {
  const lead = { id: 'claude:a:1' }, sub = { id: 'claude-sub:s', parent: lead.id }, small = { id: 'claude-sub:t', parent: sub.id };
  const released = { id: 'crew:1', parent: 'manager', helps: lead.id }, app = { id: 'copilot:1' }, all = [lead, sub, small, released, app];
  assert.equal(hearer(lead, all), lead);
  assert.equal(hearer(sub, all), lead);
  assert.equal(hearer(small, all), lead);
  for (const nobody of [released, app, { id: 'comfyui:8188' }]) assert.equal(hearer(nobody, all), null);
  assert.equal(hearer(lead, []), null);
});

test('an example never names a real agent, only a place to fill in', () => {
  const all = EXAMPLES.flatMap(([, words]) => words);
  assert.equal(all.length, 12);
  assert.deepEqual([...new Set(all.join(' ').match(/\[[^\]]+\]/g))], ['[name]', '[project]']);
});

test('the line over the box says what is about to start or goes on, and what the press does', () => {
  assert.deepEqual(goingWords({ what: 'council', in: 7 }), { words: 'The council starts in about 7 seconds', press: 'Call it off' });
  assert.deepEqual(goingWords({ what: 'meeting', in: 1 }), { words: 'The meeting starts in about 1 second', press: 'Call it off' });
  assert.deepEqual(goingWords({ what: 'council', in: null }), { words: 'The council is going on', press: 'Stop it' });
});

test('the chat goes to the words the user typed, also when the answer came in with them', () => {
  const turns = [{ id: 'a', who: 'you' }, { id: 'b', who: 'manager' }, { id: 'c', who: 'you' }, { id: 'd', who: 'manager' }];
  assert.equal(freshFrom(turns, 'b'), 2);
  assert.equal(freshFrom(turns, 'c'), null);
  assert.equal(freshFrom(turns.slice(0, 1), undefined), 0);
  assert.equal(freshFrom([], undefined), null);
});
