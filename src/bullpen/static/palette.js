export const INK = '#1d1621';
export const SHADOW = 'rgba(20, 12, 26, 0.28)';

// Ramps run dark to light. Shade with the next step down, highlight with the next step up.
export const RAMP = {
  wood: ['#4a2f24', '#6f4a2f', '#94643b', '#c8935c', '#e3b67e'],
  darkwood: ['#2f2024', '#4b333a', '#6b4a4e', '#8a6462', '#ab8379'],
  metal: ['#262b38', '#3c4453', '#59606f', '#8790a1', '#bcc4d0'],
  plastic: ['#2a2733', '#4a4655', '#6a6578', '#a49fb3', '#d9d5e3'],
  paper: ['#8d8069', '#b9ac93', '#d8c9ae', '#efe3d0', '#fffaf0'],
  green: ['#1d3d2f', '#2f6b45', '#45895a', '#6fb07a', '#a7d99a'],
  red: ['#571f30', '#8e3a48', '#b5505f', '#d9737d', '#f2a3a0'],
  blue: ['#1f2d4a', '#34507d', '#4f78ad', '#7ba7d0', '#b4d6e8'],
  gold: ['#6e4315', '#a86c22', '#d99a2b', '#ffd166', '#ffe9a8'],
  clay: ['#6e2f22', '#a34d33', '#d97757', '#ec9a7c', '#f8c3a8'],
  teal: ['#0b3b33', '#0b7259', '#10a37f', '#4fd1a5', '#a4f0d2'],
  violet: ['#2c2148', '#523c8a', '#7a5cd6', '#a48df0', '#d2c5fb'],
};

// The lines of the computers in the graphs, in this order. Checked to stay apart for colour-blind eyes on INK.
export const LINES = ['#5b9be0', '#d97757', '#10a37f'];

// Status colours are reserved: never use them for decoration.
export const STATUS = { working: '#8fe0a8', waiting: '#ffd166', idle: '#b9a3b5', open: '#b4d6e8' };

export const DEPARTMENTS = {
  claude: { name: 'Claude Code', kinds: ['claude'], accent: RAMP.clay },
  codex: { name: 'Codex', kinds: ['codex'], accent: RAMP.teal },
  opencode: { name: 'OpenCode', kinds: ['opencode'], accent: RAMP.plastic },
  models: { name: 'Local models', kinds: ['ollama', 'lmstudio'], accent: RAMP.blue },
  images: { name: 'Image studio', kinds: ['comfyui'], accent: RAMP.red },
  far: { name: 'Other computer', kinds: [], accent: RAMP.green },
  apps: { name: 'Desktop apps', kinds: ['claude-desktop', 'copilot', 'chatgpt', 'gemini', 'cursor', 'generic'], accent: RAMP.violet },
};

const KIND_ROOM = Object.fromEntries(Object.entries(DEPARTMENTS).flatMap(([id, d]) => d.kinds.map((kind) => [kind, id])));

/** The room for this one, or undefined for a kind nobody knows. Everyone on another computer sits together. */
export const roomOf = (w) => (w.place ? 'far' : KIND_ROOM[w.kind]);

/** That room carries the name of the computer, as long as there is only one. */
export function nameFar(workers) {
  const places = new Set(workers.map((w) => w.place).filter(Boolean));
  if (places.size) DEPARTMENTS.far.name = places.size === 1 ? [...places][0] : 'Other computers';
}
