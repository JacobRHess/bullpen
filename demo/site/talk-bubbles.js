// Speech bubbles over the agents for the chat in the brain view: your words when they arrive, and the answer.
// Afterwards a letter beside the head says that a message waits, or that something came back that you have not read.
// They are written at screen resolution, so that they can be read.
import { INK, RAMP } from './palette.js';
import { wrap } from './talk-words.js';

const YOU_S = 6, ANSWER_S = 10, LINES = 3, WIDE = 210, LONGEST = 240, ABOVE = 14;
const LOOKS = { you: { fill: '#1f2d4a', edge: '#7ba7d0', ink: '#dcebf7' }, it: { fill: RAMP.paper[4], edge: '#ffffff', ink: INK } };

const LETTER = ['.............', '.##.......##.', '...##...##...', '.....###.....', '.............', '.............', '.............', '.............'];
const PAPERS = { waits: [RAMP.blue[2], RAMP.blue[4]], answer: [RAMP.paper[4], RAMP.green[1]], bad: [RAMP.red[1], RAMP.red[4]] };

export class TalkBubbles {
  /**
   * spots(id, who) gives the {x, y} above everybody who gets your words, or above the one who answered.
   * mail() lists the ids that have a letter, mailFor(id) is {words, answer, bad}.
   */
  constructor({ spots, redraw, mail, mailFor }) {
    Object.assign(this, { spots, mail, mailFor });
    this.shown = new Map();
    this.boxes = [];
    addEventListener('bullpen-talk', (e) => {
      const { id, who, text } = e.detail, seconds = who === 'you' ? YOU_S : ANSWER_S;
      this.shown.set(id, { who, text: text.slice(0, LONGEST), until: performance.now() + seconds * 1000, lines: null });
      redraw();
      setTimeout(redraw, seconds * 1000 + 50);
    });
  }

  // at.x and at.y turn a place in the office into one on the canvas. s is how many pixels an art pixel has.
  drawLetters(out, at, s) {
    const px = Math.max(1, Math.round(s));
    for (const id of this.mail()) {
      const spot = this.shown.has(id) ? null : this.spots(id, 'you')[0];
      if (!spot) continue;
      const what = this.mailFor(id), [paper, ink] = PAPERS[what.answer ? 'answer' : what.bad ? 'bad' : 'waits'];
      const left = Math.round(at.x(spot.x) - 26 * s), top = Math.round(at.y(spot.y) - 10 * s);
      out.fillStyle = INK;
      out.fillRect(left - px, top - px, 15 * px, 10 * px);
      out.fillStyle = paper;
      out.fillRect(left, top, 13 * px, 8 * px);
      out.fillStyle = ink;
      LETTER.forEach((line, y) => [...line].forEach((c, x) => { if (c === '#') out.fillRect(left + x * px, top + y * px, px, px); }));
    }
  }

  draw(out, { at, s, dpr, setFont }) {
    const now = performance.now();
    this.boxes = [];
    for (const [id, b] of this.shown) if (now > b.until) this.shown.delete(id);
    this.drawLetters(out, at, s);
    if (!this.shown.size) return;
    const size = Math.round(Math.min(20 * dpr, Math.max(15 * dpr, 8 * s))), edge = Math.max(2, Math.round(1.5 * dpr)), pad = Math.round(8 * dpr);
    const measure = (t) => out.measureText(t).width;
    setFont(size);
    for (const [id, b] of this.shown) {
      const { fill, edge: rim, ink } = LOOKS[b.who];
      if (b.size !== size) Object.assign(b, { size, lines: wrap(b.text, WIDE * dpr, LINES, measure) });
      const wide = Math.ceil(Math.max(...b.lines.map(measure))) + pad * 2, tall = Math.round(b.lines.length * size * 0.95) + pad;
      for (const spot of this.spots(id, b.who)) {
        const tipX = at.x(spot.x), tipY = at.y(spot.y) - ABOVE * s;
        if (tipX < 0 || tipX > out.canvas.width || tipY < 0 || at.y(spot.y) > out.canvas.height) continue;
        const x = Math.round(Math.min(out.canvas.width - wide - edge * 2, Math.max(edge * 2, tipX - wide / 2))), y = Math.round(Math.max(edge * 2, tipY - tall - edge * 4));
        this.boxes.push({ x: x - edge * 2, y: y - edge * 2, w: wide + edge * 4, h: tall + edge * 9 });
        const fillRect = (color, ...r) => { out.fillStyle = color; out.fillRect(...r); };
        fillRect(INK, x - edge * 2, y - edge, wide + edge * 4, tall + edge * 2);
        fillRect(INK, x - edge, y - edge * 2, wide + edge * 2, tall + edge * 4);
        fillRect(fill, x - edge, y, wide + edge * 2, tall);
        fillRect(fill, x, y - edge, wide, tall + edge * 2);
        fillRect(rim, x, y - edge, wide, edge);
        const tail = Math.round(Math.min(x + wide - edge * 4, Math.max(x + edge * 4, tipX)));
        for (let i = 0; i < 4; i++) {
          fillRect(INK, tail - edge * (5 - i), y + tall + edge * (1 + i), edge * (10 - i * 2), edge);
          fillRect(fill, tail - edge * (4 - i), y + tall + edge * (1 + i) - (i ? 0 : 1), edge * (8 - i * 2), edge + (i ? 0 : 1));
        }
        out.fillStyle = ink;
        b.lines.forEach((line, i) => out.fillText(line, x + pad, Math.round(y + pad / 2 + size * 0.95 * (i + 0.5))));
      }
    }
  }
}
