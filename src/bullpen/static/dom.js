export function make(tag, cls, ...content) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...content);
  return e;
}

// Writing only what changed keeps text selections, tooltips and screen readers undisturbed.
export function put(node, text) { if (node.textContent !== text) node.textContent = text; }

export function place(parent, nodes) {
  const keep = new Set(nodes);
  for (const n of [...parent.childNodes]) if (!keep.has(n)) n.remove();
  let at = parent.firstChild;
  for (const n of nodes) { if (n === at) at = at.nextSibling; else parent.insertBefore(n, at); }
}

export function button(words, act, cls = 'key') {
  const b = make('button', cls, words);
  b.type = 'button';
  b.addEventListener('click', act);
  return b;
}

export function select(label, options) {
  const s = make('select');
  s.setAttribute('aria-label', label);
  s.append(...options.map(([value, words]) => new Option(words, value)));
  return s;
}
