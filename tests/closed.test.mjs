import assert from 'node:assert/strict';
import { test } from 'node:test';
import './page.mjs';

const { showClosed } = await import('../src/bullpen/static/closed.js');
document.querySelector = () => document.body;
const card = () => document.body.children.at(-1), link = () => card().all('a')[0], shown = (n) => n.all('p').filter((p) => !p.hidden).map((p) => p.textContent).join(' ');

test('a page whose Bullpen is gone leads to the address that stays, and hands nothing over', () => {
  showClosed(true, 8770, false);
  assert.equal(card().hidden, false);
  assert.equal(link().href, 'http://127.0.0.1:8770/');
  assert.match(link().rel, /noopener noreferrer/);
  assert.doesNotMatch(shown(card()), /typed/);
  assert.ok(document.getElementById('release').inert);
});

test('it says when something typed would be lost, and offers no address that it does not know', () => {
  showClosed(true, null, true);
  assert.match(shown(card()), /Something you typed was not sent/);
  assert.equal(link().hidden, true);
  for (const wrong of ['8770/#key=x', '8770@elsewhere', undefined]) { showClosed(true, wrong, false); assert.equal(link().hidden, true); }
});

test('it goes away when the server answers again', () => {
  showClosed(false, 8770, false);
  assert.equal(card().hidden, true);
  assert.equal(document.getElementById('release').inert, false);
});
