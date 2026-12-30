const code = document.getElementById('code'), said = document.getElementById('said'), button = document.querySelector('button');
document.getElementById('home').hidden = navigator.standalone === true || matchMedia('(display-mode: standalone)').matches;

document.querySelector('form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const digits = code.value.replace(/\D/g, '');
  if (digits.length !== 8) { said.textContent = 'The code has 8 digits.'; return; }
  button.disabled = true;
  said.textContent = 'Checking';
  try {
    const r = await fetch('./api/phone/pair', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Bullpen': '1' }, body: JSON.stringify({ code: digits }) });
    if (r.ok) { location.replace('./'); return; }
    said.textContent = (await r.json()).message;
  } catch (error) {
    console.error(error);
    said.textContent = 'Your PC did not answer. Check that Bullpen runs there and Tailscale is on here.';
  }
  button.disabled = false;
});
