// The made-up front desk of the hosted demo: chats, manager, loudspeaker, meetings and answers. Loaded after staff.js.
// Nothing is sent anywhere and no model is asked. The words of the agents below are invented.
(() => {
  const { now, wall, office, reports, release, recall, convene, dismiss, council, wish, live, allTeams, stopTeam, usage, goOn } = globalThis.pretend;
  const FREE = 'This is a demo. Nothing is sent and nothing is used.';
  const CHATS = ['claude', 'codex', 'opencode', 'ollama'], TERMINAL = ['claude', 'codex'];
  const ASKING = 'This agent is waiting for your answer. Answer that first.';
  const REPLIES = [
    'Two things are left: the **error page** and the last three tests. I will do the tests first.',
    'Yes. I checked it again and all tests pass.\n\n1. The old file is gone.\n2. The new one has the same name.\n\nTell me if you want it under another name.',
    'I would keep it as it is. A change here touches four other files, and none of them has a test yet.',
    'Done. The change is small: one line in `settings.json`.',
  ];
  const BREAK_S = 6, SEND_S = 1, REPLY_S = 6, THINK_S = 1.6, PLAN_S = 3, LEAD_S = 8;

  const refuse = (message, status = 409) => ({ status, body: { result: 'rejected', message } });
  const ok = (body = {}) => ({ status: 200, body: { result: 'ok', ...body } });
  const here = (t) => office(t).workers, find = (id, t) => here(t).find((w) => w.id === id);
  const kindOf = (w) => ({ claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode' })[w.kind] ?? w.name;
  const count = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
  const listed = (names) => (names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names[0]);

  // Things that happen a little later, such as the manager's answer. They run at the next request after their time.
  const later = [];
  const after = (at, run) => later.push({ at, run });
  function settle(t) {
    for (const job of later.filter((j) => j.at <= t).sort((a, b) => a.at - b.at)) { later.splice(later.indexOf(job), 1); job.run(job.at); }
  }

  // Messages -------------------------------------------------------------------

  const sent = [];
  function whyNot(w) {
    if (!w) return 'It has left the office.';
    if (!CHATS.includes(w.kind)) return `${w.name} takes no messages from outside. Type it there.`;
    return w.state === 'waiting' ? ASKING : '';
  }
  function send(ids, text, t) {
    const message = { id: `m${sent.length + 1}`, text: text.trim(), at: t, items: ids.map((id, i) => {
      const w = find(id, t), why = whyNot(w), begin = t + (w?.state === 'working' ? BREAK_S : 0) + i * 0.4;
      return { id, name: w?.name ?? 'Somebody', why, begin, busy: w?.state === 'working', cancelled: false, words: REPLIES[(sent.length + i) % REPLIES.length] };
    }) };
    sent.push(message);
    return message;
  }
  function itemAt(m, i, t) {
    const seen = { id: i.id, name: i.name, message: '', reply: null, replyDone: true, cancel: null, until: null };
    if (i.why) return { ...seen, result: 'skipped', message: i.why };
    if (i.cancelled) return { ...seen, result: 'cancelled', message: 'You cancelled it.' };
    if (t < i.begin) return { ...seen, result: 'waiting', message: 'It is working and gets this when its turn ends.', replyDone: false, ...(i.busy && { cancel: `${m.id}|${i.id}` }) };
    if (t < i.begin + SEND_S) return { ...seen, result: 'sending', replyDone: false };
    const over = t >= i.begin + SEND_S + REPLY_S;
    return { ...seen, result: 'sent', reply: over ? i.words : null, replyDone: over };
  }
  const itemsAt = (m, t) => m.items.map((i) => itemAt(m, i, t));

  function look({ worker: id }, t) {
    const w = find(id, t), out = reports(t).find((r) => r.id === id);
    const seen = { worker: id, way: 'none', why: '', hint: '', costs: FREE, most: 4000, lead: null, to: null, load: null, models: [], helper: null, windows: [], asks: [], stop: '' };
    if (out && w) return ok({ ...seen, way: 'chat', helper: { project: out.place }, stop: 'Calls it back. What it found so far stays.', hint: 'It is at work and reads what you send at its next step.' });
    if (out) return ok({ ...seen, way: 'helper', helper: { project: out.place }, hint: 'It is through and hears nothing any more.' });
    const why = whyNot(w);
    if (why && why !== ASKING) return ok({ ...seen, why });
    return ok({ ...seen, way: 'chat', ...leadOf(w, t), hint: why || (w.state === 'working' ? 'It is working. What you send waits here until its turn ends.' : '') });
  }
  function leadOf(w, t) {
    let boss = w;
    for (let up; boss?.parent && (up = find(boss.parent, t));) boss = up;
    return boss && boss !== w ? { lead: boss.name, to: boss.id } : { lead: null, to: null };
  }
  const chats = new Map();
  const chatOf = (id, t) => ({ messages: (chats.get(id) ?? []).map(({ m, ...line }) => ({ ...line, ...itemAt(m, m.items[0], t), id: m.id })) });
  function say({ worker: id, text, once = null }, t) {
    const chat = chats.get(id) ?? [];
    if (!once || !chat.some((c) => c.once === once)) {
      const w = find(id, t);
      chat.push({ m: send([id], text, t), at: wall(t), text: text.trim(), once, about: null, ...leadOf(w, t) });
    }
    chats.set(id, chat);
    return ok({ again: false, ...chatOf(id, t) });
  }

  const audience = (t) => here(t).map((w) => {
    const why = w.parent === 'manager' ? 'You released this helper. Write to it in its own chat.' : whyNot(w);
    return { id: w.id, name: w.name, kind: w.kind, state: w.state, can: !why, why, later: !why && w.state === 'working' ? 'It is working and gets this when its turn ends.' : '', lead: leadOf(w, t).lead };
  });
  const everyone = (t) => audience(t).filter((a) => a.can && !a.lead).map((a) => a.id);

  // Answering a question in a terminal --------------------------------------------

  function promptOf(w) {
    if (w.state === 'waiting') return { kind: 'permission', title: 'It wants to run a command', body: 'rm -r old/\n\nDelete the old copies', options: [{ id: '1', label: 'Yes' }, { id: '2', label: 'No, and tell it what to do instead' }], takes_text: false, multi: false, fingerprint: `ask ${w.id}` };
    if (w.state === 'working') return { kind: 'busy', title: 'It is working', body: 'Running the tests', options: [], takes_text: true, multi: false, fingerprint: `busy ${w.id}` };
    return { kind: 'composer', title: 'Ready for a message', body: '', options: [], takes_text: true, multi: false, fingerprint: `free ${w.id}` };
  }
  function view({ worker: id }, t) {
    const w = find(id, t);
    return w && TERMINAL.includes(w.kind) ? ok({ message: '', prompt: promptOf(w) }) : { status: 200, body: { result: 'unavailable', message: 'It has no terminal that Bullpen can read.', prompt: null } };
  }
  function reply({ worker: id, fingerprint, option, text }, t) {
    const w = find(id, t);
    if (!w || promptOf(w).fingerprint !== fingerprint) return { status: 200, body: { result: 'changed', message: 'Nothing was sent.', prompt: null } };
    if (option !== undefined) goOn(id, t); else say({ worker: id, text }, t);
    return { status: 200, body: { result: 'sent', message: '', prompt: null } };
  }

  // Meetings ---------------------------------------------------------------------

  const SAID = [
    'Start with the small part, because it can be undone. The rest can wait until that one runs.',
    'I agree with starting small. I would write the test first, or nobody will notice when it breaks.',
    'It depends on who uses it. If only we do, do it all at once and save a week.',
    'The test is a good point. I can write it today, and it needs about ten lines.',
    'Then we agree: the test, the small part, and after a day the rest.',
  ];
  const PACE = 5, SUM_S = 5;
  let held = null;
  function plan({ ids, rounds }, t) {
    const all = ids.map((id) => ({ id, w: find(id, t) })), free = all.filter(({ w }) => w?.state === 'idle');
    const left = all.filter((p) => !free.includes(p)).map(({ id, w }) => ({ id, name: w?.name ?? 'Somebody', why: w ? w.state === 'waiting' ? 'It needs you first.' : 'It is working, so it is left alone.' : 'It has left.' }));
    const people = free.map(({ id, w }) => ({ id, name: w.name })), can = people.length > 1;
    const line = can ? `${listed(people.map((p) => p.name))} would each get ${count(rounds + 1, 'message')}. ${FREE}` : 'At least two of them have to be idle.';
    return { here: people, left, can, line };
  }
  function startMeeting({ ids, topic, rounds }, t, lead = 0) {
    if (isHeld(t)) return refuse('A meeting is going on already.');
    const { here: people, can, line } = plan({ ids, rounds }, t);
    if (!topic.trim() || !can) return refuse(topic.trim() ? line : 'Say what they should talk about.');
    held = { id: `g${Math.round(t * 1000)}`, topic: topic.trim(), rounds, people, line, at: t, lead, stopped: null };
    return ok({ meeting: meetingAt(t) });
  }
  const lengthOf = (m) => m.lead + (m.rounds + 1) * PACE * m.people.length;
  const isHeld = (t) => held !== null && held.stopped === null && t < held.at + lengthOf(held) + SUM_S;
  function meetingAt(t) {
    if (!held) return null;
    const { people, rounds, lead, at, stopped } = held, age = Math.min(t, stopped ?? Infinity) - at, talk = age - lead, each = PACE * people.length;
    const round = Math.max(0, Math.min(rounds, Math.floor(talk / each))), over = talk >= (rounds + 1) * each, done = over && talk >= (rounds + 1) * each + SUM_S;
    return {
      id: held.id, topic: held.topic, rounds, round, line: held.line, left: [], error: '', again: false,
      stage: done ? 'done' : stopped !== null ? 'stopped' : talk < 0 ? 'gathering' : over ? 'summing' : 'asking', starts_in: Math.max(0, Math.ceil(-talk)),
      people: people.map((p, i) => {
        const said = [];
        for (let r = 0; r <= rounds; r++) { const when = r * each + (i + 1) * PACE - 1; if (talk >= when) said.push({ round: r, text: SAID[(r * people.length + i) % SAID.length], at: wall(at + lead + when) }); }
        return { ...p, here: true, asked: talk >= 0 && !over && stopped === null && !said.some((s) => s.round === round), note: '', said };
      }),
      summary: done ? { agree: ['Start with the small part.', 'It needs a test first.'], disagree: ['Whether the rest has to wait a day.'], decide: ['Who writes the test?'] } : null,
    };
  }

  // The manager --------------------------------------------------------------------

  const WISH = /\b(?:i want|build|make|start|hire)\b.*\b(?:team|project)\b/i;
  let turns = [], busy = null, planning = false, soon = null, numbered = 0;
  const heard = (text) => text.trim().replace(/[.!]+$/, '');
  const addTurn = (who, kind, text, t, more = {}) => turns.push({ id: `t${++numbered}`, who, kind, text, at: wall(t), told: null, choices: [], ...more });
  function goingAt(t) {
    const all = [];
    if (soon || council(t).now.state === 'running') all.push({ what: 'council', in: soon ? Math.max(0, Math.round(soon.at - t)) : null });
    const met = isHeld(t) && meetingAt(t);
    if (met) all.push({ what: 'meeting', in: met.stage === 'gathering' ? met.starts_in : null });
    return all.length ? { going: all } : {};
  }
  function endCouncil(t) {
    const called = soon !== null;
    if (called) { later.splice(later.indexOf(soon), 1); soon = null; } else dismiss({ id: council(t).now.id }, t);
    return called ? 'The council is called off. Nobody was asked.' : 'The council is stopped.';
  }
  function callOff({ what }, t) {
    if (!goingAt(t).going?.some((g) => g.what === what)) return refuse('That is over already.');
    if (what === 'meeting') held.stopped = t;
    addTurn('manager', 'dispatch', what === 'council' ? endCouncil(t) : 'The meeting is stopped.', t);
    return ok(managerAt(t));
  }
  const stopThinking = () => { if (busy) { later.splice(later.indexOf(busy), 1); busy = null; planning = false; } };
  function hush({ text }, t) {
    const told = busy !== null && /^\W*(?:no\W+)?(?:wait\W+)?stop\W*$/i.test(text) ? 'stop' : null;
    if (told) { addTurn('you', 'stop', text.trim(), t); stopThinking(); }
    return ok({ ...managerAt(t), heard: told });
  }
  const managerAt = (t) => ({
    ...goingAt(t),
    busy: busy !== null, planning, error: null, unanswered: false, replies: turns.flatMap((x) => (x.told ? itemsAt(x.told, t) : [])).filter((i) => i.reply).length,
    turns: turns.map(({ told, ...x }) => ({ ...x, messages: told ? itemsAt(told, t).map((i) => ({ ...i, text: told.text })) : [] })),
  });
  const plainWords = (s) => s.toLowerCase().replace(/[^\p{L}\p{N} ]/gu, ' ').split(/\s+/).filter((w) => w.length > 2 && !['the', 'and', 'agent', 'one', 'its'].includes(w));
  /** Whom these words mean: the leads with the most of them in their name or project. */
  function named(words, t) {
    const topics = office(t).topics, wanted = plainWords(words);
    const all = here(t).filter((w) => !w.parent && CHATS.includes(w.kind)).map((w) => {
      const has = plainWords(`${w.name} ${topics.find((x) => x.project && x.workers.includes(w.id))?.name ?? ''} ${w.kind}`);
      return { w, hits: wanted.filter((x) => has.includes(x)).length };
    });
    const best = Math.max(0, ...all.map((a) => a.hits));
    return best ? all.filter((a) => a.hits === best).map((a) => a.w) : [];
  }
  function overview(t) {
    const all = here(t), need = all.filter((w) => w.state === 'waiting'), working = all.filter((w) => w.state === 'working' && !w.parent), idle = all.filter((w) => w.state === 'idle' && !w.parent);
    return [need.length ? `${listed(need.map((w) => w.name))} ${need.length > 1 ? 'need' : 'needs'} your answer.` : 'Nobody needs you right now.', working.length ? `Working: ${working.map((w) => w.name).join(', ')}.` : '', idle.length ? `Idle: ${idle.map((w) => w.name).join(', ')}.` : ''].filter(Boolean).join('\n\n');
  }
  const capital = (s) => s[0].toUpperCase() + s.slice(1);
  function answerTo(text, about, t) {
    const words = heard(text), tell = (say, more) => addTurn('manager', 'dispatch', say, t, more);
    const pickOne = (who, what) => {
      const found = named(who, t);
      if (found.length === 1) return found[0];
      const choices = (found.length ? found : here(t).filter((w) => !w.parent && CHATS.includes(w.kind) && w.state !== 'waiting')).slice(0, 4);
      tell(found.length ? 'Which one do you mean?' : `I do not know who "${who}" is. Whom do you mean?`, { choices: choices.map((w) => w.id) });
      asked = what;
      return null;
    };
    let m;
    if (/^stop the team\b/i.test(words)) {
      const team = live(t).at(-1);
      return tell(team ? stopTeam(team.id, t).say : 'No team is at work.', team && { project: team.id });
    }
    if (/^stop\b/i.test(words)) {
      if (soon || council(t).now.state === 'running') return tell(endCouncil(t));
      if (isHeld(t)) { held.stopped = t; return tell('The meeting is stopped.'); }
      return tell('Nothing is going on that I could stop.');
    }
    if ((m = words.match(/^(?:please )?ask the council,?:?\s+(?:to decide |about )?(.+)$/i))) {
      const now = council(t);
      if (soon || now.now.state === 'running') return tell('A council is running already. Wait for it or stop it first.');
      const seats = now.members.filter((s) => s.default), question = capital(m[1]);
      tell(`${listed(seats.map((s) => s.name))} each answer and then vote. ${FREE} It starts in ${LEAD_S} seconds. Type "stop" to call it off.`);
      soon = { at: t + LEAD_S, run: (at) => { soon = null; convene({ question, members: seats.map((s) => s.id) }, at); } };
      return later.push(soon);
    }
    if ((m = words.match(/^let (.+?) and (.+?) (?:talk|speak|discuss)(?: about| over)? (.+)$/i))) {
      const who = [m[1], m[2]].map((n) => named(n, t)[0]);
      if (who.some((w) => !w) || who[0] === who[1]) return tell('I need the names of two agents for that, as they stand on their desks.');
      const result = startMeeting({ ids: who.map((w) => w.id), topic: m[3], rounds: 1 }, t, LEAD_S);
      return tell(result.status === 200 ? `${held.line} They meet in ${LEAD_S} seconds. Type "stop" to call it off.` : `${result.body.message} ${plan({ ids: who.map((w) => w.id), rounds: 1 }, t).left.map((l) => `${l.name}: ${l.why}`).join(' ')}`.trim());
    }
    if (/\b(call|bring).*back\b|\brecall\b/i.test(words)) return tell(recall(t).say);
    if (/\brelease\b/i.test(words)) {
      const { say, released } = release(t, { count: Math.min(8, Number(words.match(/\d+/)?.[0] ?? 4)) || 1 });
      return tell(say, { released });
    }
    if (WISH.test(words) && !about) return tell('Two teams are at work, and that is the most. Stop one first.');
    if (/^start a new\b/i.test(words)) return tell('The real one opens a new terminal for that. This demo cannot.');
    if ((m = words.match(/^(?:tell|ask) (?:everyone|everybody|all)(?: to| that|:)? (.+)$/i))) return tell('', { told: send(everyone(t), capital(m[1]), t) });
    if ((m = words.match(/^pass on what (.+?) said to (.+)$/i))) {
      const from = pickOne(m[1], null), to = from && pickOne(m[2], null);
      return to && tell('', { told: send([to.id], `${from.name} said: Two things are left, the error page and the last three tests.`, t) });
    }
    if ((m = words.match(/^(?:tell|ask) (.+?) (?:to|that|whether|if|what|how|why|when) (.+)$/i))) {
      const w = pickOne(m[1], capital(m[2]));
      return w && tell('', { told: send([w.id], capital(m[2]), t) });
    }
    if (about) {
      const what = asked ?? words;
      asked = null;
      return tell('', { told: send([about], what, t) });
    }
    if (/^what (?:should|do) i do(?: next)?\W*$/i.test(words)) {
      return tell(needed(t).map((i, n) => `${n + 1}. ${i.name}: ${i.words}`).join('\n') || 'Nothing needs you right now, as far as Bullpen can see.');
    }
    addTurn('manager', 'read', `${overview(t)}\n\nThis demo's manager knows only the kinds of things in the list below. The real one is a Claude model.`, t);
  }
  let asked = null;
  function hired(words, t) {
    const team = wish(words, t);
    addTurn('manager', 'dispatch', `Hired ${team.parts.length} made-up agents for ${team.name}. In the real office each one gets a part that fits your words, in a window of its own.`, t, { project: team.id });
  }
  function manage({ text, about = null }, t) {
    if (busy) return refuse('The manager is still on your last message.');
    addTurn('you', 'typed', text.trim(), t);
    planning = !about && WISH.test(text) && live(t).length < 2;
    busy = planning ? { at: t + PLAN_S, run: (at) => { busy = null; planning = false; hired(text.trim(), at); } } : { at: t + THINK_S, run: (at) => { busy = null; answerTo(text, about, at); } };
    later.push(busy);
    return ok(managerAt(t));
  }
  function summary(t) {
    addTurn('manager', 'summary', turns.flatMap((x) => (x.told ? itemsAt(x.told, t) : [])).filter((i) => i.reply).map((i) => `**${i.name}**: ${i.reply.split('\n')[0]}`).join('\n\n'), t);
    return ok(managerAt(t));
  }

  function needed(t) {
    return here(t).filter((w) => !w.parent && w.state === 'waiting').map((w) => ({
      key: `waiting|${w.id}`, kind: 'waiting', id: w.id, name: w.name, words: `Waits for your answer: ${w.activity}`, since: w.since, old: false, press: { act: 'pick' },
    }));
  }

  let writtenAt = null, seenUpto = 0;
  function report(t) {
    const all = here(t), { topics, workers } = office(t), projectOf = (w) => topics.find((x) => x.project && x.workers.includes(w.id))?.name ?? null;
    const written = writtenAt !== null && t >= writtenAt + 3, leads = workers.filter((w) => !w.parent);
    const agents = leads.map((w) => ({
      id: w.id, name: w.name, kind: w.kind, project: projectOf(w), state: w.state, since: w.since, activity: w.activity, still: false, stale: null,
      helpers: all.filter((x) => x.parent === w.id).length, why: w.state === 'waiting' ? 'waiting' : null, stopped: null, unreadable: false,
      line: written && CHATS.includes(w.kind) && w.kind !== 'ollama' ? { did: w.state === 'idle' ? 'Finished what it was asked' : 'Fixed the first of three things', doing: w.state === 'working' ? w.activity : '', needs: w.state === 'waiting' ? 'a yes or no before it deletes old copies' : '', at: wall(writtenAt), old: false } : null, to_write: CHATS.includes(w.kind) && w.kind !== 'ollama',
    }));
    const projects = topics.filter((x) => x.project).map((x) => {
      const ids = agents.filter((a) => a.project === x.name).map((a) => a.id);
      return { name: x.name, agents: ids, needs: agents.filter((a) => ids.includes(a.id) && a.why).length, working: agents.filter((a) => ids.includes(a.id) && a.state === 'working').length, line: null };
    });
    const ended = leads.filter((w) => w.state === 'idle' && w.since).sort((a, b) => b.since - a.since).slice(0, 2);
    return ok({
      at: wall(t), agents, projects, unread: [], unseen: [], helpers: reports(t), needed: needed(t),
      away: { since: wall(-3600), upto: 1, problem: null, gaps: [], agents: seenUpto ? [] : ended.map((w) => ({ id: w.id, name: w.name, state: w.state, events: [{ kind: 'finished', at: w.since, note: 'That is finished.' }] })) },
      usage: usage.map(({ percent, ...u }) => ({ ...u, ...(percent !== undefined && { left: 100 - percent }) })),
      summary: { busy: writtenAt !== null && !written, error: null, missing: written ? 0 : agents.filter((a) => a.to_write).length },
    });
  }

  // Mail between the agents -------------------------------------------------------------

  const LETTERS = [
    [-540, 'port', 'shop', 'Which Python version does the checkout service run on? I am porting the deploy script.', true],
    [-480, 'shop', 'port', 'Python 3.13. The version is pinned in pyproject.toml.', false, 0],
    [9, 'flaky', 'parser', 'The parser test fails about once in ten runs. Did you change its timeout?', true],
    [21, 'parser', 'flaky', 'No. But it reads the clock twice, and midnight can fall between the two.', false, 2],
  ];
  let mailState = 'mail', mailMinutes = 60;
  const mailStops = new Map(), yourMail = [], MAIL_ASK = 26;
  function mailAt(t) {
    const person = (id) => { const w = here(t).find((x) => x.id === id || x.id.endsWith(`:${id}`)); return { address: id, kind: w?.kind ?? 'claude', name: w?.name ?? 'Somebody who left', computer: 'pc', project: null, state: w?.state === 'working' ? 'busy' : 'idle', sure: true, id: w?.id, worker: w?.id ?? null, folder: null, task: null, wakes: null }; };
    const messages = LETTERS.filter(([at]) => at <= t).map(([at, from, to, text, asks, of]) => ({ id: `m${at}`, at: wall(at), from: person(from), to: person(to), text, asks, answers: of === undefined ? null : `m${LETTERS[of][0]}`, steps: t > at + 5 ? [{ at: wall(at + 5), what: 'read', why: '' }] : [], thread: from === 'port' || from === 'shop' ? 'port' : 'flaky' }));
    for (const y of yourMail) for (const to of y.to) messages.push({ id: `y${y.at}${to}`, at: wall(y.at), from: { address: null, kind: 'user', name: 'The user', computer: 'pc', project: null, sure: true }, to: person(to), text: y.text, asks: false, answers: null, steps: [], thread: to === 'port' || to === 'shop' ? 'port' : 'flaky' });
    messages.sort((a, b) => b.at - a.at);
    const talks = {}, asks = [];
    for (const [key, two, began] of [['port', ['port', 'shop'], -540], ['flaky', ['flaky', 'parser'], 9]]) {
      const said = messages.filter((m) => m.thread === key && m.from.kind !== 'user').reverse(), pressed = mailStops.get(key);
      if (!said.length) continue;
      const left = Math.max(0, mailMinutes * 6e4 - (t - (pressed?.at ?? began)) * 1000);
      const talk = { id: key, names: two.map((x) => person(x).name), workers: two.map((x) => person(x).id).filter(Boolean), since: wall(began), left, messages: said.length, lines: said.map((m) => ({ at: m.at, from: m.from.name, text: m.text })), stopped: pressed?.act === 'stop', over: left === 0 };
      if (key === 'port' && t > MAIL_ASK && !pressed) { asks.push({ ...talk, why: 'over' }); Object.assign(talk, { over: true, left: 0 }); }
      talks[key] = talk;
    }
    return { state: mailState, minutes: mailMinutes, trouble: '', computers: [], damaged: 0, folder: '', people: ['port', 'shop', 'flaky', 'parser'].map(person), messages, talks, asks };
  }
  const lettersAt = (t) => mailAt(t).messages.filter((m) => m.from.id && m.to.id && t - (m.at - wall(0)) / 1000 < 30).map((m) => ({ id: m.id, from: m.from.id, to: m.to.id }));

  // The local AIs and their table talk ----------------------------------------------------

  const LOCALS = [['This PC', 'ollama:small-model:8b', 5], ['Nemo', 'far:nemo:ollama:big-model:120b', 61], ['Nemo', 'far:nemo:ollama:spare-model:32b', 19]];
  const LINES = ['Try it on four Sundays and take orders until Friday. Then a day without customers costs a morning and no bread.', 'Four Sundays before Christmas say nothing about March. Take two in winter and two in spring.', 'Nobody has asked the two people who would work then. If one of them says no, the question is over.', 'Count who comes back. One order is curiosity, the second one is a customer.'];
  const roles = new Map([[LOCALS[1][1], { name: 'Nova', character: 'You doubt every number until you know where it comes from.', good_at: 'numbers' }]]), localChats = [];
  const modelOf = (id) => id.split('ollama:')[1], roleOf = (id) => roles.get(id) ?? { name: '', character: '', good_at: '' };
  const isLoaded = (id) => id !== LOCALS[2][1] || localChats.some((c) => c.model === id && c.said.length);
  const listChats = (id) => localChats.filter((c) => !id || c.model === id).map((c) => ({ id: c.id, model: c.model, at: wall(c.at), messages: c.said.length, title: c.said[0]?.text ?? 'New conversation', writing: false })).reverse();
  function localsAt() {
    const names = [...new Set(LOCALS.map(([name]) => name))];
    return ok({ computers: names.map((name) => ({ name, trouble: '', models: LOCALS.filter(([where]) => where === name).map(([, id, gb]) => ({ id, model: modelOf(id), gb, loaded: isLoaded(id), name: roleOf(id).name, role: '' })) })), chats: listChats(), projects: [], lengths: ['short', 'normal', 'long'], broken: [], most: 30 });
  }
  function localLook({ model }) {
    const [computer, , gb] = LOCALS.find(([, id]) => id === model), loaded = isLoaded(model);
    const before = { loaded, gb, there: loaded ? [] : [{ model: 'big-model:120b', gb: 61, busy: false }], goes: [], may: loaded ? [] : ['big-model:120b'], stuck: [], slow: false, full: false, free_gb: 48, chip: 4, speaker: '', busy: [], picture: false, gate: computer !== 'This PC', last: { seconds: 22, at: 0 } };
    return ok({ role: roleOf(model), computer, chats: listChats(model), about: { thinks: false, levels: false, context: null }, before });
  }
  function localChat(c, t) {
    const messages = c.said.flatMap((m) => [{ role: 'user', text: m.text, at: wall(m.at) }, ...(t >= m.at + 4 ? [{ role: 'assistant', text: m.reply, at: wall(m.at + 4), seconds: 4 }] : [])]), last = c.said.at(-1);
    const shown = last && t < last.at + 4 ? last.reply.slice(0, Math.floor(last.reply.length * (t - last.at) / 4)) : null;
    return ok({ id: c.id, model: c.model, title: c.said[0]?.text ?? '', think: false, length: 'normal', count: messages.length, messages, from: 0, writing: shown === null ? null : { doing: 'Reading', text: shown, thought: '', stopping: false } });
  }
  function newLocal({ model }, t) {
    localChats.push({ id: `l${localChats.length + 1}`, model, at: t, said: [] });
    return localChat(localChats.at(-1), t);
  }
  const chatAt = (act) => (body, t) => { const c = localChats.find((x) => x.id === body.chat); return c ? act(c, body, t) : refuse('That conversation is no longer there.'); };
  const sayLocal = chatAt((c, { text }, t) => { Object.assign(c, { at: t }).said.push({ text, at: t, reply: REPLIES[c.said.length % REPLIES.length] }); return localChat(c, t); });

  let talk = null;
  const seatsOf = (ids) => ids.map((id) => ({ id, name: roleOf(id).name || modelOf(id), label: roleOf(id).name || modelOf(id).split(':')[0], kind: 'local', here: true, note: '', turns: 0, place: null, good_at: '' }));
  function planTalk({ ids, rounds, minutes }) {
    const chairs = seatsOf(ids).map((s) => ({ id: s.id, name: s.label })), can = ids.length > 1;
    return ok({ can, lines: can ? [`Up to ${rounds * ids.length} turns in ${rounds} rounds, then ${chairs[0].name} sums it up. After ${minutes} minutes it asks you.`, FREE] : ['Choose at least two.'], left: [], chairs, chair: chairs[0]?.id ?? '', key: 'demo', here: [] });
  }
  function talkAt(t) {
    if (!talk) return null;
    const { ids, topic, rounds, minutes, at, ended, words } = talk, seats = seatsOf(ids), most = Math.min(rounds * ids.length, LINES.length), end = ended ?? t;
    const done = Math.min(most, Math.floor((end - at) / 4)), over = ended !== undefined || done >= most, who = seats[done % seats.length];
    const said = LINES.slice(0, done).map((text, i) => ({ who: ids[i % ids.length], label: seats[i % ids.length].label, text, seconds: 4, round: 1 + Math.floor(i / ids.length), at: at + 4 * i + 4 }));
    const entries = [...said, ...words].sort((a, b) => a.at - b.at).map((e, n) => ({ ...e, n, at: wall(e.at) })), line = LINES[done] ?? '';
    return { id: 'talk', topic, state: over ? 'done' : 'talking', active: !over, round: 1 + Math.floor(Math.min(done, most - 1) / ids.length), rounds, minutes, left: minutes * 60 - (end - at), used: end - at, soon: false, needs: false, seats, speaking: over ? null : who.id, doing: null, partial: over ? '' : line.slice(0, Math.floor(line.length * ((t - at) % 4) / 4)), called: null, count: entries.length, entries, note: '', error: '', again: false, ending: false, cost_usd: 0, untold: 0, up_to_usd: 0, chair: seats[0].label, names: seats.map((s) => s.label), last: null, summary: over ? { result: ['Four trial Sundays, with orders until Friday.'], differ: ['Which four Sundays say most.'], open: ['Who works on Sundays?'] } : null };
  }
  const tableNow = (t) => ok({ table: talkAt(t) });
  const startTalk = ({ ids, topic, rounds, minutes }, t) => { talk = { ids, topic, rounds, minutes, at: t, words: [] }; return tableNow(t); };
  const noTalk = () => refuse('The demo cannot do that.');

  // What the page asks -----------------------------------------------------------------

  const ROUTES = {
    'talk/look': look,
    'talk/say': say,
    'talk/chat': ({ worker }, t) => ok(chatOf(worker, t)),
    'talk/give': ({ worker }, t) => say({ worker, text: 'Notes from the chudlings: check what they found.', load: false }, t),
    'talk/work': () => ok({ text: '--- a/src/total.js\n+++ b/src/total.js\n@@ -88 +88 @@\n-  return sum - discount;\n+  return sum;\n', whole: true }),
    'talk/allow': ({ worker }, t) => ok(chatOf(worker, t)),
    'talk/draft': () => ok(),
    'talk/window': () => ok(),
    'talk/away': ({ findings }) => ok({ away: findings?.length ?? 0 }),
    'talk/stop': ({ worker }, t) => ok({ say: worker?.startsWith('crew:') ? recall(t, worker).say : 'This is a demo, so nothing was stopped.' }),
    'talk/open': (_, t) => ok({ drafts: {}, workers: [...chats.keys()].filter((id) => chatOf(id, t).messages.some((m) => !m.replyDone)) }),
    'answer/view': view,
    'answer/reply': reply,
    'loudspeaker/audience': (_, t) => ok({ agents: audience(t) }),
    'loudspeaker/send': ({ ids, text, plain = false }, t) => {
      if (plain || !WISH.test(text)) return ok({ id: send(ids ?? everyone(t), text, t).id });
      const taken = manage({ text }, t);
      return taken.status === 200 ? ok({ manager: true }) : taken;
    },
    'loudspeaker/status': ({ id }, t) => { const m = sent.find((x) => x.id === id); return m ? ok({ id, text: m.text, items: itemsAt(m, t) }) : refuse('Bullpen no longer has this message.', 404); },
    'waiting/cancel': ({ id }, t) => {
      const [of, who] = id.split('|'), item = sent.find((m) => m.id === of)?.items.find((i) => i.id === who), cancelled = Boolean(item) && t < item.begin;
      if (cancelled) item.cancelled = true;
      return ok({ cancelled });
    },
    'manager/status': (_, t) => ok(managerAt(t)),
    'manager/say': manage,
    'manager/again': (_, t) => ok(managerAt(t)),
    'manager/summary': (_, t) => summary(t),
    'manager/stop': (_, t) => { stopThinking(); return ok(managerAt(t)); },
    'manager/hush': hush,
    'manager/calloff': callOff,
    'manager/reset': (_, t) => { turns = []; asked = null; return ok(managerAt(t)); },
    'manager/report': (_, t) => report(t),
    'manager/report/write': (_, t) => { writtenAt = t; return report(t); },
    'manager/report/stop': (_, t) => { writtenAt = null; return report(t); },
    'manager/report/seen': ({ upto }, t) => { seenUpto = upto; return report(t); },
    'meeting/plan': (body, t) => ok(plan(body, t)),
    'meeting/start': (body, t) => startMeeting(body, t),
    'meeting/status': (_, t) => ok({ meeting: meetingAt(t) }),
    'meeting/stop': (_, t) => { if (isHeld(t)) held.stopped = t; return ok({ meeting: meetingAt(t) }); },
    'crew/status': (_, t) => ok({ most: 8, budget_usd: 0.5, minutes: 5, helpers: reports(t), places: office(t).topics.filter((x) => x.project).map((x) => ({ name: x.name, project: x.name, folder: `C:\\work\\${x.name}`, active: x.active > 0 })) }),
    'crew/release': (body, t) => ok(release(t, body)),
    'phone/about': () => ok({ on: false }),
    mail: (_, t) => ok(mailAt(t)),
    'mail/switch': ({ state, minutes }, t) => { mailState = state ?? mailState; mailMinutes = minutes ?? mailMinutes; return ok(mailAt(t)); },
    'mail/decide': ({ id, act }, t) => { mailStops.set(id, { act, at: t }); return ok(mailAt(t)); },
    'mail/say': ({ to, text }, t) => { yourMail.push({ at: t, to, text }); return ok({ said: 'Sent.', view: mailAt(t) }); },
    'locals/view': localsAt,
    'locals/look': localLook,
    'locals/role': ({ model, ...role }) => { roles.set(model, role); return ok({ role }); },
    'locals/new': newLocal,
    'locals/chat': chatAt((c, _, t) => localChat(c, t)),
    'locals/say': sayLocal,
    'locals/stop': chatAt((c, _, t) => localChat(c, t)),
    'locals/forget': chatAt((c) => { localChats.splice(localChats.indexOf(c), 1); return ok({ model: c.model }); }),
    'table/people': () => ok({ clouds: [], sessions: [], looking: false, rounds: [2, 4, 6], minutes: [15, 30, 60], past: [] }),
    'table/plan': planTalk,
    'table/start': startTalk,
    'table/status': (_, t) => tableNow(t),
    'table/say': ({ text }, t) => { talk.words.push({ who: 'user', label: 'You', text, round: 1, at: t }); return tableNow(t); },
    'table/end': (_, t) => { talk.ended = t; return tableNow(t); },
    ...Object.fromEntries(['call', 'pause', 'go', 'skip', 'more', 'again', 'read'].map((what) => [`table/${what}`, noTalk])),
    'project/list': (_, t) => ok({ projects: allTeams(t) }),
    'project/stop': ({ id }, t) => { const done = stopTeam(id, t); return done ? ok(done) : refuse('That team is not at work any more.'); },
    'project/join': () => refuse('The demo cannot do that.'),
    'project/rest': () => refuse('The demo cannot do that.'),
    'crew/recall': ({ id }, t) => ok(recall(t, id)),
  };
  const staff = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    const t = now(), path = String(url).replace(/^\/?api\//, '');
    settle(t);
    if (Object.hasOwn(ROUTES, path)) {
      const { status, body } = ROUTES[path](options?.body ? JSON.parse(options.body) : {}, t);
      return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
    }
    const answer = await staff(url, options);
    return path === 'state' ? new Response(JSON.stringify({ ...await answer.json(), meeting: meetingAt(t), table: talkAt(t), mail: { letters: lettersAt(t), trouble: '', asks: mailAt(t).asks, unread: {} } }), { status: 200, headers: { 'Content-Type': 'application/json' } }) : answer;
  };
})();
