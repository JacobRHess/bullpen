// The little Markdown that agents use most. Their text is untrusted, so it only ever becomes text.
import { make } from './dom.js';

// Two stars are also a power in many languages, so they are bold only around whole words: 2**10 stays as it is.
const MARKS = /((?<![\w*])\*\*(?=[^\s*])[^*\n]*(?<=[^\s*])\*\*(?![\w*])|`[^`\n]+`)/;

/** The text in pieces, as [kind, text] with kind 'strong', 'code' or ''. */
export function spans(text) {
  return text.split(MARKS).map((bit, i) => (i % 2 === 0 ? ['', bit] : bit[0] === '`' ? ['code', bit.slice(1, -1)] : ['strong', bit.slice(2, -2)]));
}

export const pieces = (text) => spans(text).filter(([, bit]) => bit).map(([kind, bit]) => (kind ? make(kind, '', bit) : bit));
export const prose = (text) => make('div', 'body', ...pieces(text));
