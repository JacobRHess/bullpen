const MOST_WAITING = 2;
// Those that go out may send others to do what they found, and all of that is in the price.
const upTo = (helpers, { usd, doers, doer }) => `up to about $${(helpers * usd + doers * doer).toFixed(2).replace('.00', '')}`;

/** What the button says while nobody presses it: its name, and what one press would send with so many out already. */
export function atRest(out, terms) {
  const { each, most } = terms;
  const more = Math.min(each, most - out);
  return ['Release the swarm', more > 0 ? `${more} more, ${upTo(more, terms)}` : `All ${most} are out`];
}

/**
 * Returns press(). A second press while the first is on its way counts too, and both are added up in what is said.
 * More than that would only find everybody out. each is how many a press sends, usd what one of them can use, doers and doer how many can follow to do what they found and what one of those can use, most how many can be out at once, and out()
 * how many are.
 */
export function releaser({ out: outside, ask, show, tell, ...terms }) {
  const { each, most } = terms;
  let waiting = 0, pressed = 0, room = most;
  const some = (presses) => Math.min(presses * each, room), full = () => pressed >= MOST_WAITING || pressed * each >= room;
  const sum = (presses) => `${some(presses)} in all, ${upTo(some(presses), terms)}`;
  const opening = () => show('Opening the gate', room < 1 ? `All ${most} are out` : full() ? sum(pressed) : `Again: ${sum(pressed + 1)}`);

  async function run() {
    const said = [];
    let out = 0, wrong = null;
    while (waiting) {
      try {
        const { released, say } = await ask();
        out += released.length;
        said.push(say);
        waiting--;
      } catch (error) {
        wrong = error.message;
        waiting = 0;
      }
    }
    if (said.length > 1 && out) said.unshift(`${out} chudlings went out in all, ${upTo(out, terms)}.`);
    if (wrong) said.push(`${out ? 'The other press sent nobody.' : 'The swarm was not released.'} ${wrong}`);
    pressed = 0;
    show(out ? `${out} more on the way` : 'Nobody came out');
    tell(said.join(' '), !out);
  }

  return () => {
    if (!pressed) room = most - outside();
    else if (full()) return false;
    pressed++;
    opening();
    if (!waiting++) run();
    return true;
  };
}
