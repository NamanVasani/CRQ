// Customer UI v2 (V2-P4): Settings. The "Advanced view" switch (off by default, remembered in this browser
// only) shows or hides everything marked .advanced-only: the expert modules (maths, CVE lists, loss curve,
// tornado, planner, snapshots, audit log, glossary). Also the change-password form (POST /api/auth/password).
// UI-W2: the business profile (name + turnover band), the password form in a dialog, the 2-step login status and an
// honest "Delete my account" dialog (not automated yet). Plain JavaScript; server text via textContent only.
// FIX-M3: records kept (for the insurer report), the turnover shown with Indian commas, a real "Delete my account"
// (type the business name; POST /api/v2/account/delete, then the login page) and a visible answer to every click.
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
    const said = q('#advanced-message');
    if (said) said.textContent = on ? 'On. The detailed pages are now in the menu, under "Advanced view".' : 'Off. Most owners never need it.';
    if (on && q('#advanced-note')) q('#advanced-note').hidden = true;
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
    if (form.elements.new.value.length < 10) { message.textContent = 'The new password needs at least 10 characters.'; return; }
    const response = await fetch('/api/auth/password', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ current: form.elements.current.value, new: form.elements.new.value }),
    });
    let result = {};
    try { result = await response.json(); } catch { result = {}; }
    if (result.ok) {
      form.reset();
      message.textContent = 'Password changed ✓. Other phones and computers must log in again with the new password.';
      q('#account-message').textContent = 'Password changed ✓';
    } else if (response.status === 429) {
      message.textContent = 'Too many tries. Wait a few minutes and try again.';
    } else {
      message.textContent = (result.errors || ['Could not change the password.']).join(' · ');
    }
  }

  // ---------- Business profile ----------
  const send = async (url, method, body) => {
    const response = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (response.status === 403) data = { ok: false, errors: ['Your role can only look, not change this. Ask an owner.'] };
    return data;
  };
  let profileName = '';
  let profileDirty = false;   // never overwrite what the person is typing with a reload
  async function loadProfile() {
    let prof;
    let me;
    try { [prof, me] = await Promise.all([(await fetch('/api/v2/profile')).json(), (await fetch('/api/v2/summary')).json()]); } catch { return; }
    const form = q('#profile-form');
    const select = q('#profile-band');
    profileName = me.company || '';
    if (profileDirty) return;
    select.replaceChildren(...prof.bands.map(band => new Option(band.label, band.key)), new Option('Prefer not to say', ''));
    select.value = prof.turnover_band || '';
    // R1-B: kind of business, people and the exact turnover
    q('#profile-sector').replaceChildren(new Option('Choose…', ''), ...(prof.sectors || []).map(item => new Option(item.label, item.key)));
    q('#profile-sector').value = prof.sector || '';
    q('#profile-records').replaceChildren(new Option('Choose…', ''), ...(prof.records || []).map(item => new Option(item.label, item.key)));
    q('#profile-records').value = prof.records_band || '';
    form.elements.employees.value = prof.employees ? String(prof.employees) : '';
    form.elements.turnover_inr.value = prof.turnover_inr ? Number(prof.turnover_inr).toLocaleString('en-IN') : '';
    form.elements.name.value = profileName;
  }

  async function saveProfile(event) {
    event.preventDefault();
    const form = event.target;
    const message = q('#profile-message');
    message.className = 'import-result';
    message.textContent = 'Saving…';
    const problems = [];
    const name = form.elements.name.value.trim();
    if (!name) { message.textContent = 'Give your business a name.'; return; }
    if (name !== profileName) {
      const renamed = await send('/api/orgs/current', 'PUT', { name });
      if (renamed.ok) { profileName = renamed.name; const title = q('#company'); if (title) title.textContent = renamed.name; }
      else problems.push(...(renamed.errors || ['Could not rename the business.']));
    }
    const band = await send('/api/v2/profile', 'PUT', {
      turnover_band: form.elements.turnover_band.value || null,
      turnover_inr: form.elements.turnover_inr.value.trim() || null,
      sector: form.elements.sector.value || null,
      employees: form.elements.employees.value.trim() || null,
      records_band: form.elements.records_band.value || null,
    });
    if (band.ok === false) problems.push(...(band.errors || ['Could not save the turnover.']));
    message.className = `import-result${problems.length ? ' is-error' : ' is-ok'}`;
    message.textContent = problems.length ? problems.join(' · ') : 'Saved ✓ Your risk numbers were updated.';
    if (!problems.length) profileDirty = false;
    if (!problems.length || band.ok !== false) document.dispatchEvent(new Event('crq:inventory-changed'));
  }

  // ---------- FIX-M3: Delete my account (owner) ----------
  function openDelete() {
    const name = q('#company').textContent.trim();
    q('#delete-name').textContent = name;
    const form = q('#delete-form');
    form.reset();
    q('#delete-confirm').disabled = true;
    q('#delete-message').textContent = '';
    form.elements.business_name.oninput = () => {
      q('#delete-confirm').disabled = form.elements.business_name.value.trim().toLowerCase() !== name.toLowerCase();
    };
  }

  async function deleteAccount(event) {
    event.preventDefault();
    const message = q('#delete-message');
    q('#delete-confirm').disabled = true;
    message.textContent = 'Deleting…';
    const result = await send('/api/v2/account/delete', 'POST', { business_name: event.target.elements.business_name.value });
    if (result.ok) {
      message.textContent = 'Deleted. Taking you to the log-in page…';
      setTimeout(() => location.assign('/login?deleted=1'), 1200);
    } else {
      message.textContent = (result.errors || [result.detail || 'Could not delete. Try again.']).join(' · ');
      q('#delete-confirm').disabled = false;
    }
  }

  function dialog(openId, dialogId, closeId) {
    const box = q(dialogId);
    const opener = q(openId);
    opener.addEventListener('click', () => box.showModal());
    q(closeId).addEventListener('click', () => box.close());
    box.addEventListener('close', () => opener.focus());
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!q('#profile-form')) return;   // BLANK-5: this screen is emptied for a redesign
    q('#profile-form').addEventListener('submit', saveProfile);
    q('#profile-form').addEventListener('input', () => { profileDirty = true; });
    q('#profile-form').addEventListener('change', () => { profileDirty = true; });
    dialog('#password-open', '#password-dialog', '#password-close');
    dialog('#delete-account', '#delete-dialog', '#delete-close');
    q('#delete-account').addEventListener('click', openDelete);
    q('#delete-form').addEventListener('submit', deleteAccount);
    for (const id of ['#download-all', '#download-list']) {
      q(id).addEventListener('click', () => { q('#download-message').textContent = 'Download started ✓ Look in your Downloads folder.'; });
    }
    document.addEventListener('crq:me', event => { q('#account-email').textContent = `Logged in as ${event.detail.email || ''}`; });
    loadProfile();
    window.addEventListener('hashchange', () => { if (location.hash === '#settings') loadProfile(); });
    const box = q('#advanced-toggle');
    box.checked = isOn();
    if (isOn()) q('#advanced-message').textContent = 'On. The detailed pages are now in the menu, under "Advanced view".';
    box.addEventListener('change', () => setAdvanced(box.checked));
    q('#password-form').addEventListener('submit', changePassword);
  });
})();
