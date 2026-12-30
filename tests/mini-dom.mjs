// As much of a page as talk.js needs, so that its tests run in node without a browser.
class Node {
  constructor(tag) { Object.assign(this, { tagName: tag.toUpperCase(), childNodes: [], parent: null, dataset: {}, style: {}, attributes: {}, heard: {}, hidden: false, disabled: false, className: '', value: '', own: null, clientHeight: 100, scrollHeight: 100, scrollTop: 0 }); }
  get children() { return this.childNodes.filter((n) => n instanceof Node); }
  get textContent() { return this.childNodes.map((n) => (n instanceof Node ? n.textContent : n)).join(''); }
  set textContent(t) { this.replaceChildren(...(t ? [t] : [])); }
  get firstChild() { return this.childNodes[0] ?? null; }
  get nextSibling() { return this.parent?.childNodes[this.parent.childNodes.indexOf(this) + 1] ?? null; }
  get classList() {
    const all = () => new Set(this.className.split(' ').filter(Boolean)), keep = (s) => { this.className = [...s].join(' '); };
    return { add: (c) => keep(all().add(c)), contains: (c) => all().has(c), toggle: (c, on) => { const s = all(); if (on) s.add(c); else s.delete(c); keep(s); } };
  }
  adopt(nodes) { return nodes.map((n) => { if (!(n instanceof Node)) return String(n); n.remove(); n.parent = this; return n; }); }
  append(...nodes) { this.childNodes.push(...this.adopt(nodes)); }
  prepend(...nodes) { this.childNodes.unshift(...this.adopt(nodes)); }
  replaceChildren(...nodes) { for (const n of this.children) n.parent = null; this.childNodes = []; this.append(...nodes); }
  insertBefore(node, at) { node.remove(); node.parent = this; this.childNodes.splice(at ? this.childNodes.indexOf(at) : this.childNodes.length, 0, node); }
  remove() { if (this.parent) this.parent.childNodes = this.parent.childNodes.filter((n) => n !== this); this.parent = null; }
  setAttribute(k, v) { this.attributes[k] = v; }
  addEventListener(type, job) { (this.heard[type] ??= []).push(job); }
  fire(type, more = {}) {
    const e = { type, target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...more };
    for (const job of this.heard[type] ?? []) job(e);
    return e;
  }
  getBoundingClientRect() { return { top: 0, bottom: 0 }; }
  closest() { return null; }
  matches() { return false; }
  focus() { if (!this.disabled) document.activeElement = this; }
  all(test) { return this.children.flatMap((n) => [...(test(n) ? [n] : []), ...n.all(test)]); }
}

const body = new Node('body');
export const sent = [];
globalThis.document = { body, activeElement: body, createElement: (tag) => new Node(tag) };
globalThis.ResizeObserver = class { observe() {} };
globalThis.matchMedia = () => ({ matches: false });
globalThis.CustomEvent = class { constructor(type, { detail } = {}) { Object.assign(this, { type, detail }); } };
globalThis.dispatchEvent = (e) => sent.push(e);

/** Presses a key as Chrome does: Enter clicks a focused button, on every repeat, unless the page prevents it. */
export function press(key, more = {}) {
  const at = document.activeElement, e = at.fire('keydown', { key, repeat: false, shiftKey: false, isComposing: false, ...more });
  if (key === 'Enter' && at.tagName === 'BUTTON' && !e.defaultPrevented && !at.disabled) (at.type === 'submit' ? at.parent : at).fire(at.type === 'submit' ? 'submit' : 'click');
}
