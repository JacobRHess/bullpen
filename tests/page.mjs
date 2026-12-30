// Just enough of a browser to run parts of the page in node. Nothing is laid out or painted.
const nothing = new Proxy(function () {}, { get: (_, key) => (key === 'width' ? 10 : key === Symbol.toPrimitive ? () => 0 : nothing), set: () => true, apply: () => nothing });
const pen = () => new Proxy({}, { get: (own, key) => own[key] ?? (key === 'measureText' ? (text) => ({ width: text.length * 6 }) : nothing), set: (own, key, value) => { own[key] = value; return true; } });

class Element {
  constructor(tag = 'div') {
    Object.assign(this, { tag, childNodes: [], listeners: {}, dataset: {}, attributes: {}, hidden: false, className: '', own: '', width: 0, height: 0, offsetHeight: 40, clientWidth: 1000, clientHeight: 800, scrollTop: 0 });
    this.style = { setProperty() {} };
    const names = new Set();
    this.classList = { add: (n) => names.add(n), remove: (n) => names.delete(n), contains: (n) => names.has(n), toggle: (n, on = !names.has(n)) => { if (on) names.add(n); else names.delete(n); return on; } };
  }
  get children() { return this.childNodes.filter((n) => n instanceof Element); }
  get firstChild() { return this.childNodes[0] ?? null; }
  get lastChild() { return this.childNodes.at(-1) ?? null; }
  get lastElementChild() { return this.children.at(-1) ?? this.append(new Element()) ?? this.children.at(-1); }
  get parentElement() { return this.parent ?? null; }
  get nextSibling() { return this.parent?.childNodes[this.parent.childNodes.indexOf(this) + 1] ?? null; }
  get isConnected() { return true; }
  get textContent() { return this.own + this.childNodes.map((n) => n.textContent ?? n).join(''); }
  set textContent(text) { this.childNodes = []; this.own = text; }
  insertBefore(node, at) { node.remove?.(); if (node instanceof Element) node.parent = this; const i = at ? this.childNodes.indexOf(at) : -1; this.childNodes.splice(i < 0 ? this.childNodes.length : i, 0, node); }
  append(...nodes) { for (const n of nodes) this.insertBefore(n, null); }
  prepend(...nodes) { for (const n of nodes.reverse()) this.insertBefore(n, this.firstChild); }
  replaceChildren(...nodes) { this.childNodes = []; this.append(...nodes); }
  before(...nodes) { for (const n of nodes) this.parent?.insertBefore(n, this); }
  after(...nodes) { for (const n of nodes) this.parent?.insertBefore(n, this.nextSibling); }
  remove() { const all = this.parent?.childNodes; if (all?.includes(this)) all.splice(all.indexOf(this), 1); this.parent = null; }
  contains(node) { return node === this || this.children.some((c) => c.contains(node)); }
  all(tag) { return this.children.flatMap((c) => [...(c.tag === tag ? [c] : []), ...c.all(tag)]); }
  querySelectorAll(tag) { return this.all(tag); }
  querySelector(tag) { return this.all(tag)[0] ?? new Element(tag); }
  closest() { return null; }
  matches() { return false; }
  cloneNode() { return new Element(this.tag); }
  setAttribute(name, value) { this.attributes[name] = value; }
  removeAttribute(name) { delete this.attributes[name]; }
  getAttribute(name) { return this.attributes[name] ?? null; }
  getContext() { return (this.pen ??= pen()); }
  getBoundingClientRect() { return { left: 0, top: 0, width: this.clientWidth, height: this.clientHeight }; }
  getClientRects() { return [this.getBoundingClientRect()]; }
  addEventListener(type, act) { (this.listeners[type] ??= []).push(act); }
  send(type, more = {}) { for (const act of this.listeners[type] ?? []) act({ type, preventDefault() {}, stopPropagation() {}, ...more }); }
  focus() { document.activeElement = this; }
  scrollIntoView() {}
  scrollTo() {}
}

const byId = new Map();
globalThis.window = globalThis;
globalThis.devicePixelRatio = 1;
globalThis.document = Object.assign(new Element('document'), {
  body: new Element('body'), documentElement: new Element('html'), activeElement: null,
  createElement: (tag) => new Element(tag), createElementNS: (_, tag) => new Element(tag),
  getElementById: (id) => { if (!byId.has(id)) byId.set(id, new Element(id)); return byId.get(id); },
});
// A page may tick for ever. A test run must end.
const later = globalThis.setTimeout;
globalThis.setTimeout = (...args) => later(...args).unref();
const stored = new Map();
globalThis.localStorage = { getItem: (k) => stored.get(k) ?? null, setItem: (k, v) => stored.set(k, String(v)) };
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.ResizeObserver = class { observe() {} };
globalThis.requestAnimationFrame = () => 0;
export const element = (tag) => new Element(tag);
