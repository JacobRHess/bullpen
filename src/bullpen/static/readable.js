// Turning what agents write and do into something pleasant to read. Their text is untrusted: it only becomes text.
import { make } from './dom.js';
import { pieces } from './prose.js';

const ITEM = /^\s*(?:[-*+]|(\d{1,3})[.)])\s+(.*)$/, HEADING = /^#{1,6}\s+(.*?)\s*#*$/, FENCE = /^\s*(`{3,}|~{3,})/;

/** Markdown as blocks: {tag, text} or {tag: 'ul' | 'ol', items}. */
export function blocks(text) {
  const out = [];
  let open = null, fence = null;
  const end = () => { open = null; };
  for (const line of text.replaceAll('\r\n', '\n').split('\n')) {
    if (fence) {
      if (line.trim().startsWith(fence) && !line.trim().replaceAll(fence[0], '')) { fence = null; end(); } else open.lines.push(line);
      continue;
    }
    const mark = line.match(FENCE)?.[1], heading = line.match(HEADING), item = line.match(ITEM);
    if (mark) { fence = mark; out.push((open = { tag: 'pre', lines: [] })); continue; }
    if (!line.trim()) { if (!open?.items) end(); continue; }
    if (heading) { out.push({ tag: 'h4', lines: [heading[1]] }); end(); continue; }
    if (item) {
      const tag = item[1] ? 'ol' : 'ul';
      if (open?.tag !== tag) out.push((open = { tag, items: [], first: Number(item[1]) || 1 }));
      open.items.push(item[2]);
      continue;
    }
    if (open?.items && /^\s/.test(line)) { open.items.push(`${open.items.pop()}\n${line.trim()}`); continue; }
    if (open?.tag !== 'p') out.push((open = { tag: 'p', lines: [] }));
    open.lines.push(line);
  }
  return out.map(({ lines, ...b }) => (lines ? { ...b, text: lines.join('\n') } : b));
}

export function readable(text) {
  return blocks(text).map((b) => {
    if (b.tag === 'pre') return make('pre', '', b.text);
    if (!b.items) return make(b.tag, '', ...pieces(b.text));
    const list = make(b.tag, '', ...b.items.map((i) => make('li', '', ...pieces(i))));
    if (b.tag === 'ol') list.start = b.first;
    return list;
  });
}

const DEEDS = {
  read: ['read a file', 'read %d files'], search: ['searched the files', 'searched the files %d times'], found: ['searched the files', 'searched the files %d times'],
  edit: ['changed a file', 'made %d changes to files'], test: ['ran a test or check', 'ran %d tests or checks'], web: ['looked something up online', 'looked up %d things online'],
  ask: ['asked you something', 'asked you %d things'], run: ['ran a command', 'ran %d commands'], send: ['sent out a helper', 'sent out %d helpers'],
  say: ['answered once', 'answered %d times'],
};

/** One sentence on several things it did, in the order it first did each kind. */
export function told(steps) {
  const count = new Map();
  for (const s of steps) {
    const sort = s.failed ? 'failed' : DEEDS[s.sort] ? (s.sort === 'found' ? 'search' : s.sort) : 'run';
    count.set(sort, (count.get(sort) ?? 0) + 1);
  }
  const failed = count.get('failed') ?? 0;
  count.delete('failed');
  const parts = [...count].map(([sort, n]) => (n === 1 ? DEEDS[sort][0] : DEEDS[sort][1].replace('%d', n)));
  const line = parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}` : parts[0] ?? '';
  const broke = !failed ? '' : line ? `. ${failed === 1 ? 'One more step' : `${failed} more steps`} did not work` : failed === 1 ? 'tried a step that did not work' : `tried ${failed} steps that did not work`;
  const all = `${line}${broke}`;
  return all[0].toUpperCase() + all.slice(1);
}
