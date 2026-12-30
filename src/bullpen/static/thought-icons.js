// The small pictures that say what kind of step somebody is on. Shared by the bubbles and the Mind trail.
import { INK, RAMP } from './palette.js';

const { blue, gold, green, metal, paper, red, violet, wood, clay, teal } = RAMP;
const COLOURS = {
  '#': INK, w: paper[4], p: paper[2], q: paper[0], b: blue[2], B: blue[3], c: blue[4], g: green[2], G: green[3], r: red[2], R: red[3],
  y: gold[3], o: gold[2], Y: gold[4], v: violet[2], V: violet[3], U: violet[4], m: metal[2], M: metal[3], n: metal[1], d: wood[2], D: wood[4], k: clay[2], K: clay[3], t: teal[3],
};
export const ICON = 11;

const ART = {
  think: ['...#####...', '.##VUU#U##.', '#VUV#UU#VV#', '#U#VUUVU#V#', '#VUU#VUUVU#', '#V#VVU#VU#v', '#vVV#VVVVv#', '.##vVV#vv#.', '...###vv#..', '.....#v#...', '......#....'],
  say: ['.#########.', '#wwwwwwwww#', '#w#####w#w#', '#wwwwwwwww#', '#w##w####w#', '#wwwwwwwww#', '#ppppppppp#', '.###pp####.', '...#p#.....', '...##......', '...#.......'],
  told: ['...........', '###########', '#b#ccccc#b#', '#cb#ccc#bc#', '#ccb#c#bcc#', '#cccb#bccc#', '#cc#ccc#cc#', '#c#ccccc#c#', '##BBBBBBB##', '###########', '...........'],
  read: ['...........', '.####.####.', '#wwww#wwww#', '#wqqw#wqqw#', '#wwww#wwww#', '#wqqw#wqqw#', '#wwww#wwww#', '#wqqw#wqqw#', '#bpppbpppb#', '.###bbb###.', '....###....'],
  search: ['..####.....', '.#cccc#....', '#cwwBBc#...', '#cwBBBc#...', '#cBBBBc#...', '#cBBBBc#...', '.#cccc##...', '..####dd#..', '.....#Ddd#.', '......#Dd#.', '.......##..'],
  edit: ['.......##..', '......#RR#.', '.....#MRRR#', '....#yMMR#.', '...#yyoM#..', '..#yyoo#...', '.#yyoo#....', '.#Doo#.....', '#DDD#......', '#nD#.......', '###........'],
  run: ['###########', '#mMMMMMMMm#', '###########', '#nnnnnnnnn#', '#nGnnnnnnn#', '#nnGnnnnnn#', '#nnnGnnnnn#', '#nnGnnnnnn#', '#nGnnGGGnn#', '#nnnnnnnnn#', '###########'],
  test: ['..#######..', '...#w.c#...', '...#w.c#...', '...#w.c#...', '..#w...c#..', '..#wttt##..', '.#wttwttc#.', '.#tttttwt#.', '#tttwttttt#', '#ggggggggg#', '.#########.'],
  web: ['...#####...', '.##BBGG##..', '.#BBGGGB#..', '#BGGGGBBB#.', '#BGGGBBGB#.', '#BBGBBGGG#.', '#BBBBBGGG#.', '#bBBBBBGb#.', '.#bGBBBb#..', '..#####....', '...........'],
  send: ['.........##', '......###w#', '...###wwpw#', '###wwwwpww#', '#wwwwwpwww#', '.##wwpwww#.', '...#pwwww#.', '...#p#www#.', '...##.#w#..', '.......#...', '...........'],
  ask: ['...#####...', '..#yYYYo#..', '..#yYYyo#..', '..#yYYyo#..', '...#yyo#...', '...#yyo#...', '....#o#....', '....###....', '...#yYo#...', '...#yoo#...', '....###....'],
  wait: ['###########', '#dDDDDDDDd#', '.#ccccccc#.', '.#cyyyyyc#.', '..#cyyyc#..', '...#cyc#...', '..#ccycc#..', '.#cccyccc#.', '.#cyyyyyc#.', '#dDDDDDDDd#', '###########'],
  make: ['###########', '#DDDDDDDDD#', '#DccccccyD#', '#DcccccccD#', '#DccGccccD#', '#DcGGGcGcD#', '#DGGGGGGGD#', '#DggggggGD#', '#ddddddddd#', '###########', '...........'],
  failed: ['.##.....##.', '#RR#...#RR#', '#RRR#.#RRr#', '.#RRR#RRr#.', '..#RRRRr#..', '...#RRr#...', '..#RRRRr#..', '.#RRr#RRr#.', '#RRr#.#RRr#', '#rr#...#rr#', '.##.....##.'],
  found: ['.....#.....', '....#Y#....', '....#Y#....', '####yYy####', '#YYYYYyyyo#', '.#yYYyyyo#.', '..#yYyyo#..', '..#yyyyo#..', '.#yyo#oyo#.', '.#yo#.#oo#.', '.##.....##.'],
};
export const KINDS = Object.keys(ART);

/** One icon with its top left corner at x, y, in the pixels of `g`. */
export function drawIcon(g, kind, x, y) {
  const art = ART[kind];
  if (!art) throw new Error(`Unknown kind of thought: ${kind}`);
  art.forEach((line, j) => [...line].forEach((mark, i) => {
    if (mark === '.') return;
    g.fillStyle = COLOURS[mark];
    g.fillRect(x + i, y + j, 1, 1);
  }));
}

/** What a kind is called. */
export const NAMES = {
  think: 'Thinking', say: 'Said', told: 'Was told', read: 'Reading', search: 'Searching', edit: 'Editing', run: 'Running', test: 'Testing', web: 'On the web',
  send: 'Passing work on', ask: 'Needs you', wait: 'Waiting', make: 'Making a picture', failed: 'Failed', found: 'Found something',
};
