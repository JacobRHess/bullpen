// The lines with a button over the office. On a phone the office is too small for them, so they stand below it.
const PHONE = '(max-width: 800px)';

export function hang(node, home) {
  const phone = matchMedia(PHONE), put = () => { if (phone.matches) document.querySelector('aside').prepend(node); else home().append(node); };
  phone.addEventListener('change', put);
  put();
}
