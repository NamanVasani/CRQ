// Login and first sign-up (S7-T1). Plain JavaScript; server text goes in with textContent (never as HTML).
'use strict';

(() => {
  const q = selector => document.querySelector(selector);

  async function send(path) {
    const form = q('#login-form');
    const message = q('#login-message');
    message.textContent = '';
    const body = { email: form.email.value, password: form.password.value };
    if (path.endsWith('signup') && form.invite.value.trim()) body.invite = form.invite.value.trim();
    const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const result = await response.json().catch(() => ({}));
    if (response.ok && result.ok) {
      location.replace('/');
      return;
    }
    message.textContent = (result.errors || [result.error || 'something went wrong']).join(' · ');
  }

  document.addEventListener('DOMContentLoaded', async () => {
    q('#login-form').addEventListener('submit', event => { event.preventDefault(); send('/api/auth/login'); });
    q('#signup-button').addEventListener('click', () => {
      if (q('#login-form').reportValidity()) send('/api/auth/signup');
    });
    // Ready: the buttons start disabled so a click before this script runs can't submit the form natively.
    q('#login-button').disabled = false;
    q('#signup-button').disabled = false;
    try {
      const status = await (await fetch('/api/auth/status')).json();
      q('#signup-hint').hidden = !status.signup_open;
    } catch (error) { /* logging in still works */ }
  });
})();
