// Text of an agent as plain words.

const LINK = /!?\[([^\]\n]{0,300})\]\([^)\s]{0,1000}\)/g, CODE = /(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)/g;
// Two stars are also a power, a glob and a keyword argument. Those stay. The same rules are in thoughts.py.
const BOLD = /(?<![\p{L}\p{N}_*/\\])\*\*(?=[^\s*/])([^*]+)(?<=[^\s*/])\*\*(?![\p{L}\p{N}_*/])/gu;

/** One line without the Markdown marks around its words. What stands in backticks stays as it is. */
export function unmarked(text) {
  const kept = [], line = text.replaceAll('\0', '').replace(CODE, (_, marks, code) => `\0${kept.push(code) - 1}\0`);
  return line.replace(LINK, '$1').replace(BOLD, '$1').replace(/\0(\d+)\0/g, (_, n) => kept[n]);
}

const split = new Intl.Segmenter(undefined, { granularity: 'grapheme' });
/** What a reader sees as single characters, so that no emoji is ever cut in half. */
export const letters = (text) => Array.from(split.segment(text), (s) => s.segment);

/** Breaks text into at most `most` lines that fit `width`. A last line that had to be cut ends in "…". */
export function wrap(text, width, most, measure) {
  const lines = [];
  let line = '';
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const longer = line ? `${line} ${word}` : word;
    if (measure(longer) <= width) { line = longer; continue; }
    if (line) lines.push(line);
    line = '';
    if (measure(word) <= width) line = word;
    else for (const letter of letters(word)) {
      if (line && measure(line + letter) > width) { lines.push(line); line = ''; }
      if (lines.length > most) break;
      line += letter;
    }
    if (lines.length > most) break;
  }
  if (line) lines.push(line);
  if (lines.length <= most) return lines;
  const last = letters(lines[most - 1]);
  while (last.length && measure(`${last.join('')}…`) > width) last.pop();
  return [...lines.slice(0, most - 1), `${last.join('').trimEnd()}…`];
}
