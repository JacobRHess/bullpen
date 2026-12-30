// A box that stays at its newest words until the user scrolls up, and then holds still whatever changes around it.
import { make } from './dom.js';

const NEAR_END = 30;

export class Tail {
  constructor(box) {
    Object.assign(this, { box, pinned: true, jump: make('button', 'key latest', 'Jump to latest') });
    this.jump.type = 'button';
    this.jump.hidden = true;
    this.jump.addEventListener('click', () => { this.toEnd(); box.focus({ preventScroll: true }); });
    box.addEventListener('scroll', () => this.look());
    box.addEventListener('toggle', () => this.look(), true); // opening a fold moves the end away without a scroll
    new ResizeObserver(() => { this.moved(); if (this.pinned) this.toEnd(); else this.look(); }).observe(box);
  }

  toEnd() {
    this.pinned = true;
    this.jump.hidden = true;
    this.box.scrollTop = this.box.scrollHeight;
    this.end = this.box.scrollTop;
  }

  look() {
    const { box } = this;
    if (!box.clientHeight) return; // on a tab that is not shown
    this.pinned = box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_END;
    this.jump.hidden = this.pinned;
  }

  /** Runs `job`, which may change anything in or around the box, and keeps the words being read where they are. */
  change(job) {
    const { box } = this;
    this.moved();
    if (this.pinned) { job(); this.toEnd(); return; }
    const edge = box.getBoundingClientRect().top, seen = [...box.children].map((n) => [n, n.getBoundingClientRect()]).filter(([, r]) => r.bottom > edge);
    job();
    const now = new Map([...box.children].map((n) => [n.dataset.key, n]));
    for (const [n, { top }] of seen) {
      const same = n.isConnected ? n : now.get(n.dataset.key);
      if (!same) continue;
      box.scrollTop += same.getBoundingClientRect().top - top;
      break;
    }
    this.look();
  }

  // The browser tells of a scroll only with the next frame, and until then the user must not be pulled back.
  moved() { if (this.pinned && this.box.scrollTop < this.end - 1) this.look(); }
}
