// Login and first sign-up (S7-T1), and the 2FA code step (S7-T9). Plain JavaScript; server text goes in with textContent (never as HTML).
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  try { sessionStorage.clear(); } catch { /* blocked */ }   // deep test: nothing saved from an earlier log-in

  async function send(path) {
    const form = q('#login-form');
    const message = q('#login-message');
    message.textContent = '';
    const body = { email: form.email.value, password: form.password.value };
    if (path.endsWith('signup') && form.invite.value.trim()) body.invite = form.invite.value.trim();
    else if (path.endsWith('signup')) {   // R1-B: about the business (the name is needed, the rest helps the numbers)
      if (!form.business_name.value.trim()) {
        q('#signup-business').hidden = false;
        message.textContent = 'Type your business name to create an account.';
        form.business_name.focus();
        return;
      }
      body.business_name = form.business_name.value.trim();   // WF-1: the rest of the profile lives in Settings
      const band = form.querySelector('input[name="turnover_band"]:checked');
      if (band) body.turnover_band = band.value;   // deep test: optional one-tap turnover band
    }
    message.textContent = path.endsWith('signup') ? 'Creating your account…' : 'Logging in…';   // FIX-M3: visible feedback
    const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const result = await response.json().catch(() => ({}));
    if (response.ok && result.ok && result.two_factor) {   // S7-T9: password right, now the code
      showCodeStep(true);
      return;
    }
    if (response.ok && result.ok) {
      location.replace('/');
      return;
    }
    message.textContent = (result.errors || [result.error || 'something went wrong']).join(' · ');
  }

  function showCodeStep(show) {
    q('#login-form').hidden = show;
    q('#code-form').hidden = !show;
    q('#code-message').textContent = '';
    if (show) q('#code-form').code.focus();
  }

  // WF-1: "New here? Check my risk — free" switches the page to creating an account (and back)
  let signupOpen = false;
  function mode(signup) {
    q('#login-title').textContent = signup ? 'Check my risk — free' : 'Welcome back';
    q('#login-sub').textContent = signup ? 'Create your account. It takes a minute.' : 'Sign in to see your risk in rupees.';
    q('#signup-business').hidden = !signup || Boolean(q('#login-form').invite.value);
    q('#signup-hint').hidden = !signup;
    q('#signup-turnover').hidden = !signup || Boolean(q('#login-form').invite.value);
    q('#signup-button').hidden = !signup;
    q('#login-button').hidden = signup;
    q('#signup-switch').hidden = signup || !signupOpen;
    q('#login-switch').hidden = !signup;
    q('#login-form').password.autocomplete = signup ? 'new-password' : 'current-password';
  }

  async function sendCode() {
    const form = q('#code-form');
    const message = q('#code-message');
    message.textContent = '';
    const response = await fetch('/api/auth/login/2fa', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: form.code.value }) });
    const result = await response.json().catch(() => ({}));
    if (response.ok && result.ok) {
      location.replace('/');
      return;
    }
    form.code.value = '';
    message.textContent = (result.errors || [result.error || 'something went wrong']).join(' · ');
  }

  document.addEventListener('DOMContentLoaded', async () => {
    // R1-C: an invite link (/login?invite=CODE) fills the invite code in, so the new person only types e-mail and password.
    const invite = new URLSearchParams(location.search).get('invite');
    if (invite) q('#login-form').invite.value = invite.slice(0, 200);
    if (invite) { q('#invite-row').hidden = false; q('#invite-hint').hidden = false; }
    mode(Boolean(invite));
    // FIX-M3: after "Delete my account"
    if (new URLSearchParams(location.search).get('deleted')) q('#login-message').textContent = 'Your account and your business data were deleted.';
    q('#login-form').addEventListener('submit', event => { event.preventDefault(); send('/api/auth/login'); });
    q('#signup-button').addEventListener('click', () => {
      if (q('#login-form').reportValidity()) send('/api/auth/signup');
    });
    q('#code-form').addEventListener('submit', event => { event.preventDefault(); sendCode(); });
    q('#code-back').addEventListener('click', () => showCodeStep(false));
    q('#code-button').disabled = false;
    // Ready: the buttons start disabled so a click before this script runs can't submit the form natively.
    q('#login-button').disabled = false;
    q('#signup-button').disabled = false;
    q('#signup-open').addEventListener('click', () => mode(true));
    q('#login-open').addEventListener('click', () => mode(false));
    try {
      const status = await (await fetch('/api/auth/status')).json();
      signupOpen = Boolean(status.signup_open);
      mode(Boolean(invite));
      if (invite) q('#signup-switch').hidden = true;
      if (status.demo_login) {   // S9-T3: the public online demo (fictional company, reset every night)
        const form = q('#login-form');
        form.email.value = status.demo_login.email;
        form.password.value = status.demo_login.password;
        q('#demo-hint').textContent = `Public demo with a made-up company (reset every night). Log in as ${status.demo_login.email}, password ${status.demo_login.password}.`;
        q('#demo-hint').hidden = false;
        q('#signup-switch').hidden = true;
      }
    } catch (error) { /* logging in still works */ }
  });
})();
