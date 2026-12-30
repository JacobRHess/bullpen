// Just enough of a browser to press the real buttons of the panels in a test. Not a test itself.
class Style { setProperty(name, value) { this[name] = value; } }
class Node {
  constructor(tag) { Object.assign(this, { tag, childNodes: [], parent: null, attrs: {}, style: new Style(), heard: {}, value: '', className: '', hidden: false, checked: false, scrollTop: 0, scrollHeight: 0, clientHeight: 0 }); }
  get children() { return this.childNodes.filter((n) => n.tag !== '#text'); }
  get firstChild() { return this.childNodes[0] ?? null; }
  get lastChild() { return this.childNodes.at(-1) ?? null; }
  get nextSibling() { const all = this.parent.childNodes; return all[all.indexOf(this) + 1] ?? null; }
  get textContent() { return this.tag === '#text' ? this.text : this.childNodes.map((n) => n.textContent).join(''); }
  set textContent(text) { this.replaceChildren(...(text === '' ? [] : [String(text)])); }
  get classList() {
    const all = () => this.className.split(' ').filter(Boolean), set = (names) => { this.className = names.join(' '); };
    const list = { contains: (c) => all().includes(c), add: (c) => set([...new Set([...all(), c])]), remove: (c) => set(all().filter((x) => x !== c)), toggle: (c, on) => (on ? list.add(c) : list.remove(c)) };
    return list;
  }
  append(...nodes) { for (const n of nodes) this.insertBefore(n, null); }
  prepend(...nodes) { const at = this.firstChild; for (const n of nodes) this.insertBefore(n, at); }
  after(node) { this.parent.insertBefore(node, this.nextSibling); }
  insertBefore(n, at) {
    const node = n instanceof Node ? n : Object.assign(new Node('#text'), { text: String(n) });
    node.remove();
    this.childNodes.splice(at ? this.childNodes.indexOf(at) : this.childNodes.length, 0, node);
    node.parent = this;
  }
  remove() { if (this.parent) this.parent.childNodes.splice(this.parent.childNodes.indexOf(this), 1); this.parent = null; }
  replaceChildren(...nodes) { for (const n of [...this.childNodes]) n.remove(); this.append(...nodes); }
  attachShadow() { this.shadow = Object.assign(new Node('#root'), { host: this, adoptedStyleSheets: [], activeElement: null }); return this.shadow; }
  getRootNode() { let n = this; while (n.parent) n = n.parent; return n; }
  contains(n) { for (; n; n = n.parent) if (n === this) return true; return false; }
  get isConnected() { const root = this.getRootNode(); return root === document.body || Boolean(root.host?.isConnected); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  addEventListener(type, act) { (this.heard[type] ??= []).push(act); }
  fire(type, more = {}) {
    const e = { type, detail: 0, target: this, prevented: false, preventDefault() { this.prevented = true; }, stopPropagation() {}, ...more };
    for (const act of this.heard[type] ?? []) act(e);
    return e;
  }
  matches() { return false; }
  all() { return [this, ...this.childNodes.flatMap((n) => n.all())]; }
  querySelector(tag) { return this.all().find((n) => n !== this && n.tag === tag) ?? null; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 0, height: 0 }; }
  focus() { const root = this.getRootNode(); if ('activeElement' in root) root.activeElement = this; }
  scrollIntoView() {}
}

/** `answer(route, body)` is the server: it returns what /api/<route> says, or throws an Error with the reason. */
export function openPage(answer) {
  const posts = [], byId = new Map(), body = new Node('body');
  const heard = new EventTarget();
  Object.assign(globalThis, {
    document: { body, activeElement: null, hidden: false, createElement: (tag) => new Node(tag), createElementNS: (_, tag) => new Node(tag), querySelectorAll: () => [], getElementById: (id) => { if (!byId.has(id)) byId.set(id, new Node('button')); return byId.get(id); } },
    CSSStyleSheet: class { replaceSync() {} }, ResizeObserver: class { observe() {} disconnect() {} },
    Option: class extends Node { constructor(text, value) { super('option'); this.textContent = text; this.value = value; } },
    matchMedia: () => ({ matches: false }), innerWidth: 1500, innerHeight: 900,
    addEventListener: heard.addEventListener.bind(heard), removeEventListener: heard.removeEventListener.bind(heard), dispatchEvent: heard.dispatchEvent.bind(heard),
    sessionStorage: { getItem: () => null, setItem() {} },
    fetch: async (url, options) => {
      const route = url.replace('/api/', ''), sent = options.body && JSON.parse(options.body);
      if (options.method === 'POST') posts.push([route, sent]);
      try { return Response.json({ result: 'ok', ...await answer(route, sent) }); } catch (e) { return Response.json({ result: 'rejected', message: e.message }, { status: 409 }); }
    },
  });
  const panel = () => body.lastChild?.shadow ?? body;
  const shown = (n) => { for (; n; n = n.parent) if (n.hidden) return false; return true; };
  return {
    posts, panel, byId: (id) => document.getElementById(id),
    text: () => panel().all().filter((n) => n.tag === '#text' && shown(n)).map((n) => n.text).join('\n'),
    find: (tag, test = () => true) => panel().all().find((n) => n.tag === tag && test(n)),
    button: (words) => panel().all().find((n) => n.tag === 'button' && n.textContent === words && shown(n)) ?? null,
    /** Like a browser: Enter clicks the button that has the focus unless the key was called off, and again while it is held. */
    enter: (button, times = 1) => { for (let i = 0; i < times; i++) if (!button.fire('keydown', { key: 'Enter', repeat: i > 0 }).prevented) button.fire('click'); },
    settle: async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); },
  };
}
