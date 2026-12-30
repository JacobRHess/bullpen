import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { element } from './page.mjs';

const { FamilyMap } = await import('../src/bullpen/static/map.js');
const { updatePanel } = await import('../src/bullpen/static/panel.js');

const w = (id, parent, more = {}) => ({ id, name: `Name of ${id}`, kind: 'claude', state: 'working', activity: 'Reading files', since: 1000, detail: { started: 1000 }, ...(parent && { parent }), ...more });
const family = () => [w('lead'), w('a', 'lead'), w('b', 'lead'), w('b0', 'b')];
const maps = [];
// They all listen to the keys of the one page.
afterEach(() => { for (const map of maps.splice(0)) map.close(); });
function mapOf(workers) {
  const picked = [], map = new FamilyMap(element('main'), { onPick: (id) => picked.push(id), onToggle() {}, live: () => ({ now: 60e3, offline: false }), report: (where, error) => { throw error; } });
  maps.push(map);
  map.observe(workers, []);
  return Object.assign(map, { list: picked });
}
const shown = (map) => map.members.map((n) => n.id).sort();

test('a map goes on with the family of the lead when the one it was opened on joins it', () => {
  const map = mapOf([...family(), w('crew:1', 'manager')]);
  map.open('crew:1');
  assert.deepEqual(shown(map), ['crew:1']);
  const before = map.chart.at.get('crew:1').x - map.camera.x;
  map.observe([...family(), w('crew:1', 'manager', { helps: 'lead' })], []);
  assert.deepEqual(shown(map), ['a', 'b', 'b0', 'crew:1', 'lead']);
  assert.equal(map.focus, 'crew:1');
  assert.match(map.caption.textContent, /Name of lead, 4 chudlings/);
  assert.equal(map.chart.at.get('crew:1').x - map.camera.x, before);
});

test('the way back from the whole office still finds somebody who joined a lead meanwhile', () => {
  const map = mapOf([...family(), w('crew:1', 'manager')]);
  map.open('crew:1');
  map.scope.send('click');
  map.observe([...family(), w('crew:1', 'manager', { helps: 'lead' })], []);
  map.scope.send('click');
  assert.deepEqual(shown(map), ['a', 'b', 'b0', 'crew:1', 'lead']);
});

test('the map of somebody who is gone says so instead of showing the whole office', () => {
  const map = mapOf(family());
  for (const already of [false, true]) {
    if (already) map.open();
    map.open('gone');
    assert.deepEqual(shown(map), []);
    assert.match(map.caption.textContent, /has left the office/);
    map.scope.send('click');
    assert.deepEqual(shown(map), ['a', 'b', 'b0', 'lead']);
    map.close();
  }
});

test('a click in the office opens the map each time, and closes the brain only of one without a family', () => {
  const map = mapOf([...family(), w('alone')]);
  assert.deepEqual(map.clicked('lead', null), { read: 'lead', team: true });
  assert.deepEqual(map.clicked('lead', 'lead'), { read: 'lead', team: true });
  assert.deepEqual(map.clicked('alone', null), { read: 'alone', team: false });
  assert.deepEqual(map.clicked('alone', 'alone'), { read: null, team: false });
});

test('the wheel keeps the place under the pointer, however fast it turns', () => {
  const map = mapOf(family()), at = { clientX: 620, clientY: 300 };
  map.open();
  map.resize();
  map.aim();
  Object.assign(map.camera, map.goal);
  const before = map.toMap(at);
  for (let i = 0; i < 6; i++) {
    map.canvas.send('wheel', { deltaY: -120, deltaMode: 0, ...at });
    // Part of the way, as the next notch comes before the map is there.
    for (const key of ['x', 'y', 'scale']) map.camera[key] += (map.goal[key] - map.camera[key]) * 0.2;
  }
  Object.assign(map.camera, map.goal);
  const after = map.toMap(at);
  assert.ok(map.goal.scale > 3);
  assert.ok(Math.abs(after.x - before.x) < 2 && Math.abs(after.y - before.y) < 2, `slid by ${after.x - before.x}, ${after.y - before.y}`);
});

// As in index.html.
document.getElementById('need').append(element('b'), element('span'));
const fault = element('details');
fault.append(element('summary'), element('p'));
document.getElementById('problem').append(fault);
document.getElementById('usage').append(element('summary'), element('div'));

test('the panel names who needs you, and a fault is one line with the rest inside', () => {
  const state = { at: 60e3, workers: [w('a', undefined, { state: 'waiting', name: '<b>Pay</b>' }), w('b', undefined, { state: 'waiting' }), w('c')], memories: [], usage: [], errors: {}, topics: [], gpu: null, gpu_silent: false };
  const need = document.getElementById('need'), problem = document.getElementById('problem');
  const show = (more = {}) => updatePanel(state, { selected: null, offline: false, trouble: '', onSelect() {}, onFrameRoom() {}, home: () => null, memorizer: { plate: () => '' }, ...more });
  show();
  assert.deepEqual([need.hidden, need.firstChild.textContent, need.lastChild.textContent, problem.hidden], [false, '2 need you', '<b>Pay</b>, Name of b', true]);
  state.errors = { 'some thoughts': 'It is locked', Codex: 'No answer' };
  show();
  assert.equal(problem.hidden, false);
  assert.equal(fault.firstChild.textContent, "Can't read some thoughts, and 1 more");
  assert.equal(fault.lastChild.textContent, 'some thoughts: It is locked\nCodex: No answer');
  show({ offline: true, trouble: 'Lost contact.' });
  assert.equal(problem.hidden, false);
  assert.equal(fault.firstChild.textContent, 'Lost contact.');
  assert.match(fault.lastChild.textContent, /^This is how it looked at/);
  [state.errors, state.workers] = [{}, [w('c')]];
  show();
  assert.deepEqual([need.hidden, problem.hidden], [true, true]);
});

test('Escape in a brain leads back to the map while it is open, else to the staff list', () => {
  const state = { at: 60e3, workers: [w('lead')], memories: [], usage: [], errors: {}, topics: [], gpu: null, gpu_silent: false }, canvas = element('canvas');
  let selected = 'lead', home = canvas;
  const show = () => updatePanel(state, { selected, offline: false, trouble: '', onSelect: (id) => { selected = id; show(); }, onFrameRoom() {}, home: () => home, memorizer: { plate: () => '', about: () => ({}) } });
  globalThis.fetch = () => new Promise(() => {});
  show();
  document.send('keydown', { key: 'Escape' });
  assert.equal(selected, null);
  assert.equal(document.activeElement, canvas);
  [selected, home] = ['lead', null];
  show();
  document.send('keydown', { key: 'Escape' });
  assert.equal(document.activeElement.dataset.id, 'lead');
});
