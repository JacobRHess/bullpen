import { RAMP } from './palette.js';
import { make } from './dom.js';

// How much of each plan is used and what was spent, as the tools report it themselves.
const level = (percent) => (percent >= 90 ? RAMP.red[3] : percent >= 70 ? RAMP.gold[3] : RAMP.green[4]);
const figure = (item) => (item.problem ? 'not readable' : item.amount ?? (item.percent === undefined ? 'just reset' : `${Math.round(item.percent)}%`));

/** One line of text along the foot of the blackboard. */
export function writeUsage(pen, items, left, right, y, line) {
  let x = left;
  const words = items ? (items.length ? items.map((i) => [i.name.replace(' spent', '').replace(',', ''), figure(i), i.problem ? RAMP.red[4] : i.percent === undefined ? RAMP.paper[3] : level(i.percent)]) : [['No usage figures', '', RAMP.plastic[3]]]) : [['Reading usage', '', RAMP.plastic[3]]];
  for (const [name, value, color] of words) {
    const wide = pen.measure(`${name} ${value}`);
    if (x > left && x + wide > right) return;
    x += pen.text(name, x, y, RAMP.plastic[4], { width: right - x }) + line * 0.4;
    if (value) x += pen.text(value, x, y, color) + line;
  }
}

const when = (at) => new Date(at).toLocaleString([], { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
let shown = '';

export function listUsage(box, items) {
  const key = JSON.stringify(items);
  if (key === shown) return;
  shown = key;
  const nodes = (items ?? []).flatMap((item) => {
    const line = make('p', '', make('span', '', item.name), make('span', '', item.percent === undefined ? item.amount ?? '' : `${Math.round(item.percent)}% used, ${Math.round(100 - item.percent)}% left`));
    if (item.problem) {
      const note = make('small', 'trouble', "Can't read this right now");
      note.title = item.problem;
      return [line, note];
    }
    const bar = make('div', 'bar', make('i'));
    bar.firstChild.style.width = `${Math.min(100, item.percent ?? 0)}%`;
    bar.firstChild.style.background = level(item.percent);
    const note = [item.note, item.resets && `Resets ${when(item.resets)}`, item.at && `Reported ${when(item.at)}`, item.used && `Last used ${when(item.used)}`].filter(Boolean).join('. ');
    return [line, ...(item.percent === undefined ? [] : [bar]), make('small', '', note)];
  });
  nodes.push(make('small', '', `${items ? '' : 'Reading usage. '}Claude and Codex report how much of the plan is used, not dollars. Balances that need a key are not here.`));
  box.replaceChildren(...nodes);
}
