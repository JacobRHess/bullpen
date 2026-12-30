import assert from 'node:assert/strict';
import { test } from 'node:test';
import { characterPixels } from '../src/bullpen/static/characters.js';
import { dealColours, dressed, teamColour } from '../src/bullpen/static/teams.js';

const lead = (id, kind = 'claude') => ({ id, kind });

test('leads have colours of their own and keep them while others come and go', () => {
  const all = Array.from({ length: 16 }, (_, i) => lead(`l${i}`));
  dealColours(all);
  assert.equal(new Set(all.map((w) => teamColour(w.id))).size, 16);
  const kept = teamColour('l5');
  dealColours([lead('new', 'codex'), ...all.slice(5)]);
  assert.equal(teamColour('l5'), kept);
  assert.equal(dressed('l5').accent, kept);
  assert.ok(!all.slice(5).some((w) => teamColour(w.id) === teamColour('new')));
});

test('subagents and services get no team of their own', () => {
  dealColours([lead('boss'), { id: 'sub', kind: 'claude', parent: 'boss' }, lead('models', 'ollama')]);
  assert.ok(teamColour('boss'));
  assert.equal(teamColour('sub'), undefined);
  assert.equal(teamColour('models'), undefined);
  assert.ok(dressed('models').accent);
});

test('every lead wears its team colour, awake and asleep, and keeps its own hat', () => {
  for (const kind of ['claude', 'codex', 'opencode']) {
    dealColours([lead('a', kind), lead('b', kind)]);
    for (const pose of ['stand', 'asleep']) for (const id of ['a', 'b']) {
      const look = dressed(id), { data } = characterPixels({ kind, look, dir: 'n', pose });
      assert.ok(data.filter((c) => look.team.slice(0, 4).includes(c)).length > 100, `${kind} ${pose}`);
    }
  }
});
