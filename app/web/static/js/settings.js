// WF-1 Settings (wireframe "Web app · Settings"): Business profile (name, business type, turnover, people, payments;
// this replaces any onboarding), Alerts (email on/off), People (members and invite links), Your data (export,
// backup, delete), plus password change and 2-step login. Every part uses CRQ's existing APIs.
'use strict';

(() => {
  const { q, make, getJson, sendJson, errorText, say, rupees } = window.CRQ;
  const ROLE_WORDS = { owner: 'Owner', analyst: 'IT helper', viewer: 'Viewer (read-only)' };
  let me = null;

  // ---------- Business profile ----------
  async function loadProfile() {
    const prof = await getJson('/api/v2/profile');
    if (!prof.ok) return;
    const form = q('#st-profile');
    form.elements.business_name.value = prof.business_name || '';
    const sector = form.elements.sector;
    sector.replaceChildren(make('option', '', 'Choose…'));
    sector.options[0].value = '';
    for (const item of prof.sectors || []) {
      const option = make('option', '', item.label);
      option.value = item.key;
      sector.append(option);
    }
    sector.value = prof.sector || '';
    form.elements.turnover_inr.value = prof.turnover_inr ? window.CRQ.indian(prof.turnover_inr) : '';
    form.elements.employees.value = prof.employees || '';
    q('#st-payments').replaceChildren(...(prof.payment_methods || []).map(method => {
      const label = make('label', 'check');
      const box = make('input');
      Object.assign(box, { type: 'checkbox', name: 'payments', value: method.key, checked: (prof.payments || []).includes(method.key) });
      label.append(box, method.label);
      return label;
    }));
  }

  async function saveProfile(event) {
    event.preventDefault();
    const form = event.target;
    const out = q('#st-profile-result');
    const name = form.elements.business_name.value.trim();
    if (!name) { say(out, 'error', 'Type your business name.'); return; }
    say(out, '', 'Saving…');
    const current = (window.CRQ.profile && window.CRQ.profile.business_name) || '';
    if (name !== current) {
      const renamed = await sendJson('/api/orgs/current', 'PUT', { name });
      if (!renamed.ok) { say(out, 'error', errorText(renamed)); return; }
    }
    const result = await sendJson('/api/v2/profile', 'PUT', {
      sector: form.elements.sector.value || null,
      turnover_inr: form.elements.turnover_inr.value.trim() || null,
      employees: form.elements.employees.value.trim() || null,
      payments: [...form.querySelectorAll('input[name="payments"]:checked')].map(box => box.value),
    });
    if (!result.ok) { say(out, 'error', errorText(result)); return; }
    say(out, 'ok', result.turnover_inr ? `Saved ✓ Your numbers now use your turnover of ${rupees(result.turnover_inr)}.` : 'Saved ✓');
    document.dispatchEvent(new Event('crq:risk-changed'));
  }

  // ---------- Password ----------
  async function changePassword(event) {
    event.preventDefault();
    const form = event.target;
    const out = q('#st-password-result');
    if (form.elements.new_password.value.length < 10) { say(out, 'error', 'The new password needs at least 10 characters.'); return; }
    say(out, '', 'Changing…');
    const result = await sendJson('/api/auth/password', 'POST', { current: form.elements.current_password.value, new: form.elements.new_password.value });
    if (!result.ok) { say(out, 'error', errorText(result)); return; }
    form.reset();
    say(out, 'ok', 'Password changed ✓ Other phones and computers must log in again.');
  }

  // ---------- 2-step login ----------
  async function load2fa() {
    const data = await getJson('/api/auth/2fa');
    if (!data.ok) return;
    q('#st-2fa-state').textContent = data.enabled ? `2-step login is on${data.since ? ` since ${data.since.slice(0, 10)}` : ''} ✓` : '2-step login is off';
    q('#st-2fa-start').hidden = data.enabled;
    q('#st-2fa-off').hidden = !data.enabled;
    q('#st-2fa-setup').hidden = true;
  }
  async function start2fa() {
    const out = q('#st-2fa-result');
    say(out, '', '');
    const result = await sendJson('/api/auth/2fa/setup', 'POST', {});
    if (!result.ok) { say(out, 'error', errorText(result)); return; }
    q('#st-2fa-qr').src = result.qr;
    q('#st-2fa-secret').textContent = result.secret;
    q('#st-2fa-setup').hidden = false;
    q('#st-2fa-start').hidden = true;
    q('#st-2fa-setup').elements.code.focus();
  }
  async function enable2fa(event) {
    event.preventDefault();
    const out = q('#st-2fa-result');
    const result = await sendJson('/api/auth/2fa/enable', 'POST', { code: event.target.elements.code.value.trim() });
    event.target.elements.code.value = '';
    if (!result.ok) { say(out, 'error', errorText(result)); return; }
    q('#st-2fa-qr').removeAttribute('src');
    q('#st-2fa-secret').textContent = '';
    q('#st-2fa-code-list').textContent = (result.recovery_codes || []).join('  ');
    q('#st-2fa-codes').hidden = false;
    say(out, 'ok', '2-step login is on ✓ Next time you log in, CRQ asks for a code from your app.');
    load2fa();
  }
  async function disable2fa(event) {
    event.preventDefault();
    const form = event.target;
    const out = q('#st-2fa-result');
    const result = await sendJson('/api/auth/2fa/disable', 'POST', { password: form.elements.password.value, code: form.elements.code.value.trim() });
    form.reset();
    if (!result.ok) { say(out, 'error', errorText(result)); return; }
    q('#st-2fa-codes').hidden = true;
    say(out, 'ok', '2-step login is off.');
    load2fa();
  }

  // ---------- Alerts ----------
  async function loadAlerts() {
    const data = await getJson('/api/alerts/channels');
    if (!data.ok) return;
    const box = q('#st-email');
    const ready = data.ready && data.ready.email;
    box.checked = Boolean(data.channels && data.channels.email);
    box.disabled = !ready && !box.checked;
    q('#st-email-label').textContent = ready || box.checked
      ? `Email me when attackers use a hole in my software${data.email ? ` (${data.email})` : ''}`
      : 'Email me when attackers use a hole in my software (email sending is not set up on this CRQ server yet)';
  }
  async function toggleEmail(event) {
    const on = event.target.checked;
    const out = q('#st-alerts-result');
    const result = on ? await sendJson('/api/alerts/channels/email', 'PUT', {}) : await window.CRQ.call('/api/alerts/channels/email', { method: 'DELETE' });
    if (!result.ok) { event.target.checked = !on; say(out, 'error', errorText(result)); return; }
    say(out, 'ok', on ? 'Alerts will be emailed to you ✓' : 'Email alerts are off.');
  }

  // ---------- People ----------
  async function loadPeople() {
    const box = q('#st-people');
    const owner = me && me.org && me.org.role === 'owner';
    q('#st-invite').hidden = !owner;
    if (!owner) {
      box.replaceChildren(make('div', 'person', `You are ${ROLE_WORDS[(me && me.org && me.org.role)] || 'a member'} here. Only an owner can see and invite people.`));
      return;
    }
    const data = await getJson('/api/orgs/current/members');
    if (!data.ok) return;
    box.replaceChildren(...(data.members || []).map(member => {
      const row = make('div', 'person');
      const who = make('span');
      who.append(make('strong', '', member.email), ` · ${ROLE_WORDS[member.role] || member.role}${member.two_factor ? ' · 2-step login on' : ''}`);
      row.append(who, make('span', 'pill pill-grey', ROLE_WORDS[member.role] || member.role));
      return row;
    }));
  }
  async function invite(event) {
    event.preventDefault();
    const out = q('#st-invite-result');
    const role = event.target.elements.role.value;
    const result = await sendJson('/api/orgs/current/invites', 'POST', { role });
    if (!result.ok) { say(out, 'error', errorText(result)); return; }
    const link = `${location.origin}/login?invite=${encodeURIComponent(result.code || '')}`;
    say(out, 'ok', `Invite link for ${ROLE_WORDS[role] || role} (works once, for 7 days). Send it on WhatsApp or by email: ${link}`);
    if (navigator.clipboard) navigator.clipboard.writeText(link).then(() => { out.textContent += ' · Copied ✓'; }).catch(() => {});
  }

  // ---------- Your data ----------
  const installationOwner = () => me && me.org && me.org.role === 'owner' && me.org.id === 1;
  async function loadBackups() {
    q('#st-backup').hidden = !installationOwner();
    if (!installationOwner()) { q('#st-backups').textContent = ''; return; }
    const data = await getJson('/api/backups');
    if (!data.ok) return;
    const newest = (data.backups || [])[0];
    q('#st-backups').textContent = newest
      ? `Last backup: ${(newest.created_at || newest.file).slice(0, 16).replace('T', ' ')}${newest.last_drill ? ` · restore check ${newest.last_drill.ok ? 'passed ✓' : 'FAILED'}` : ''} · ${data.backups.length} kept`
      : 'No backup yet.';
  }
  async function makeBackup() {
    const out = q('#st-backup-result');
    const done = window.CRQ.busy('Making a backup and test-restoring it…');
    say(out, '', 'Making a backup and test-restoring it…');
    const result = await window.CRQ.call('/api/backups', { method: 'POST' });
    done();
    say(out, result.ok ? 'ok' : 'error', result.ok ? `Backup made ✓ Restore check passed (${result.drill.tables} tables match).` : errorText(result));
    loadBackups();
  }
  async function deleteAccount(event) {
    event.preventDefault();
    const out = q('#st-delete-result');
    const result = await sendJson('/api/v2/account/delete', 'POST', { business_name: event.target.elements.business_name.value });
    if (!result.ok) { say(out, 'error', errorText(result)); return; }
    say(out, 'ok', 'Deleted. Taking you to the log-in page…');
    setTimeout(() => location.assign('/login?deleted=1'), 1200);
  }

  async function load() {
    me = await getJson('/api/auth/me');
    q('#st-delete-open').hidden = !(me.org && me.org.role === 'owner');
    await Promise.all([loadProfile(), load2fa(), loadAlerts(), loadPeople(), loadBackups()]);
  }

  document.addEventListener('DOMContentLoaded', () => {
    q('#st-profile').addEventListener('submit', saveProfile);
    q('#st-password').addEventListener('submit', changePassword);
    q('#st-2fa-start').addEventListener('click', start2fa);
    q('#st-2fa-setup').addEventListener('submit', enable2fa);
    q('#st-2fa-off').addEventListener('submit', disable2fa);
    q('#st-email').addEventListener('change', toggleEmail);
    q('#st-invite').addEventListener('submit', invite);
    q('#st-backup').addEventListener('click', makeBackup);
    q('#st-delete-open').addEventListener('click', () => { q('#st-delete').hidden = false; q('#st-delete').elements.business_name.focus(); });
    q('#st-delete').addEventListener('submit', deleteAccount);
  });
  document.addEventListener('crq:page', event => { if (event.detail === 'settings') load(); });
})();
