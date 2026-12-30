// What a page that can act says when its Bullpen is gone. Its address dies with Bullpen, so it leads to the one address
// that stays. That page can only look. It gets no key and no token from here: one press there opens a new page that can act.
import { make } from './dom.js';

const link = Object.assign(make('a', 'key', 'Open the office'), { target: '_blank', rel: 'noopener noreferrer' });
const draft = make('p', 'soft', 'Something you typed was not sent. Copy it before you close this page.');
const card = make('section', '', make('h2', '', 'This page is closed'), make('p', '', 'Bullpen has stopped or was started again. Each start gives the page a new address, so this one cannot come back.'),
  make('p', '', 'If Bullpen runs again, its new page may be open already. Otherwise open the office here, and close this page.'), draft, link);
card.id = 'closed';
card.hidden = true;
card.setAttribute('role', 'alert');

/** `port` is where the page that only looks was, or undefined if this Bullpen never said. */
export function showClosed(closed, port, typed) {
  if (!card.parentElement) document.querySelector('main').append(card);
  card.hidden = !closed;
  document.body.classList.toggle('shut', closed);
  for (const id of ['desk', 'release']) document.getElementById(id).inert = closed;
  draft.hidden = !typed;
  link.hidden = !Number.isInteger(port);
  if (!link.hidden) link.href = `http://127.0.0.1:${port}/`;
}
