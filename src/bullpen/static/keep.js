// What this browser remembers of the page. One that blocks storage only forgets it.
export function kept(key) {
  try { return localStorage.getItem(key); } catch (e) { console.warn(`Could not read ${key}:`, e); return null; }
}

/** Gives whether it will still be known after a reload. */
export function keep(key, value) {
  try { localStorage.setItem(key, value); return true; } catch (e) { console.warn(`Could not remember ${key}:`, e); return false; }
}
