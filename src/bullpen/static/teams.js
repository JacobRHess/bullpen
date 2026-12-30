import { lookFor } from './characters.js';
import { RAMP } from './palette.js';
import { conversation as talk } from './talk-words.js';

// Each lead at a desk has a colour of its own, and all of its subagents wear it.
const LEADS = new Set(['claude', 'codex', 'opencode']);
const COLOURS = ['#3aa6dd', '#f2c14e', '#62bd57', '#b76bd6', '#d63a5e', '#2fc4b2', '#f07fb0', '#6478ee', '#c5d646', '#f3efe2', '#e07b2f', '#8fd3f7', '#3d8f5e', '#8d45b8', '#98a2b3', '#34488f'].map(ramp);

function ramp(base) {
  const part = (i) => parseInt(base.slice(1 + i * 2, 3 + i * 2), 16);
  const toward = (goal, k) => `#${[0, 1, 2].map((i) => Math.round(part(i) + (goal[i] - part(i)) * k).toString(16).padStart(2, '0')).join('')}`;
  return [toward([29, 22, 33], 0.72), toward([29, 22, 33], 0.4), base, toward([255, 250, 240], 0.32), toward([255, 250, 240], 0.62)];
}

const dealt = new Map();
// By conversation, so that one that is opened again in another window keeps its colour.

/** Keeps every colour already given, and gives newcomers one that as few others as possible have. */
export function dealColours(workers) {
  const leads = [...new Set(workers.filter((w) => !w.parent && LEADS.has(w.kind)).map((w) => talk(w.id)))], here = new Set(leads);
  for (const id of dealt.keys()) if (!here.has(id)) dealt.delete(id);
  for (const id of leads) {
    if (dealt.has(id)) continue;
    const taken = COLOURS.map((c) => [...dealt.values()].filter((x) => x === c).length);
    dealt.set(id, COLOURS[taken.indexOf(Math.min(...taken))]);
  }
}

// The helpers that the user releases have no lead, and all wear gold.
export const teamColour = (id) => dealt.get(talk(id)) ?? (id.startsWith('crew:') ? RAMP.gold : undefined);
export function dressed(id) {
  const look = lookFor(talk(id));
  const team = teamColour(id);
  return { ...look, accent: team ?? look.accent, team };
}
