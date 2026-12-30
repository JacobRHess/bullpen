// Who is about to be saved and closed, each with the button that keeps it open.
import { make, place, put } from './dom.js';
import { hang } from './strips.js';

/** What the lines say: who leaves in how many seconds, and whom the Memorizer works on and would close afterwards. */
export function farewells(soon, jobs, now) {
  return [
    ...soon.map((s) => ({ key: s.id, words: `Saving and then closing ${s.name}`, left: Math.max(1, Math.ceil((s.at - now) / 1000)), button: 'Keep it', stop: s.stop })),
    ...jobs.filter((j) => j.keep === 'yes').map((j) => ({ key: `${j.n} ${j.at}`, words: `${j.name} closes once it is saved`, left: 0, button: 'Keep it open', job: j })),
  ];
}

export class Farewell {
  /** keep(line) is the press on the button of one of the lines. */
  constructor(keep) {
    this.keep = keep;
    this.rows = new Map();
    this.node = make('div', '');
    this.node.id = 'farewell';
    this.node.hidden = true;
    hang(this.node, () => document.querySelector('main'));
  }

  draw(lines) {
    this.node.hidden = !lines.length;
    const here = new Set(lines.map((l) => l.key));
    for (const key of this.rows.keys()) if (!here.has(key)) this.rows.delete(key);
    place(this.node, lines.map((line) => {
      let row = this.rows.get(line.key);
      if (!row) {
        row = { words: make('span'), left: make('b'), key: make('button', 'key') };
        row.words.setAttribute('role', 'status');
        // It changes every second, which nobody wants read out.
        row.left.setAttribute('aria-hidden', 'true');
        row.key.addEventListener('click', () => this.keep(row.line));
        row.node = make('div', '', row.words, row.left, row.key);
        this.rows.set(line.key, row);
      }
      row.line = line;
      put(row.words, line.words);
      row.words.title = line.words;
      put(row.left, line.left ? `in ${line.left} s` : '');
      row.left.hidden = !line.left;
      put(row.key, line.button);
      return row.node;
    }));
  }
}
