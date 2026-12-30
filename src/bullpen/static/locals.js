// The window of the local AIs: every model on this PC and the other computers, the user's conversations with them, and
// the table talk. What a model wrote is shown as text. Only a press or Enter in here sends or loads anything.
import { claimed } from './brain.js';
import { button, make, place, put, select } from './dom.js';
import { MOST_READ, beforeWords, fileProblem, loadOf } from './locals-words.js';
import { ONLY_TO_LOOK, post } from './post.js';
import { prose } from './prose.js';
import { Tail } from './scroll.js';
import { TableTalk } from './table.js';

const WRITING_MS = 250, LOOK_MS = 4000, LIST_MS = 8000;
const LENGTHS = { short: 'Short answer', normal: 'Normal answer', long: 'Long answer' };
const clock = (at) => new Date(at).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });


class Locals {
  constructor() {
    this.seen = null;
    this.model = null;
    this.chat = null;
    this.look = null;
    this.drafts = new Map();
    this.files = [];
    this.timer = 0;
    this.build();
  }

  build() {
    this.box = document.getElementById('locals');
    this.trouble = make('p', 'trouble');
    this.trouble.setAttribute('role', 'alert');
    this.back = button('All of them', () => this.toList(), 'key back');
    const title = make('h2', '', 'Local AIs');
    title.id = 'locals-title';
    this.models = make('nav', 'models');
    this.models.setAttribute('aria-label', 'Local models and conversations');
    this.table = new TableTalk(() => this.names(), (words) => this.warn(words));
    this.pane = make('section', 'pane');
    this.box.append(make('header', '', this.back, title, button('Close', () => this.box.close())), this.trouble, make('div', 'both', this.models, this.pane));
    this.box.addEventListener('close', () => { clearTimeout(this.timer); this.table.show(false); });
    this.box.addEventListener('keydown', (e) => { if (e.key === 'Escape') e.stopPropagation(); });
    this.buildChat();
  }

  buildChat() {
    this.name = make('h3');
    this.facts = make('small');
    this.roleKey = button('Its role', () => { this.role.hidden = !this.role.hidden; });
    this.fresh = button('New conversation', () => this.act(async () => this.take(await post('api/locals/new', { model: this.model }))));
    this.forget = button('Delete it', () => this.drop());
    this.role = this.buildRole();
    this.log = make('div', 'locals-log');
    this.log.tabIndex = 0;
    this.log.setAttribute('role', 'log');
    this.log.setAttribute('aria-label', 'Conversation');
    this.tail = new Tail(this.log);
    this.before = make('p', 'before');
    this.before.setAttribute('role', 'status');
    this.text = Object.assign(make('textarea'), { rows: 2, id: 'locals-text' });
    this.text.addEventListener('input', () => { this.drafts.set(this.chat?.id, this.text.value); this.sure = false; });
    this.text.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
      e.preventDefault();
      // Loading is started by its own button, so Enter only goes there.
      if (!e.repeat) if (loadOf(this.look?.before, '')) this.send.focus(); else this.say();
    });
    this.length = select('How long the answer may be', Object.entries(LENGTHS));
    this.think = Object.assign(make('input'), { type: 'checkbox' });
    this.thinks = make('label', 'tick', this.think, make('span', '', 'Think first'));
    this.picker = Object.assign(make('input'), { type: 'file', multiple: true, hidden: true });
    this.picker.addEventListener('change', () => this.attach());
    this.project = select('Project to read from', [['', 'No project']]);
    this.given = make('div', 'given');
    this.send = button('Send', () => this.say(), 'key main');
    this.stop = button('Stop', () => this.act(async () => this.take(await post('api/locals/stop', { chat: this.chat.id }))));
    const options = make('div', 'options', this.length, this.thinks, button('Attach a file', () => this.picker.click()), this.project, this.picker);
    this.chatPane = make('div', 'chat', make('div', 'top', make('div', '', this.name, this.facts), this.roleKey, this.fresh, this.forget), this.role, this.log, make('div', 'to-latest', this.tail.jump), this.before, this.given, options, make('div', 'say', this.text, this.stop, this.send));
  }

  buildRole() {
    const field = (words, id, node, most) => { Object.assign(node, { id, maxLength: most }); return make('div', '', Object.assign(make('label', '', words), { htmlFor: id }), node); };
    this.roleParts = { name: make('input'), good_at: make('input'), character: Object.assign(make('textarea'), { rows: 3 }) };
    const { name, good_at, character } = this.roleParts;
    return Object.assign(make('div', 'role', field('Name', 'role-name', name, 24), field('Good at', 'role-good', good_at, 200), field('Character: how it should think and talk', 'role-character', character, 600), make('div', 'keys', button('Save the role', () => this.saveRole(), 'key main'), make('small', '', 'It counts in these chats and at the table, and stands at its desk.'))), { hidden: true });
  }

  names() { return this.seen?.computers ?? []; }

  warn(words) { put(this.trouble, words); }

  async act(job) {
    this.warn('');
    try { await job(); } catch (e) { this.warn(e.message); }
  }

  // Opening -----------------------------------------------------------------------

  /** what is {model} or {table: true}, or nothing to go on where it was. */
  async open(what = {}) {
    if (!this.box.open) this.box.showModal();
    const token = await claimed.catch(() => null);
    if (!token) { this.warn(ONLY_TO_LOOK); return; }
    this.list();
    if (what.table) this.showTable();
    else if (what.model) await this.pick(what.model);
    else if (this.model) this.follow();
    else if (this.onTable) this.table.show(true);
  }

  toList() { this.box.classList.remove('inside'); this.models.querySelector('button')?.focus(); }

  async list() {
    if (!this.box.open) return;
    clearTimeout(this.lister);
    try { this.seen = await post('api/locals/view', {}, 60e3); this.drawList(); if (this.onTable) this.table.draw(); } catch (e) { this.warn(e.message); }
    this.lister = setTimeout(() => this.list(), LIST_MS);
  }

  drawList() {
    const { computers, chats, projects, broken, most } = this.seen;
    const shape = JSON.stringify([computers, chats, this.model, this.chat?.id, this.onTable, broken]);
    if (shape !== this.listed) {
      this.listed = shape;
      const focused = this.models.contains(document.activeElement) ? document.activeElement.dataset.key : null;
      const talk = button('', () => this.showTable(), 'pick table-row');
      talk.append(make('b', '', 'Table talk'), make('small', '', 'Several AIs talk something over, and you read along'));
      talk.dataset.key = 'table';
      talk.setAttribute('aria-current', String(Boolean(this.onTable)));
      this.models.replaceChildren(talk, ...computers.flatMap((c) => [make('h3', '', c.name), ...(c.trouble ? [make('p', 'off', c.trouble)] : c.models.length ? [] : [make('p', 'off', 'No model that can chat is installed.')]), ...c.models.flatMap((m) => this.rows(m, chats))]), ...(broken.length ? [make('p', 'off', `${broken.length} saved conversation${broken.length === 1 ? ' is' : 's are'} damaged and left as it is: ${broken.join(', ')}`)] : []), make('p', 'off', `Bullpen keeps the newest ${most} conversations with each model on this PC.`));
      if (focused) [...this.models.querySelectorAll('button')].find((b) => b.dataset.key === focused)?.focus();
    }
    const was = this.project.value;
    if (this.projects !== projects.join('\n')) {
      this.projects = projects.join('\n');
      this.project.replaceChildren(new Option('No project', ''), ...projects.map((p) => new Option(`Files of ${p}`, p)));
      this.project.value = projects.includes(was) ? was : '';
    }
  }

  rows(m, chats) {
    const row = button('', () => this.pick(m.id), 'pick');
    row.append(make('b', '', m.name || m.model), make('small', '', `${m.name ? `${m.model}, ` : ''}${m.gb} GB, ${m.loaded ? 'loaded' : 'not loaded'}`));
    row.dataset.key = m.id;
    const on = this.model === m.id;
    row.setAttribute('aria-current', String(on));
    if (!on) return [row];
    return [row, ...chats.filter((c) => c.model === m.id).map((c) => {
      const past = button('', () => this.act(async () => this.take(await post('api/locals/chat', { chat: c.id }), true)), 'pick earlier-chat');
      past.append(make('span', '', c.title), make('small', '', `${c.writing ? 'Answering now' : clock(c.at)}`));
      past.dataset.key = c.id;
      past.setAttribute('aria-current', String(this.chat?.id === c.id));
      return past;
    })];
  }

  showTable() {
    this.onTable = true;
    clearTimeout(this.timer);
    this.model = this.chat = null;
    place(this.pane, [this.table.node]);
    this.box.classList.add('inside');
    this.table.show(true);
    if (this.seen) this.drawList();
  }

  async pick(model) {
    this.onTable = false;
    this.table.show(false);
    if (this.model !== model) { this.model = model; this.chat = this.look = null; this.role.hidden = true; }
    place(this.pane, [this.chatPane]);
    this.box.classList.add('inside');
    this.drawChat();
    await this.act(async () => {
      await this.lookAgain();
      const newest = this.look?.chats[0];
      if (this.model === model && !this.chat) this.take(newest ? await post('api/locals/chat', { chat: newest.id }) : await post('api/locals/new', { model }), true);
    });
    if (!matchMedia('(pointer: coarse)').matches) this.text.focus();
  }

  async lookAgain() {
    const { model } = this;
    if (!model) return;
    const look = await post('api/locals/look', { model }, 60e3);
    if (this.model !== model) return;
    const first = !this.look;
    this.look = look;
    if (first) for (const [k, node] of Object.entries(this.roleParts)) node.value = look.role[k];
    this.drawChat();
  }

  async saveRole() {
    await this.act(async () => {
      await post('api/locals/role', { model: this.model, ...Object.fromEntries(Object.entries(this.roleParts).map(([k, n]) => [k, n.value])) });
      this.role.hidden = true;
      await this.lookAgain();
      this.list();
    });
  }

  // The conversation ----------------------------------------------------------------

  take(found, fresh = false) {
    const same = this.chat?.id === found.id && !fresh;
    const messages = same ? [...this.chat.messages.slice(0, found.from), ...found.messages] : found.messages;
    this.chat = { ...found, messages };
    if (!same) {
      this.log.replaceChildren();
      this.text.value = this.drafts.get(found.id) ?? '';
      this.length.value = found.length;
      this.think.checked = found.think;
      this.tail.toEnd();
      if (this.seen) this.list();
    }
    this.drawChat();
    this.follow();
  }

  follow() {
    clearTimeout(this.timer);
    if (!this.box.open || !this.model) return;
    this.timer = setTimeout(async () => {
      const id = this.chat?.id, writing = Boolean(this.chat?.writing);
      try {
        if (writing) {
          const found = await post('api/locals/chat', { chat: id, have: this.chat.messages.length });
          if (this.chat?.id !== id) return;
          if (!found.writing) { this.take(found); await this.lookAgain(); this.list(); } else this.take(found);
          if (this.lost) { this.lost = false; this.warn(''); }
          return;
        }
        await this.lookAgain();
      } catch (e) { this.lost = true; this.warn(e.message); }
      this.follow();
    }, this.chat?.writing ? WRITING_MS : LOOK_MS);
  }

  drawChat() {
    const { look, chat } = this, m = this.names().flatMap((c) => c.models.map((x) => ({ ...x, computer: c.name }))).find((x) => x.id === this.model);
    const model = this.model?.split('ollama:')[1] ?? '', before = look?.before, load = loadOf(before, model), writing = chat?.writing;
    put(this.name, look?.role.name || model);
    put(this.facts, [look?.role.name && model, look?.computer ?? m?.computer, before && `${before.gb} GB`, look?.role.good_at && `good at ${look.role.good_at}`].filter(Boolean).join(', '));
    put(this.before, writing ? writing.doing ?? '' : before ? beforeWords(before, model, look.computer).join(' ') : 'Looking what is loaded');
    this.before.classList.toggle('load', Boolean(load) && !writing);
    this.thinks.hidden = !look?.about.thinks;
    put(this.thinks.lastChild, look?.about.levels ? 'Think longer' : 'Think first');
    this.stop.hidden = !writing;
    this.stop.disabled = Boolean(writing?.stopping);
    this.send.hidden = Boolean(writing);
    this.send.disabled = !chat || !look || Boolean(before?.full);
    this.forget.hidden = !chat?.messages.length || Boolean(writing);
    this.fresh.hidden = !chat?.messages.length;
    put(this.send, load ? `Load ${model} and send` : 'Send');
    this.text.setAttribute('aria-label', `Message to ${look?.role.name || model}`);
    this.text.placeholder = 'Type here. Enter sends, Shift+Enter starts a new line.';
    place(this.given, this.files.map((f) => { f.node ??= button(`${f.name}, take it out`, () => { this.files = this.files.filter((x) => x !== f); this.drawChat(); }); return f.node; }));
    this.drawLog();
  }

  drawLog() {
    const { chat } = this, had = new Map([...this.log.children].map((n) => [n.dataset.key, n]));
    const rows = (chat?.messages ?? []).map((m, i) => [`${chat.id} ${i}`, m]);
    const { writing } = chat ?? {};
    if (writing) rows.push([`${chat.id} now`, { role: 'assistant', text: writing.text, thought: writing.thought, going: true, doing: writing.doing }]);
    const nodes = rows.map(([key, m]) => {
      const shape = JSON.stringify(m), old = had.get(key);
      if (old?.shape === shape) return old;
      if (m.going && old) { this.write(old, m); old.shape = shape; return old; }
      const node = this.message(m);
      node.dataset.key = key;
      node.shape = shape;
      return node;
    });
    if (!nodes.length && chat) nodes.push(had.get('none') ?? Object.assign(make('p', 'off', 'Nothing said yet. It knows only what you write or attach here.')));
    if (!rows.length && nodes.length) nodes[0].dataset.key = 'none';
    this.tail.change(() => place(this.log, nodes));
  }

  message(m) {
    const mine = m.role === 'user', node = make('article', mine ? 'mine' : m.going ? 'its going' : 'its');
    if (mine) {
      node.append(make('div', 'body', m.text), ...(m.files?.length ? [make('details', '', make('summary', '', `${m.files.length} file${m.files.length === 1 ? '' : 's'} with it`), make('p', '', m.files.map((f) => `${f.name}${f.cut ? ', only a part' : ''}`).join('\n')))] : []));
    } else {
      const thought = make('details', 'thought', make('summary', '', m.going ? 'Thinking' : 'What it thought'), make('p'));
      node.append(thought, make('div', 'words'));
      this.write(node, m);
    }
    const foot = [m.at && clock(m.at), m.seconds && `${m.seconds} seconds`, m.speed && `${m.speed} tokens a second`].filter(Boolean).join(', ');
    if (foot) node.append(make('small', '', foot));
    if (m.note) node.append(make('p', 'note', m.note));
    return node;
  }

  write(node, m) {
    const [thought, words] = node.children;
    thought.hidden = !m.thought;
    put(thought.lastChild, m.thought ?? '');
    words.replaceChildren(m.text ? prose(m.text) : make('p', 'off', m.going ? m.doing ?? 'Writing' : ''));
  }

  // Sending -------------------------------------------------------------------------

  async attach() {
    for (const file of this.picker.files) {
      const why = fileProblem(file, this.files.length);
      if (why) { this.warn(why); break; }
      const whole = await file.text();
      this.files.push({ name: file.name, text: whole.slice(0, MOST_READ) });
    }
    this.picker.value = '';
    this.drawChat();
  }

  async say() {
    const { chat, look } = this, text = this.text.value.trim(), model = this.model.split('ollama:')[1];
    if (!chat || !look || chat.writing || this.sending) return;
    if (!text) { this.warn('Type a message first.'); return; }
    this.sending = true;
    await this.act(async () => {
      const load = loadOf(look.before, model);
      const body = { chat: chat.id, text, think: this.think.checked, length: this.length.value, have: chat.messages.length };
      if (this.files.length) body.files = this.files.map(({ name, text: words }) => ({ name, text: words }));
      if (this.project.value) body.project = this.project.value;
      if (load) body.load = load;
      try {
        const found = await post('api/locals/say', body, 60e3);
        this.files = [];
        this.project.value = '';
        this.drafts.delete(chat.id);
        if (this.chat?.id !== chat.id) return;
        this.text.value = '';
        this.take(found);
        this.tail.toEnd();
        this.list();
      } catch (e) {
        await this.lookAgain();
        throw e;
      }
    });
    this.sending = false;
  }

  async drop() {
    if (this.sure !== this.chat.id) { this.sure = this.chat.id; put(this.forget, 'Really delete it?'); setTimeout(() => { this.sure = null; put(this.forget, 'Delete it'); }, 4000); return; }
    this.sure = null;
    put(this.forget, 'Delete it');
    await this.act(async () => { await post('api/locals/forget', { chat: this.chat.id }); this.chat = null; await this.pick(this.model); this.list(); });
  }
}

let page = null;
export const openLocals = (what) => { page ??= new Locals(); return page.open(what); };
document.getElementById('locals-key').addEventListener('click', () => openLocals());
addEventListener('bullpen-locals', (e) => openLocals(e.detail));
