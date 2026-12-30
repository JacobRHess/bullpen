import { make } from './dom.js';
import { post } from './post.js';

const box = document.getElementById('phone'), inside = box.lastElementChild;
const button = (words, does) => { const b = make('button', 'key', words); b.addEventListener('click', () => ask(does)); return b; };

async function ask(what) {
  let about;
  try { about = await post(`/api/phone/${what}`, {}); } catch (error) { inside.replaceChildren(make('p', '', error.message), button('Try again', 'about')); return; }
  const { address, code, phones, seconds } = about;
  const steps = code
    ? [make('p', '', `1. On your phone, with Tailscale on, open ${address}`), make('p', '', '2. Tap Share, then "Add to Home Screen", and open Bullpen from there.'), make('p', '', '3. Type this code:'), make('b', 'code', `${code.slice(0, 4)} ${code.slice(4)}`), make('small', '', `It works once, for ${seconds / 60} minutes. Show it to nobody: whoever has it and is in your Tailscale network can use your agents.`)]
    : [make('p', '', phones ? `${phones} paired. It can do all that this page can, while this PC is awake and Bullpen runs.` : 'Use the office from your phone, over your own Tailscale network.')];
  inside.replaceChildren(...steps, button(code ? 'New code' : 'Show a code', 'code'), ...(phones ? [button(phones > 1 ? 'Forget all phones' : 'Forget the phone', 'forget')] : []));
}

/** For a page on the PC that can act. */
export async function offerPhone() {
  if (document.documentElement.dataset.phone) return;
  const { on } = await post('/api/phone/about', {});
  box.hidden = !on;
  if (on) box.addEventListener('toggle', () => { if (box.open) ask('about'); });
}
