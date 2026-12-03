// Customer UI v2 (V2-P4): Settings. The "Advanced view" switch (off by default, remembered in this browser
// only) shows or hides everything marked .advanced-only: the expert modules (maths, CVE lists, loss curve,
// tornado, planner, snapshots, audit log, glossary). Also the change-password form (POST /api/auth/password).
// Plain JavaScript; server text via textContent only.
'use strict';

(() => {
  const KEY = 'crq-advanced';
  const q = selector => document.querySelector(selector);

  function isOn() {
    try { return window.localStorage.getItem(KEY) === '1'; } catch { return false; }
  }

  function setAdvanced(on) {
    try { window.localStorage.setItem(KEY, on ? '1' : '0'); } catch { /* private mode: this page only */ }
    document.body.classList.toggle('advanced', on);
    const box = q('#advanced-toggle');
    if (box) box.checked = on;
    if (on) q('#advanced-note').hidden = true;
    document.dispatchEvent(new CustomEvent('crq:advanced', { detail: on }));
  }
  window.crqSetAdvanced = setAdvanced;
  document.body.classList.toggle('advanced', isOn());   // before the first paint of the modules (script is deferred)

  async function changePassword(event) {
    event.preventDefault();
    const form = event.target;
    const message = q('#password-message');
    if (form.elements.new.value !== form.elements.again.value) {
      message.textContent = 'The two new passwords are not the same.';
      return;
    }
    message.textContent = 'Changing…';
    const response = await fetch('/api/auth/password', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ current: form.elements.current.value, new: form.elements.new.value }),
    });
    let result = {};
    try { result = await response.json(); } catch { result = {}; }
    if (result.ok) {
      form.reset();
      message.textContent = 'Password changed. Other devices that were logged in with the old password are logged out.';
    } else if (response.status === 429) {
      message.textContent = 'Too many tries. Wait a few minutes and try again.';
    } else {
      message.textContent = (result.errors || ['Could not change the password.']).join(' · ');
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const box = q('#advanced-toggle');
    box.checked = isOn();
    box.addEventListener('change', () => setAdvanced(box.checked));
    q('#password-form').addEventListener('submit', changePassword);
  });
})();
