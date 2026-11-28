// Security card (S7-T9): switch two-factor log-in (authenticator app, TOTP) on or off for your own account.
// Plain JavaScript; server text goes in with textContent (never as HTML). The QR picture comes from CRQ itself.
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  const json = body => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  const say = text => { q('#twofa-message').textContent = text; };
  const problems = result => (result.errors || [result.detail || result.error || 'something went wrong']).join(' · ');

  async function load() {
    const data = await (await fetch('/api/auth/2fa')).json();
    q('#twofa-status').textContent = data.enabled
      ? `Two-factor log-in is ON (recovery codes left: ${data.recovery_codes_left}).`
      : 'Two-factor log-in is off.';
    q('#twofa-start').hidden = data.enabled;
    q('#twofa-disable-form').hidden = !data.enabled;
    if (data.enabled) q('#twofa-setup').hidden = true;
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!q('#security')) return;
    load().catch(() => {});
    q('#twofa-start').addEventListener('click', async () => {
      say('');
      const result = await (await fetch('/api/auth/2fa/setup', json())).json();
      if (!result.ok) { say(problems(result)); return; }
      q('#twofa-qr').src = result.qr;
      q('#twofa-secret').textContent = result.secret;
      q('#twofa-setup').hidden = false;
      q('#twofa-codes-box').hidden = true;
      q('#twofa-start').hidden = true;
      q('#twofa-enable-form').code.focus();
    });
    q('#twofa-enable-form').addEventListener('submit', async event => {
      event.preventDefault();
      const result = await (await fetch('/api/auth/2fa/enable', json({ code: event.target.code.value }))).json();
      event.target.code.value = '';
      if (!result.ok) { say(problems(result)); return; }
      q('#twofa-setup').hidden = true;
      q('#twofa-qr').removeAttribute('src');
      q('#twofa-secret').textContent = '';
      const list = q('#twofa-codes');
      list.replaceChildren(...result.recovery_codes.map(code => {
        const item = document.createElement('li');
        item.textContent = code;
        return item;
      }));
      q('#twofa-codes-box').hidden = false;
      say('Two-factor log-in is on. Next time you log in, CRQ asks for a code from your app.');
      load();
    });
    q('#twofa-disable-form').addEventListener('submit', async event => {
      event.preventDefault();
      const form = event.target;
      const result = await (await fetch('/api/auth/2fa/disable', json({ password: form.password.value, code: form.code.value }))).json();
      form.password.value = '';
      form.code.value = '';
      say(result.ok ? 'Two-factor log-in is off.' : problems(result));
      q('#twofa-codes-box').hidden = true;
      load();
    });
  });
})();
