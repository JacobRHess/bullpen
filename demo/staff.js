// Made-up staff for the hosted demo. It answers what the page asks its local server.
(() => {
  const opened = Date.now(), MIN = 60, HOUR = 3600, DAY = 86400;

  // The page reads from the start of an id whether somebody can take a message, as with the real ones.
  const CHATS = ['claude', 'codex', 'opencode'];
  const lead = (id, kind, name, folder, extra = {}) => ({ id: CHATS.includes(kind) ? `${kind}:${id}` : id, kind, name, folder, ...extra });
  const crew = (parent, kind, names, come, go, gap = 1.2) => names.map((name, i) => ({ id: `${parent}-${i}`, kind, name, parent, come: come + i * gap, go: go + ((i * 7) % names.length) * 2.5 }));

  // `come` and `go` are seconds into the two-minute day; without them somebody is always there.
  // `plan` lists [second, state] changes. `idleFor` is how long an idle worker had already been idle.
  const LENGTH = 120;
  const STAFF = [
    lead('shop', 'claude', 'Rebuild the checkout page', 'C:\\work\\shop'),
    ...crew('claude:shop', 'claude', ['Map the old checkout', 'Check card errors', 'Check the wording', 'Test on small screens', 'Write the tests', 'Review security', 'Review speed', 'Look for dead code', 'Try to break it'], 5, 78),
    ...crew('claude:shop-0', 'claude', ['Find the old styles', 'List the old forms'], 12, 70),
    ...crew('claude:shop-5', 'claude', ['Check the login'], 18, 74),
    lead('docs', 'claude', 'Move the docs to the new site', 'C:\\work\\docs'),
    ...crew('claude:docs', 'claude', ['Fix broken links', 'Convert the tables', 'Rename the images', 'Check the examples', 'Build the index'], -1, 96),
    lead('flaky', 'claude', 'Find the flaky test', 'C:\\work\\api', { plan: [[0, 'working'], [16, 'waiting'], [40, 'working'], [100, 'idle']] }),
    lead('notes', 'claude', 'Write the release notes', 'C:\\work\\api', { plan: [[0, 'working'], [28, 'idle'], [90, 'working']] }),
    lead('invoice', 'claude', 'Sort the invoices', 'C:\\work\\books', { come: 12, go: 88 }),
    lead('recipe', 'claude', 'Plan the garden', 'C:\\home\\garden', { plan: [[0, 'idle']], idleFor: 50 * MIN }),
    lead('spike', 'claude', 'Old experiment, never closed', 'C:\\work\\spikes', { plan: [[0, 'idle']], idleFor: 9 * DAY }),

    lead('port', 'codex', 'Port the scripts to Python', 'C:\\work\\scripts'),
    ...crew('codex:port', 'codex', ['Read the old scripts', 'Compare the output'], 20, 84),
    lead('parser', 'codex', 'Speed up the parser', 'C:\\work\\parser', { plan: [[0, 'idle'], [34, 'working'], [108, 'idle']], idleFor: 25 * MIN }),
    lead('weekend', 'codex', 'Weekend project', 'C:\\home\\weekend', { plan: [[0, 'idle']], idleFor: 3 * DAY }),
    lead('tidy', 'opencode', 'Tidy the config files', 'C:\\work\\config', { plan: [[0, 'working'], [52, 'waiting'], [70, 'working'], [104, 'idle']] }),
    lead('night', 'opencode', 'Name the backup jobs', 'C:\\work\\backup', { plan: [[0, 'idle']], idleFor: 2 * HOUR }),

    lead('ollama', 'ollama', 'small-model:8b', null, { service: { working: 'Generating', open: 'Loaded and ready' }, plan: [[0, 'open'], [24, 'working'], [62, 'open']] }),
    lead('comfy', 'comfyui', 'ComfyUI', null, { service: { working: 'Making an image, 2 queued', idle: 'Queue empty' }, plan: [[0, 'working'], [58, 'idle'], [80, 'working']] }),
    lead('far-model', 'ollama', 'big-model:120b', null, { place: 'Nemo', service: { working: 'Generating', open: 'Loaded and ready' }, plan: [[0, 'working'], [46, 'open'], [70, 'working']] }),
    lead('far-spare', 'ollama', 'spare-model:32b', null, { place: 'Nemo', service: { idle: 'Not loaded' }, plan: [[0, 'idle']] }),
    lead('far-backup', 'claude', 'Check the backups', 'C:\\home\\backups', { place: 'Nemo', plan: [[0, 'working'], [66, 'idle']] }),
    lead('desktop', 'claude-desktop', 'Claude desktop app', null, { plan: [[0, 'open']] }),
    lead('copilot', 'copilot', 'Copilot', null, { plan: [[0, 'open']] }),
    lead('gemini', 'gemini', 'Gemini CLI', null, { plan: [[0, 'open']], come: 44, go: 112 }),
  ];

  // Steps of [seconds, step]. A working agent goes through one of these again and again.
  const thought = (text) => ({ kind: 'thought', text, tokens: 40 + text.length }), quiet = (tokens) => ({ kind: 'thought', text: '', tokens });
  const said = (text) => ({ kind: 'said', text }), countLines = (text) => text.split('\n').length;
  const did = (title, text, result, failed = false) => ({ kind: 'did', title, text, result, failed, result_lines: countLines(result), outcome: failed ? 'failed' : null, ...(failed && { reason: result }) });
  const edited = (title, path, before, after) => ({ ...did(title, path, 'The file has been updated.'), tool: 'Edit', before, after, every: false });
  const STORIES = [
    [
      [3, thought('The total is worked out twice, once on the page and once on the server. If they round differently, a customer sees one price and pays another. I should find both places before I change either.')],
      [5, did('Searching files', 'pattern: roundPrice\npath: src', 'src/cart/total.js:14\nsrc/server/charge.js:52')],
      [4, did('Reading total.js', 'file_path: C:\\work\\shop\\src\\cart\\total.js', 'export function total(items) {\n  return roundPrice(items.reduce((sum, i) => sum + i.price * i.count, 0));\n}')],
      [2, quiet(212)],
      [7, did('Run the tests', 'npm test', 'FAIL  total.test.js\n  adds three items at 0.10\n    expected 0.3\n    received 0.30000000000000004\n\n1 failed, 41 passed', true)],
      [4, said('One test fails, and it is a real bug: prices are added as decimals. I will add them as whole cents.')],
      [4, edited('Editing total.js', 'C:\\work\\shop\\src\\cart\\total.js', 'sum + i.price * i.count', 'sum + i.cents * i.count')],
      [8, did('Run the tests again', 'npm test', '42 passed')],
      [3, said('All 42 tests pass. Next I will check the server side in the same way.')],
    ],
    [
      [4, did('List the pages', 'ls docs/pages', 'getting-started.md\ninstall.md\nsettings.md\nshortcuts.md')],
      [2, quiet(96)],
      [6, did('Check every link', 'npx linkcheck docs/', '118 links, 3 broken\n  install.md -> /old/setup\n  settings.md -> /old/theme\n  shortcuts.md -> /old/keys', true)],
      [3, thought('All three broken links point into the old folder. One redirect would hide the problem, but the pages have new names, so I will fix the links themselves.')],
      [5, edited('Editing install.md', 'C:\\work\\docs\\pages\\install.md', '/old/setup', '/install')],
      [5, did('Check every link', 'npx linkcheck docs/', '118 links, 2 broken\n  settings.md -> /old/theme\n  shortcuts.md -> /old/keys', true)],
      [3, said('One down, two to go.')],
    ],
    [
      [3, quiet(340)],
      [6, did('Time the slow part', 'python -m timeit -s "import parse" "parse.run()"', '20 loops, best of 5: 14.2 msec per loop')],
      [4, did('Reading parse.py', 'file_path: parse.py', 'def run(text=SAMPLE):\n    lines = []\n    for line in text.split("\\n"):\n        lines = lines + [clean(line)]\n    return lines')],
      [3, thought('It copies the whole list for every line. Appending should make this much faster on long files.')],
      [4, edited('Editing parse.py', 'parse.py', 'lines = lines + [clean(line)]', 'lines.append(clean(line))')],
      [6, did('Time the slow part', 'python -m timeit -s "import parse" "parse.run()"', '500 loops, best of 5: 0.61 msec per loop')],
      [3, said('It went from 14.2 to 0.61 milliseconds. I will run the full tests before calling it done.')],
    ],
  ];
  const HISTORY = 90, MAX_STEPS = 60;

  // An invented team, hired in one go. `at` counts the seconds since it was hired: who walks in when, and what they do.
  const HARBOR = {
    id: 'harbor', name: 'harbor', goal: 'A page where people sign up for game nights at the harbour cafe',
    words: 'I want this project: a page where people can sign up for our game nights, with a reminder by mail the day before',
    parts: [
      { key: 'tests', role: 'Tests', tool: 'claude', joins: true, about: 'Tries every form and joins the parts', at: 1, plan: [[1, 'working'], [26, 'waiting']] },
      { key: 'page', role: 'Page', tool: 'claude', about: 'The calendar page and the sign-up form', at: 4, plan: [[4, 'working']], helpers: ['Draw the calendar', 'Write the form', 'Check it on a phone'] },
      { key: 'server', role: 'Server', tool: 'claude', about: 'The server that keeps the sign-ups', at: 6, plan: [[6, 'working']], helpers: ['Store the sign-ups', 'Limit the seats'] },
      { key: 'mails', role: 'Mails', tool: 'codex', about: 'The reminder the day before', at: 8, plan: [[8, 'working'], [60, 'idle']] },
    ],
  };
  const PRETEND = [
    { key: 'build', role: 'Builder', tool: 'claude', joins: true, about: 'The core, and joins the parts', at: 1, plan: [[1, 'working']], helpers: ['Set up the folder', 'Write the core'] },
    { key: 'look', role: 'Look', tool: 'claude', about: 'What people see and press', at: 4, plan: [[4, 'working']], helpers: ['Try three layouts'] },
    { key: 'tests', role: 'Tests', tool: 'claude', about: 'Tries it all and reports what breaks', at: 6, plan: [[6, 'working'], [40, 'waiting']] },
  ];
  const teams = [];
  function hire(team, hired) {
    const mark = teams.some((x) => x.mark === 0 && x.gone === undefined) ? 1 : 0, made = { ...team, hired, mark };
    made.parts = team.parts.map((x) => ({ ...x, folder: `C:\\work\\${team.name}${x.joins ? '' : `-wt-${x.key}`}`, worker: `${x.tool}:${team.id}:${x.key}` }));
    for (const x of made.parts) {
      STAFF.push(lead(`${team.id}:${x.key}`, x.tool, x.role, x.folder, { hired: hired + x.at, plan: x.plan.map(([at, s]) => [hired + at, s]), team: made, part: x }));
      (x.helpers ?? []).forEach((name, i) => STAFF.push({ id: `${x.worker}-${i}`, kind: x.tool, name, parent: x.worker, hired: hired + x.at + 9 + i * 1.5, team: made }));
    }
    teams.push(made);
    return made;
  }
  hire(HARBOR, 5);

  const day = (t) => t % LENGTH;
  function present(p, t) {
    if (p.hired !== undefined) return t >= p.hired && !(t >= p.team.gone);
    if (p.come === undefined) return true;
    return day(t) >= p.come && day(t) < p.go;
  }

  // Everything one person goes through in the day that second t falls in: [{state, start, end}].
  function spansOf(p, t) {
    if (p.hired !== undefined) return (p.plan ?? [[p.hired, 'working']]).map(([start, state], i, all) => ({ state, start, end: all[i + 1]?.[0] ?? Infinity }));
    const from = t - day(t), first = from === 0;
    if (!p.plan) return [{ state: 'working', start: p.come === undefined ? -HISTORY : from + p.come, end: Infinity }];
    const spans = p.plan.map(([at, state], i) => ({ state, start: from + at, end: p.plan[i + 1] ? from + p.plan[i + 1][0] : Infinity }));
    const before = p.plan.at(-1);
    if (p.plan.length === 1) spans[0].start = -(p.idleFor ?? HISTORY);
    else if (first) spans[0].start = -(spans[0].state === 'idle' ? p.idleFor : HISTORY);
    else if (before[1] === spans[0].state) spans[0].start = from - LENGTH + before[0];
    // Whoever gets the user's answer goes on at once.
    const asked = spans.findIndex((s) => s.state === 'waiting' && p.answered >= s.start && p.answered < s.end);
    if (asked >= 0) spans[asked].end = spans[asked + 1].start = p.answered;
    if (spans[0].state === 'idle') spans.unshift({ state: 'working', start: spans[0].start - HISTORY, end: spans[0].start });
    return spans;
  }

  const SORTS = [[/^Run the tests/, 'test'], [/^Reading/, 'read'], [/^Searching/, 'search'], [/^Editing/, 'edit']];
  const sortOf = (s) => (s.kind === 'thought' ? 'think' : s.kind === 'said' ? 'say' : s.kind !== 'did' ? s.kind.replace('made', 'make') : s.failed ? 'failed' : SORTS.find(([title]) => title.test(s.title))?.[1] ?? 'run');

  // The same rules as thoughts.py: the last words, unless many steps came after them, and the step they are on.
  function thoughtOf(state, activity, steps) {
    if (state === 'waiting') return { kind: 'ask', by: 'does', text: activity, now: steps.at(-1).title, at: null };
    const words = steps.findLast((s) => s.kind !== 'did' && s.text), last = steps.at(-1);
    const now = last.kind === 'did' ? `${last.title}${last.failed ? ', failed' : ''}` : activity;
    if (words && words.kind !== 'told') return { kind: sortOf(last), by: words.kind, text: words.text, now: state === 'working' ? now : null, at: stamp(words.at) };
    return state === 'working' ? { kind: sortOf(last).replace('told', 'think'), by: 'does', text: now, now: null, at: null } : null;
  }

  const spanAt = (p, t) => spansOf(p, t).find((s) => t >= s.start && t < s.end);

  function storyOf(p, t) {
    const spans = spansOf(p, t).filter((s) => s.start <= t), story = STORIES[STAFF.indexOf(p) % STORIES.length];
    const steps = [{ kind: 'told', at: spans[0].start, text: `${p.name}.` }];
    let next = 0;
    for (const { state, start, end } of spans) {
      if (state === 'idle') steps.push({ ...said('That is finished. Tell me if you want anything changed.'), at: start });
      if (state === 'waiting') steps.push(during({ ...did('Delete the old copies', 'rm -r old/', 'Removed 14 files.'), at: start }, end, t));
      if (state !== 'working') continue;
      for (let at = start; at < t; next++) {
        const [length, step] = story[next % story.length], done = at + length;
        if (done > end || (done > t && step.kind !== 'did')) break;
        steps.push(step.kind === 'did' ? during({ ...step, at }, done, t) : { ...step, at: done });
        at = done;
      }
    }
    return steps.slice(-MAX_STEPS);
  }

  const during = (step, done, t) => {
    if (done <= t) return { ...step, running: false, ended: done };
    const { reason, ...rest } = step;
    return { ...rest, running: true, failed: false, outcome: 'still going', result: null, result_lines: 0 };
  };

  // What the blackboard lists: each project folder with somebody at work in it, otherwise the session itself.
  function topicsOf(workers) {
    const found = new Map(), byId = new Map(workers.map((w) => [w.id, w]));
    for (const w of workers) {
      let boss = w;
      while (byId.has(boss.parent)) boss = byId.get(boss.parent);
      const folder = boss.detail.folder;
      if (!folder) continue;
      const project = folder.startsWith('C:\\work\\'), name = project ? folder.split('\\').at(-1).replace(/-wt-.*/, '') : boss.name, topic = found.get(name) ?? { name, project, active: 0, workers: [] };
      topic.workers.push(w.id);
      if (w.state === 'working') topic.active++;
      found.set(name, topic);
    }
    return [...found.values()].sort((a, b) => b.active - a.active || (a.name < b.name ? -1 : 1));
  }

  const USAGE = [
    { name: 'Claude, week', percent: 58, note: 'Resets in 3 days' },
    { name: 'Codex, 5 hours', percent: 72, resets: opened + 2 * HOUR * 1000, at: new Date(opened).toISOString() },
    { name: 'Codex, week', percent: 31, resets: opened + 4 * DAY * 1000, at: new Date(opened).toISOString() },
    { name: 'OpenCode spent', amount: '$3.20', note: 'All time, by its own count', used: opened },
  ];

  // A pretend Memorizer: it goes through the motions and saves nothing.
  const memories = [];
  const RUNS = [[2, 'reading'], [7, 'writing']];
  const memoriesAt = (t) => memories.map(({ start, ...job }) => {
    const state = RUNS.find(([until]) => t - start < until)?.[1] ?? 'saved';
    const over = state === 'saved';
    return { ...job, state, keep: over ? null : job.keep, closed: over && job.keep === 'yes' && STAFF.find((p) => p.id === job.worker).kind === 'claude', note: over ? 'The demo only pretends, so no files were saved.' : null };
  });

  function memorize(id, t) {
    const p = STAFF.find((x) => x.id === id);
    if (!p || !present(p, t)) return refuse('It has left the office.');
    if (spanAt(p, t).state !== 'idle') return refuse('It is not idle. Try again when it has finished.');
    if (memoriesAt(t).some((j) => j.worker === id && j.state !== 'saved')) return refuse('It is being memorized right now.');
    memories.push({ n: memories.length + 1, worker: id, name: p.name, folder: null, keep: 'yes', at: wall(t), start: t });
    return answer(200, memoriesAt(t).at(-1));
  }
  function keepOpen(n, t) {
    const job = memories.find((j) => j.n === n);
    if (memoriesAt(t).find((j) => j.n === n)?.keep !== 'yes') return refuse('It is too late for that.');
    job.keep = 'kept';
    return answer(200, memoriesAt(t).find((j) => j.n === n));
  }
  const refuse = (why) => new Response(why, { status: 409 });

  const holding = (steps) => 21000 + steps.length * 1370;
  const wall = (t) => opened + Math.round(t * 1000);

  function state(t) {
    const closed = new Set(memoriesAt(t).filter((j) => j.closed).map((j) => j.worker));
    const workers = STAFF.filter((p) => present(p, t) && !closed.has(p.id)).map((p) => {
      const { state: now, start } = spanAt(p, t), detail = { tool: 'Demo' };
      if (p.folder) detail.folder = p.folder;
      let activity = null, context = null;
      if (p.service) activity = p.service[now];
      else if (now === 'waiting') activity = 'Permission prompt';
      else if (now === 'working') {
        const steps = storyOf(p, t), last = steps.at(-1);
        context = holding(steps);
        activity = last.kind === 'did' && last.running ? last.title : 'Thinking';
      }
      const thought = p.service ? (now === 'working' ? { kind: p.id === 'comfy' ? 'make' : 'run', by: 'does', text: activity, now: null, at: null } : null) : now === 'open' ? null : thoughtOf(now, activity, storyOf(p, t));
      const project = p.part && { id: p.team.id, name: p.team.name, key: p.part.key, role: p.part.role, mark: p.team.mark };
      return { id: p.id, kind: p.kind, name: p.name, state: now, ...(thought && { thought }), since: p.service || now === 'open' ? null : wall(start), activity, context, detail, ...(p.parent && { parent: p.parent }), ...(project && { project }), ...(p.place && { place: p.place }) };
    });
    const busy = workers.some((w) => (w.kind === 'comfyui' || w.kind === 'ollama') && w.state === 'working');
    return { at: wall(t), workers, projects: teams.filter((x) => t >= x.hired && !(t >= x.gone)).map((x) => teamAt(x, t)), topics: topicsOf(workers), usage: USAGE, memories: memoriesAt(t), errors: {}, unread: [], gpu_silent: false, gpu: { name: 'Demo GPU', util: busy ? 88 + (Math.floor(t / 4) % 9) : 6, used: busy ? 11200 : 4300, total: 16376 } };
  }

  function brain(id, t) {
    const p = STAFF.find((x) => x.id === id);
    if (!p || !present(p, t)) return null;
    if (p.id === 'comfy') return paintings(p, t);
    if (p.service || spanAt(p, t).state === 'open') return { steps: null };
    const steps = storyOf(p, t);
    const task = p.parent ? `${p.name}. Look only at your own part, change nothing outside it, and report what you find in a few plain sentences.` : `${p.name}.`;
    return { task, more: false, context: holding(steps), steps: steps.map(dated) };
  }

  const dated = (s) => ({ ...s, sort: sortOf(s), at: stamp(s.at), ...(s.ended !== undefined && { ended: stamp(s.ended) }) });
  const stamp = (at) => new Date(wall(at)).toISOString();

  const MOTIFS = ['a harbour at dawn, soft light', 'a red teapot on a blue cloth', 'a small robot watering plants', 'a lighthouse in the snow'];
  function paintings(p, t) {
    const steps = [];
    for (let at = -80, n = 0; at < t; at += 26, n++) {
      if (spanAt(p, Math.max(0, at)).state !== 'working') continue;
      const done = at + 22;
      steps.push({ kind: 'made', at, tool: 'ComfyUI', title: 'Making a picture', pictures: [], text: MOTIFS[n % MOTIFS.length], failed: false, running: done > t, outcome: done > t ? 'still going' : null, result: done > t ? null : 'The picture itself is left out of this demo.' });
    }
    return { task: null, more: false, context: null, steps: steps.slice(-MAX_STEPS).map(dated) };
  }

  const HUNTS = [
    ['Looking for a bug', 'The total ignores a discount of 100 percent.', 'src/total.js', 41],
    ['Looking for a missing test', 'Nothing tests an empty basket.', 'src/basket.js', 12],
    ['Looking for loose ends', 'The README names a flag that is gone.', 'README.md', 30],
  ];
  const released = [], HUNT_SECONDS = 40, MOST = 8, AT_ONCE = 4, FIRST_FIND = 14;
  const HUNTING = ['Heading out', 'Searching files', 'Reading a file', 'Searching files', 'Reading a file'];
  const seen = new Map(), dismissed = new Set();
  const hunting = (t) => released.filter((h) => t < h.at + HUNT_SECONDS && h.recalled === undefined);
  const projectOf = (p) => p.folder.split('\\').at(-1);
  function release(t, { count = AT_ONCE, project = null, task = null } = {}) {
    const n = Math.min(count, MOST - hunting(t).length), now = [], all = STAFF.filter((p) => !p.parent && !p.service && p.folder?.startsWith('C:\\work') && present(p, t)), here = project ? all.filter((p) => projectOf(p) === project) : all;
    if (!here.length) return { released: [], asked: count, say: `Nobody works on ${project ?? 'a project'} right now, so no chudling went there.` };
    const crowd = (p) => hunting(t).filter((h) => h.lead === p).length + (spanAt(p, t).state === 'idle' ? 2 : 0);
    for (let i = 0; i < n; i++) {
      const [name, say, file, line] = HUNTS[released.length % HUNTS.length], lead = [...here].sort((a, b) => crowd(a) - crowd(b))[0];
      const h = { id: `crew:${released.length}`, name: task ?? name, task, say, file, line, lead, at: t };
      released.push(h);
      now.push(h.id);
    }
    return { released: now, asked: count, say: n ? `${n} made-up ${n === 1 ? 'chudling' : 'chudlings'} went out. In the real office they read your projects.` : 'All of them are out already.' };
  }
  function recall(t, id = null) {
    const back = hunting(t).filter((h) => id === null || h.id === id);
    for (const h of back) h.recalled = t;
    return { say: back.length ? `${back.length === 1 ? 'One chudling is' : `${back.length} chudlings are`} back in the nest.` : 'Nobody was out.' };
  }
  // The first finding comes after a while, the second one at the end.
  const foundBy = (h, at) => { const t = Math.min(at, h.recalled ?? Infinity); return huntOf(h, t); };
  const huntOf = (h, t) => (t >= h.at + HUNT_SECONDS ? 2 : t >= h.at + FIRST_FIND ? 1 : 0);
  function reportOf(h, t) {
    const n = foundBy(h, t), found = { title: h.say, file: h.file, exists: true, detail: 'This is an invented finding for the demo.' }, project = projectOf(h.lead);
    const state = n > 1 ? 'done' : h.recalled === undefined ? 'working' : 'recalled', over = state === 'done' ? h.at + HUNT_SECONDS : h.recalled;
    return { id: h.id, name: h.name, task: h.task, project, place: project, folder: h.lead.folder, state, started: wall(h.at), ended: state === 'working' ? null : wall(over), say: n ? h.say : null, error: null, cost_usd: null, helped: h.lead.id, helped_name: h.lead.name, new: seen.get(h.id) !== n, findings: [found, { ...found, line: h.line + 20 }].slice(0, n).map((f) => ({ line: h.line, ...f })) };
  }
  const reports = (t) => released.filter((h) => !dismissed.has(h.id)).reverse().map((h) => reportOf(h, t));
  function withCrew(s, t) {
    const here = new Set(s.workers.map((w) => w.id));
    const out = hunting(t).map((h) => {
      const activity = HUNTING[Math.min(4, Math.floor((t - h.at) / 6))];
      return { id: h.id, kind: 'claude', name: h.name, state: 'working', since: wall(h.at), activity, thought: { kind: /Search/.test(activity) ? 'search' : 'read', by: 'does', text: activity, now: null, at: null }, detail: { started: wall(h.at), reports_to: h.lead.name }, parent: 'manager', ...(here.has(h.lead.id) && { helps: h.lead.id }) };
    });
    const crew = released.filter((h) => foundBy(h, t) && !dismissed.has(h.id)).reverse().map((h) => reportOf(h, t));
    return { ...s, workers: [...s.workers, ...out], crew };
  }
  function setSeen({ ids }, t) {
    for (const h of released) if (ids.includes(h.id)) seen.set(h.id, foundBy(h, t));
    return answer(200, {});
  }

  const saved = (days, title, tool, project, summary, todo) => ({
    key: `${project}/${title}`, at: new Date(opened - days * 864e5).toISOString(), title, tool, project, folder: `C:\\work\\${project}`, steps: 120 + days * 31, summary,
    resume: { claude: 'claude --resume demo', codex: 'codex resume demo' }[tool],
    handoff: `# Handoff: ${title}\n\n${summary}\n\n- Project: ${project}\n\n## Where it stands\n\nEverything **works** on the test page. \`npm test\` passes.\n\n## Still to do\n\n1. ${todo}\n2. Ask before it goes live.\n\n## Watch out for\n\n- The old page is still used by the phone app.`,
  });
  const SAVED = [
    saved(0, 'Shorten the welcome mail', 'claude', 'shop', 'The mail is half as long, and the button is at the top.', 'Send one to yourself and read it on a phone.'),
    saved(0, 'Name the invoices', 'codex', 'books', 'Invoices are now named after date and customer.', 'Rename the ones from last year.'),
    saved(3, 'Dark colours for the docs', 'claude', 'docs', 'A dark theme that follows the computer is ready.', 'Check the pictures on dark pages.'),
  ];
  // A pretend council. One is already sitting when the page opens.
  const SEATS = [
    { id: 'claude:one', name: 'Claude Sonnet', kind: 'claude', uses: 'Would use your Claude plan', default: true, with_project: true },
    { id: 'claude:two', name: 'Claude Opus', kind: 'claude', uses: 'Would use your Claude plan', default: false, with_project: false },
    { id: 'codex', name: 'Codex', kind: 'codex', uses: 'Would use your ChatGPT plan', default: true, with_project: true },
    { id: 'opencode:free', name: 'OpenCode free model', kind: 'opencode', uses: 'A free model in the cloud', default: true, with_project: true },
    { id: 'ollama:small', name: 'small-model:8b', kind: 'ollama', uses: 'Would run on your PC', default: true, with_project: true },
  ];
  const VIEWS = [
    'Keep the old checkout for one more release. Send one order in ten through the new one and compare the totals. If nothing differs for a week, switch everybody.\n\nThe risk is not the page. It is the rounding, because a wrong cent reaches a customer before it reaches a test.',
    'Switch now, but keep a way back.\n\n1. Put the new checkout behind a setting.\n2. Turn it on for everybody on a quiet morning.\n3. Turn it off at the first wrong total.\n\nRunning both for weeks means every fix has to be made twice.',
    'Go in steps. Start with small orders, because a mistake there costs little, and add the rest once the totals agree. **Write down the numbers you want to see before you start**, or the date will decide for you.',
    'I would wait. Three tests of the new checkout still fail, and two of them are about money. Fix those first. After that, one order in ten is enough for a trial.',
    'Switch everybody at once. A trial takes time and most problems show on the first day anyway.',
  ];
  // Only the first question has answers of its own.
  const ANY = [
    'Take the one that is easier to undo. Try it for two weeks and write down what annoys you. **Then decide**, and do not open the question again for a year.',
    'I would ask who has to live with it every day, and let them pick.',
    'Both work. The mistake would be to mix them, so pick one and use it everywhere.',
    'The one that you use already. Changing costs a day, and nobody has named a gain that is worth it.',
    'The simpler one.',
  ];
  const WHYS = ['It names the real risk and says when to stop.', 'It is the only one that can be undone in a minute.', 'Clear steps, and it limits what can go wrong.', 'It starts from what is known to fail.', 'It is short and can be done today.'];
  const [ANSWERS_AT, VOTES_AT, VERDICT_AT, OVER_AT] = [6, 26, 38, 46];
  const councils = [{ id: 'c1', question: 'Do we switch everybody to the new checkout, or run both for a while?', project: 'shop', members: ['claude:one', 'claude:two', 'codex', 'opencode:free', 'ollama:small'], at: 0 }];
  // The same shape as Session.view() and Council.view() in council.py.
  const isOn = (c, t) => c.stopped === undefined && t < c.at + OVER_AT;
  function councilAt(c, t) {
    const age = Math.min(t, c.stopped ?? Infinity) - c.at, n = c.members.length, letter = (i) => 'ABCDEFG'[i], done = age >= OVER_AT, halted = !done && c.stopped !== undefined;
    const judged = Math.floor((age - VOTES_AT) / (12 / (n + 1))), stage = age < VOTES_AT ? 'answers' : age < VERDICT_AT ? 'judging' : 'chair';
    const members = c.members.map((id, i) => {
      const seat = SEATS.findIndex((s) => s.id === id), { name, kind } = SEATS[seat], ready = age >= ANSWERS_AT + (i * 16) / n;
      const first = i ? 0 : 1, order = [first, ...c.members.keys()].filter((x, at) => x !== i && (!at || x !== first));
      const verdict = age < VOTES_AT ? null : i < judged ? { state: 'judged', ranking: order.map(letter), notes: [{ letter: letter(first), good: WHYS[SEATS.findIndex((s) => s.id === c.members[first])], bad: 'It does not say who decides.' }], error: null } : { state: halted ? 'stopped' : 'judging', ranking: null, notes: [], error: null };
      return { id, name, kind, letter: letter(i), state: ready ? 'answered' : halted ? 'stopped' : 'answering', doing: null, answer: ready ? (c.id === 'c1' ? VIEWS : ANY)[seat] : null, partial: null, error: null, verdict };
    });
    return {
      id: c.id, question: c.question, project: c.project, state: done ? 'done' : halted ? 'stopped' : 'running', stopping: false, stage,
      started: wall(c.at), ended: done ? wall(c.at + OVER_AT) : halted ? wall(c.stopped) : null, cost_usd: null, saved: null, notes: [], members,
      chair: { name: 'Claude Sonnet', state: done ? 'done' : null, error: null },
      ranking: done ? members.map((m, i) => ({ letter: m.letter, id: m.id, name: m.name, place: i + 1 })) : null,
      final: !done ? null : c.id !== 'c1' ? {
        answer: 'Pick the one that is easier to undo, use it everywhere for two weeks, and then decide for good.\n\nThis verdict is invented for the demo.',
        agreed: ['Mixing both is the worst of all.'],
        disagreed: ['Whether changing is worth a day of work.'],
      } : {
        answer: 'Run both, but not for long. Send one order in ten through the new checkout for a week and compare every total. **Fix the failing money tests before that week starts.** Switch everybody when the totals agree, and keep the setting that turns it off again.\n\nThis verdict is invented for the demo.',
        agreed: ['The danger is in the totals and not in the look of the page.', 'There has to be a quick way back.'],
        disagreed: ['How long to run both: a week, or not at all.', 'Whether the failing tests have to be fixed before a trial.'],
      },
    };
  }
  const council = (t) => ({
    now: councilAt(councils.at(-1), t), looking: false, missing: [], projects: ['docs', 'shop'], saved: [],
    members: SEATS.map((s) => ({ ...s, asks_for_files: s.kind === 'opencode', up_to_usd: null })), chair: { name: 'Claude Sonnet', up_to_usd: null },
    limits: { least: 2, most: 5, most_local: 1, question: 4000, minutes: 1, calls_each: 2 },
  });
  function councilBrief(t) {
    const { id, question, project, state, stopping, stage, started, ended, chair, members } = councilAt(councils.at(-1), t);
    return { id, question, project, state, stopping, stage, started, ended, chair: chair.state, members: members.map(({ id, kind, name, letter, state, verdict }) => ({ id, kind, name, letter, state, verdict: verdict?.state ?? null })) };
  }
  function convene({ question, members, project = null }, t) {
    if (isOn(councils.at(-1), t)) return refuse('A council is already sitting.');
    if (!question.trim() || members.length < 2 || !members.every((id) => SEATS.some((s) => s.id === id))) return refuse('A council needs a question and at least two members.');
    councils.push({ id: `c${councils.length + 1}`, question, project, members, at: t });
    return answer(200, council(t).now);
  }
  function dismiss({ id }, t) {
    const c = councils.at(-1);
    if (c.id !== id || !isOn(c, t)) return refuse('That council is over.');
    c.stopped = t;
    return answer(200, council(t).now);
  }

  function teamAt(team, t) {
    const age = t - team.hired, opening = age < Math.max(...team.parts.map((p) => p.at));
    return { id: team.id, name: team.name, goal: team.goal, folder: `C:\\work\\${team.name}`, mode: 'new', mark: team.mark, at: wall(team.hired), joined: false, opening,
      parts: team.parts.map(({ key, role, tool, about, joins = false, folder, worker, at }) => {
        const here = age >= at, now = here && spanAt(STAFF.find((p) => p.id === worker), t).state;
        const state = here ? (now === 'idle' ? 'done' : now) : joins ? 'running' : 'not_started';
        return { key, role, tool, about, joins, state, why: '', worker: here ? worker : null, branch: joins ? 'main' : `team/${key}`, folder, session: `demo-${team.id}-${key}` };
      }) };
  }

  // Whatever the wish is, the demo hires the same three made-up agents.
  function wish(words, at) {
    const n = teams.length;
    return hire({ id: `wish-${n}`, name: `my-project${n > 1 ? `-${n}` : ''}`, goal: words, words, parts: PRETEND }, at);
  }
  const live = (t) => teams.filter((x) => !(t >= x.gone));
  const allTeams = (t) => teams.filter((x) => t >= x.hired).map((x) => {
    const seen = teamAt(x, t);
    return { ...seen, live: !(t >= x.gone), words: x.words, parts: seen.parts.map((p) => ({ ...p, task: `${p.about}. Use your own subagents for pieces that can go side by side.` })) };
  });
  function stopTeam(id, t) {
    const team = live(t).find((x) => x.id === id);
    if (!team) return null;
    const ended = teamAt(team, t).parts.filter((p) => p.worker).map((p) => p.key);
    team.gone = t;
    return { say: `The ${team.name} team is stopped: ${ended.length} windows closed. Its files are still there.`, ended, left: [] };
  }

  const answer = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  // Made-up computers for the graphs. The same moment always gets the same figures.
  function loadOf(seconds) {
    const at = Date.now() / 1000, every = { 900: 5, 3600: 15, 21600: 60, 86400: 240 }[seconds], first = Math.ceil((at - seconds) / every) * every;
    const wave = (x, length, low, high) => low + (high - low) * (0.5 + 0.3 * Math.sin(x / length) + 0.2 * Math.sin(x / length * 3.7));
    const round = (v) => Math.round(v * 10) / 10;
    const computers = [['This PC', 64, 16, 0], ['Workshop', 128, 24, 900]].map(([name, ram, vram, shift]) => {
      const row = (x) => [wave(x + shift, 210, 5, 45), wave(x + shift, 340, 10, 95), wave(x + shift, 1700, 40, 60), wave(x + shift, 900, 30, 85)].map(round);
      const points = Array.from({ length: Math.floor((at - first) / every) + 1 }, (_, i) => [first + i * every, ...row(first + i * every)]);
      const columns = [1, 2, 3, 4].map((i) => points.map((p) => p[i]));
      return { name, totals: { ram: ram * 2 ** 30, vram: vram * 2 ** 30 }, last: at, now: row(at), average: columns.map((c) => round(c.reduce((a, b) => a + b) / c.length)), peak: columns.map((c) => Math.max(...c)), points };
    });
    return { at, seconds, every, computers };
  }

  // The made-up programs of those computers. A press changes only what is remembered here.
  const deeds = [], off = new Set(['workshop comfyui']), inMemory = new Set(['workshop writer:35b']);
  const LABELS = { ollama: ['Ollama', 'Runs the models.'], comfyui: ['ComfyUI', 'Makes pictures.'], 'claude-remote': ['Claude remote', 'Lets the Claude app open Claude Code here.'] };
  function controls(t) {
    const GB = 2 ** 30, far = [['pc', 'This PC', 64, 16], ['workshop', 'Workshop', 128, 96]];
    const computers = far.map(([slug, name, ram, vram]) => {
      const programs = Object.entries(LABELS).map(([key, [label, about]]) => { const on = !off.has(`${slug} ${key}`); return { key, name: label, about, state: on ? 'on' : 'off', for: on ? 7200 + t : null, memory: on ? GB : null, acts: on ? ['stop', 'restart'] : ['start'], kept: false }; });
      const models = (slug === 'pc' ? [['small:8b', 5]] : [['writer:35b', 23], ['thinker:120b', 61]]).map(([m, size]) => ({ name: m, size: size * GB, busy: false, ...(inMemory.has(`${slug} ${m}`) ? { loaded: { left: 1500, memory: size * GB, chip: size * GB } } : { loaded: null, fit: { can: true, words: `It needs about ${size} GB, and ${vram - 26} GB are free.`, go: [] } }) }));
      return { slug, name, known: true, trouble: '', at: Date.now() / 1000, programs, models, agents: [], chip: { load: { busy: 12, used: 26 * GB, total: vram * GB }, memory: { used: 30 * GB, total: ram * GB }, uses: ['Nobody.'], waits: [] }, comfy: off.has(`${slug} comfyui`) ? null : { running: 0, waiting: 0 }, holds: null, elsewhere: [], tools: { claude: 'yes', codex: 'yes', opencode: 'yes' }, projects: [], desks: [], errors: [] };
    });
    return { computers, log: deeds };
  }
  function control({ computer, act, what }) {
    const words = `${act[0].toUpperCase()}${act.slice(1)} ${LABELS[what]?.[0] ?? what}`, id = `d${deeds.length}`, at = Date.now();
    if (['start', 'stop', 'restart'].includes(act)) off[act === 'stop' ? 'add' : 'delete'](`${computer} ${what}`);
    if (['load', 'unload'].includes(act)) inMemory[act === 'load' ? 'add' : 'delete'](`${computer} ${what}`);
    deeds.unshift({ id, at, ended: at, words, by: 'button', state: 'done', result: 'This is a demo, so nothing real was changed.', computer, what });
    return { result: 'ok', doing: id };
  }

  // The last lines of everybody, for the wall of screens.
  function screens(t) {
    const lines = (id) => (id.startsWith('crew:') ? [] : brain(id, t)?.steps ?? []).filter((s) => ['told', 'said', 'did'].includes(s.kind)).slice(-7)
      .map((s) => ({ kind: s.kind !== 'did' ? s.kind : s.running ? 'doing' : s.failed ? 'failed' : 'did', text: (s.kind === 'did' ? s.title : s.text).replace(/[*`#]+/g, '').replace(/\s+/g, ' ').slice(0, 260) }));
    return { v: String(Math.floor(t)), screens: Object.fromEntries(withCrew(state(t), t).workers.map((w) => [w.id, { lines: lines(w.id) }])) };
  }

  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    const t = (Date.now() - opened) / 1000, [path, asked] = String(url).replace(/^\//, '').split('?');
    if (path === 'api/state') return answer(200, { ...withCrew(state(t), t), council: councilBrief(t) });
    if (path === 'api/wall') return answer(200, screens(t));
    if (path === 'api/load') return answer(200, loadOf(Number(new URLSearchParams(asked).get('seconds'))));
    if (path === 'api/control') return answer(200, controls(t));
    if (path === 'api/control/press') return answer(200, control(JSON.parse(options.body)));
    if (path === 'api/council') return answer(200, council(t));
    if (path === 'api/council/start') return convene(JSON.parse(options.body), t);
    if (path === 'api/council/stop') return dismiss(JSON.parse(options.body), t);
    if (path === 'api/release') return answer(200, release(t));
    if (path === 'api/reports/seen') return setSeen(JSON.parse(options.body), t);
    if (path === 'api/reports/dismiss') { dismissed.add(JSON.parse(options.body).id); return answer(200, {}); }
    if (path === 'api/memorize') return memorize(JSON.parse(options.body).id, t);
    if (path === 'api/memorize/keep') return keepOpen(JSON.parse(options.body).n, t);
    if (path === 'api/memories') return answer(200, { memories: SAVED.map(({ handoff, ...m }) => m), left_out: 0, broken: 0 });
    if (path === 'api/memories/one') {
      const q = new URLSearchParams(asked), m = SAVED.find((x) => x.key === q.get('key'));
      return m ? answer(200, { text: q.get('what') === 'handoff' ? m.handoff : `# ${m.title}\n\nThe real one shows the whole transcript here.`, cut: false }) : answer(404, 'Not found');
    }
    if (path === 'api/memorize/open') return new Response('The demo has no folders to open.', { status: 409 });
    if (path === 'api/explain') return answer(200, { doing: 'It made a small change and is now running the checks to see that nothing else broke.', why: 'You asked for this change. The checks catch mistakes before anyone else sees them.', next: 'It will probably fix whatever the checks still complain about. That is a guess.', trouble: 'One check failed on the first try.', needs_you: '', at: Date.now() });
    if (path !== 'api/brain') return realFetch(url, options);
    const id = new URLSearchParams(asked).get('id');
    const found = id.startsWith('crew:') ? { task: 'Look for something useful in this project.', more: false, context: null, steps: [] } : brain(id, t);
    return found ? answer(200, found) : answer(404, 'Not in the office');
  };
  // For desk.js, which pretends everything that sends.
  globalThis.pretend = { now: () => (Date.now() - opened) / 1000, wall, office: (t) => withCrew(state(t), t), reports, release, recall, convene, dismiss, council, wish, live, allTeams, stopTeam, usage: USAGE, goOn: (id, t) => { STAFF.find((p) => p.id === id).answered = t; } };
})();
