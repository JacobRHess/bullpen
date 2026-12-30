import { make, place, put } from './dom.js';
import { ago } from './status.js';

// What needs to be done, from `needed` of POST /api/manager/report (manager/needed.py), at the top of the manager's
// window. Agents wrote parts of the words, so they are only ever shown as text. A press leads somewhere or fills in a
// message. It never sends one.
const SHOWN = 4;
const PRESS = { waiting: 'Go to it', error: 'Write to it', tests: 'Write to it', stuck: 'Look at it', handover: 'See and give', clash: 'Write to it', question: 'Go to it', list: 'Write to it', mail: 'Open the mail' };
const FEW = 60;

export const NEEDED_CSS = `
.needed { flex: none; border-bottom: 4px solid var(--deep); }
.needed summary { min-height: 44px; padding: 10px 12px; font-size: 20px; overflow-wrap: anywhere; }
.needed .rows { max-height: 34vh; overflow-y: auto; margin: 0; padding: 0 12px 10px; scrollbar-color: var(--edge) var(--deep); }
.needed .rows > * + * { margin-top: 6px; }
.needed .do { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 5px 0 5px 10px; border-left: 4px solid var(--edge); overflow-wrap: anywhere; }
.needed .do.first { border-color: var(--waiting); }
.needed .do .soft { margin-top: 1px; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; }
.needed .do .key { min-width: 104px; text-align: center; }
`;

export const pressWords = (item) => (item.press.act === 'pick' && item.kind !== 'stuck' ? 'Go to it' : PRESS[item.kind]);

/** "7 things to do. First: Harbor waits for your answer" */
export function neededHead(items, unseen) {
  const fresh = items.filter((i) => !i.old);
  if (!fresh.length) return items.length ? `Nothing new to do, ${items.length} from before` : unseen.length ? 'What to do is not complete' : '';
  return `${fresh.length === 1 ? '1 thing' : `${fresh.length} things`} to do. First: ${fresh[0].name}`;
}

export class NeededList {
  /** onPress(item) does what the item's press says. onToggle(open) hears when the user folds it. */
  constructor({ onPress, onToggle }) {
    this.onPress = onPress;
    this.rows = new Map();
    this.all = false;
    this.head = make('summary');
    this.list = make('div', 'rows');
    this.note = make('p', 'soft');
    this.more = make('button', 'key');
    this.more.type = 'button';
    this.more.addEventListener('click', () => { this.all = !this.all; this.draw(...this.last); });
    this.node = make('details', 'needed', this.head, this.list);
    this.node.hidden = true;
    this.head.addEventListener('click', () => onToggle(!this.node.open));
  }

  row(item) {
    let row = this.rows.get(item.key);
    if (!row) {
      row = { name: make('p'), words: make('p', 'soft'), press: make('button', 'key') };
      row.press.type = 'button';
      row.node = make('div', 'do', make('div', '', row.name, row.words), row.press);
      row.press.addEventListener('click', (e) => { if (e.detail <= 1) this.onPress(row.item); });
      this.rows.set(item.key, row);
    }
    return row;
  }

  draw(items, unseen, now) {
    this.last = [items, unseen, now];
    const head = neededHead(items, unseen);
    this.node.hidden = !head;
    put(this.head, head);
    const fresh = items.filter((i) => !i.old), shown = this.all ? items.slice(0, FEW) : (fresh.length ? fresh : items).slice(0, SHOWN);
    const nodes = shown.map((item, n) => {
      const row = this.row(item);
      row.item = item;
      row.node.className = n ? 'do' : 'do first';
      put(row.name, item.since ? `${item.name}, ${ago(item.since, now)}` : item.name);
      put(row.words, item.words);
      row.words.title = item.words;
      put(row.press, pressWords(item));
      row.press.setAttribute('aria-label', `${pressWords(item)}: ${item.name}`);
      return row.node;
    });
    const left = Math.min(items.length, FEW) - shown.length;
    put(this.more, this.all ? 'Show fewer' : `Show ${left} more`);
    put(this.note, unseen.length ? `Bullpen could not read ${unseen.join(' and ')}, so something may be missing here.` : '');
    place(this.list, [...nodes, ...(left > 0 || (this.all && items.length > SHOWN) ? [this.more] : []), ...(unseen.length ? [this.note] : [])]);
    const here = new Set(items.map((i) => i.key));
    for (const key of this.rows.keys()) if (!here.has(key)) this.rows.delete(key);
  }
}
