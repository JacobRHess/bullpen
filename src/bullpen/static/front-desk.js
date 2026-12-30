// The manager and the loudspeaker in the office: where they stand, what they do, and what a click or a drop opens.
import { closeCrew, openCrew } from './crew.js';
import { ONLY_TO_LOOK, openActing } from './post.js';
import { closeMeeting, openMeeting } from './meeting.js';
import { closeTeams, openNewProject, openTeam, teamCard } from './team.js';
import { closeLoudspeaker, closeManager, connect, dropOnLoudspeaker, dropOnManager, openLoudspeaker, openManager } from './manager.js';
import {
  CORNER, MANAGER, SOUND_SECONDS, drawGotIt, drawLookUp, drawManagerCorner, drawMessage, lookUp, managerPortrait, messageSeconds,
} from './manager-art.js';

const APART_S = 0.25, SIGN_S = 6, SIGN_RISE_S = 0.2;
const now = () => performance.now() / 1000;
export const LABELS = { manager: 'Manager', speaker: 'Loudspeaker', meeting: 'Meeting table' };

export const closePanels = () => { closeManager(); closeLoudspeaker(); closeCrew(); closeMeeting(); closeTeams(); };

// at(): the top left of the corner in art pixels. head(id): the {x, y} above an agent, or above its lead if that takes
// its messages, and null for someone who is not there. redraw(): something changed while the office stood still.
// token: a promise of the page token. It gives null on a page that may only look.
export class FrontDesk {
  constructor({ at, head, token, redraw }) {
    this.where = at;
    this.head = head;
    this.token = token;
    this.mood = 'idle';
    this.sounded = -Infinity;
    this.heard = new Set();
    this.flying = [];
    this.signs = new Map();
    for (const what of ['manager', 'shout', 'message', 'arrived']) addEventListener(`bullpen-${what}`, redraw);
    addEventListener('bullpen-manager', (e) => { this.mood = e.detail.mood; });
    addEventListener('bullpen-shout', (e) => { this.sounded = now(); this.heard = new Set(e.detail.ids); });
    addEventListener('bullpen-message', (e) => {
      const from = this.spot('mouth'), start = Math.max(now(), ...this.flying.map((m) => m.start + APART_S));
      const here = e.detail.ids.map((id) => ({ id, to: head(id) })).filter(({ to }) => to);
      this.flying.push(...here.map(({ id, to }, i) => ({ id, from, to, start: start + i * APART_S, seconds: messageSeconds(from, to) })));
    });
    addEventListener('bullpen-arrived', (e) => {
      for (const id of e.detail.ids) this.signs.set(id, Math.max(now(), ...this.flying.filter((m) => m.id === id).map((m) => m.start + m.seconds)));
    });
  }

  get at() { return this.where(); }

  spot(name) { return { x: this.at.x + CORNER[name].x, y: this.at.y + CORNER[name].y }; }

  // True while something moves faster than the office is usually drawn.
  busy() { return this.flying.length > 0 || this.signs.size > 0 || this.mood !== 'idle' || now() - this.sounded < SOUND_SECONDS * 2; }

  draw(g) {
    const t = now();
    this.flying = this.flying.filter((m) => t - m.start < m.seconds);
    const on = t - this.sounded < SOUND_SECONDS, talking = this.flying.some((m) => t >= m.start);
    drawManagerCorner(g, this.at.x, this.at.y, t, { mood: talking ? 'talking' : this.mood, on });
  }

  // Drawn after everyone in the office, because messages fly over them.
  drawMessages(g) {
    const t = now();
    for (const m of this.flying) drawMessage(g, m.from, m.to, (t - m.start) / m.seconds);
    for (const [id, since] of this.signs) {
      const to = this.head(id);
      if (!to || t - since > SIGN_S) this.signs.delete(id);
      else if (t >= since) drawGotIt(g, to.x, to.y, Math.min(1, (t - since) / SIGN_RISE_S));
    }
  }

  // Only the agents the loudspeaker message was for look up.
  look(id, at) { return this.heard.has(id) ? lookUp(this.spot('horn'), at, now() - this.sounded) : null; }

  drawLook(g, x, headY, look) { drawLookUp(g, x, headY, look); }

  hit(x, y) {
    const { manager, speaker } = CORNER, dx = x - this.at.x, dy = y - this.at.y;
    if (dy < 6 || dy > CORNER.h + 8) return null;
    if (Math.abs(dx - manager.x) < (dy < manager.y - 6 ? MANAGER.w / 2 : 30)) return 'manager';
    return Math.abs(dx - speaker.x) < 13 ? 'speaker' : null;
  }

  // worker is the one that was dropped there, if any. Resolves to why nothing opened, or to an empty text.
  async open(what, worker = null, workers = [], text = '') {
    let token;
    try { token = await this.token; } catch (e) { return `This page cannot send messages. ${e.message}`; }
    if (what === 'team') { openTeam({ token, lookOnly: ONLY_TO_LOOK }); return ''; }
    if (!token) return openActing(what);
    connect({ token, portrait: managerPortrait, card: teamCard });
    if (what === 'new project') { openNewProject({ token, lookOnly: ONLY_TO_LOOK, text }); return ''; }
    if (what === 'crew') { openCrew({ token }); return ''; }
    if (what === 'meeting') { openMeeting({ token, worker, workers }); return ''; }
    const [open, drop] = what === 'manager' ? [openManager, dropOnManager] : [openLoudspeaker, dropOnLoudspeaker];
    if (worker) await drop(worker); else open();
    return '';
  }
}
