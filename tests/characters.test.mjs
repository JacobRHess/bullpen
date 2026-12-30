import assert from 'node:assert/strict';
import { test } from 'node:test';
import { actOf, characterPixels, lookFor } from '../src/bullpen/static/characters.js';
import { CAST_OTHER } from '../src/bullpen/static/cast-other.js';

const KINDS = ['claude', 'claude-desktop', ...Object.keys(CAST_OTHER)];

test('nobody asleep can be mistaken for somebody at work, whoever they are and whatever they wear', () => {
  for (const kind of KINDS) for (let i = 0; i < 12; i++) {
    const look = lookFor(`person${i}`), draw = (pose, frame) => characterPixels({ kind, look, dir: 'n', pose, frame });
    const nap = draw('asleep', 0);
    for (const pose of ['type', 'sit']) {
      const other = draw(pose, 0), area = nap.data.filter(Boolean).length;
      const changed = nap.data.filter((c, at) => c !== other.data[at]).length;
      assert.ok(changed > area * 0.3, `${kind}, look ${i}: ${changed} of ${area} pixels differ from ${pose}`);
    }
    assert.notDeepEqual(draw('asleep', 1).data, nap.data);
  }
});

test('a sleeper rests on two whole arms', () => {
  for (const kind of KINDS) {
    const nap = characterPixels({ kind, look: lookFor('a'), dir: 'n', pose: 'asleep' }), row = 28;
    for (let x = 11; x < 29; x++) assert.ok(nap.get(x, row), `${kind} has a hole at ${x},${row}`);
  }
});

const watch = (who, seconds, beat, gap = 100) => {
  const seen = new Set();
  for (let ms = 0; ms < seconds * 1000; ms += gap) seen.add(actOf({ look: lookFor(who), ...beat(ms) }, ms));
  return seen;
};

test('someone idle blinks, looks about and has a sip, and one who works stops to think', () => {
  assert.deepEqual(watch('sitter', 30, (ms) => ({ dir: 's', pose: 'sit', frame: Math.floor(ms / 1250) % 2 })), new Set([null, 'blink', 'look0', 'look1', 'mug', 'sip']));
  assert.deepEqual(watch('worker', 30, (ms) => ({ dir: 'n', pose: 'type', frame: Math.floor(ms / 166) % 2 })), new Set([null, 'think']));
  assert.deepEqual(watch('leaner', 40, (ms) => ({ dir: 's', pose: 'lean', frame: Math.floor(ms / 2000) % 2 })), new Set([null, 'stretch']));
});

test('a picture that stands still, and a portrait drawn now and then, stay as they are', () => {
  for (const pose of ['sit', 'type', 'lean', 'raise']) assert.deepEqual(watch(`still ${pose}`, 40, () => ({ dir: 's', pose, frame: 0 })), new Set([null]));
  assert.deepEqual(watch('portrait', 60, () => ({ dir: 's', pose: 'stand', frame: 0 }), 1000), new Set([null]));
});

test('whoever needs you waves a hand that moves, clear of the edge', () => {
  for (const kind of KINDS) {
    const [a, b] = [0, 1].map((frame) => characterPixels({ kind, look: lookFor('a'), dir: 's', pose: 'raise', frame }));
    let moved = 0;
    for (let y = 0; y < 26; y++) for (let x = 28; x < 40; x++) moved += a.get(x, y) !== b.get(x, y) ? 1 : 0;
    assert.ok(moved > 30, `${kind}: ${moved}`);
  }
});
