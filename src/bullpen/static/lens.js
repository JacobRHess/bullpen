// Showing small pixel art large, and cutting words to a width.

/** At a scale between whole numbers, doubling the pixels cleanly first and shrinking the result
 * keeps them close to even. Resizing straight to it would make some twice as wide as others. */
export function makeLens() {
  const big = document.createElement('canvas'), bigOut = big.getContext('2d');
  return (out, low, w, h, s) => {
    const whole = Math.ceil(s);
    out.imageSmoothingEnabled = s !== whole;
    if (s === whole || s < 1) { out.drawImage(low, 0, 0, w * s, h * s); return; }
    if (big.width !== w * whole || big.height !== h * whole) { big.width = w * whole; big.height = h * whole; }
    bigOut.imageSmoothingEnabled = false;
    bigOut.drawImage(low, 0, 0, big.width, big.height);
    out.drawImage(big, 0, 0, w * s, h * s);
  };
}

/** The text, or as much of it as fits in `width` with an ellipsis. `measure` gives the width of a text. */
export function cutTo(text, width, measure) {
  if (measure(text) <= width) return text;
  let lo = 0, hi = text.length;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (measure(`${text.slice(0, mid)}…`) <= width) lo = mid; else hi = mid - 1;
  }
  return lo ? `${text.slice(0, lo).trimEnd()}…` : '';
}
