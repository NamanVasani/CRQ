// Organisations and people (S7-T2): switch organisation, and (owners) roles, invites and new orgs.
// Plain JavaScript; server text goes in with textContent (never as HTML).
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const json = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const say = (text) => { q('#people-message').textContent = text; };
  const problems = result => (result.errors || [result.detail || result.error || 'something went wrong']).join(' · ');

  function renderSwitch(me) {
    const select = q('#org-switch');
    select.replaceChildren();
    for (const org of me.orgs || []) {
      const option = make('option', '', org.name);
      option.value = org.id;
      select.append(option);
    }
    if (me.org) select.value = me.org.id;
    select.hidden = (me.orgs || []).length < 2;
    q('#user-role').textContent = me.org ? me.org.role : 'no organisation';
    document.body.dataset.role = me.org ? me.org.role : 'none';   // R1-C: CSS hides edit buttons for viewers
  }

  async function loadMembers() {
    const data = await (await fetch('/api/orgs/current/members')).json();
    const body = q('#member-rows');
    body.replaceChildren();
    for (const member of data.members || []) {
      const row = make('tr');
      row.dataset.email = member.email;
      const role = make('select');
      for (const name of ['viewer', 'analyst', 'owner']) {
        const option = make('option', '', name);
        option.value = name;
        role.append(option);
      }
      role.value = member.role;
      role.setAttribute('aria-label', `Role of ${member.email}`);
      role.addEventListener('change', async () => {
        const result = await (await fetch(`/api/orgs/current/members/${member.user_id}`, json('PUT', { role: role.value }))).json();
        say(result.ok ? `${member.email} is now ${role.value}.` : problems(result));
        loadMembers();
      });
      const remove = make('button', 'button button-small button-danger', 'Remove');
      remove.type = 'button';
      remove.addEventListener('click', async () => {
        if (!confirm(`Remove ${member.email} from this organisation?`)) return;
        const result = await (await fetch(`/api/orgs/current/members/${member.user_id}`, { method: 'DELETE' })).json();
        say(result.ok ? `${member.email} was removed.` : problems(result));
        loadMembers();
      });
      const roleCell = make('td');
      roleCell.append(role);
      const actions = make('td');
      actions.append(remove);
      // S7-T9: a member who lost their phone (and recovery codes): switch their 2FA off. Not for yourself.
      if (member.two_factor && member.email !== q('#user-email').textContent) {
        const reset = make('button', 'button button-small', 'Reset 2FA');
        reset.type = 'button';
        reset.addEventListener('click', async () => {
          if (!confirm(`Switch off two-factor log-in for ${member.email}? Only do this if they lost their phone. They should set it up again.`)) return;
          const result = await (await fetch(`/api/orgs/current/members/${member.user_id}/2fa`, { method: 'DELETE' })).json();
          say(result.ok ? `2FA for ${member.email} was reset. Ask them to set it up again.` : problems(result));
          loadMembers();
        });
        actions.append(' ', reset);
      }
      row.append(make('td', '', member.two_factor ? `${member.email} · 2FA on` : member.email), roleCell, actions);
      body.append(row);
    }
  }

  async function loadBackups() {
    const data = await (await fetch('/api/backups')).json();
    q('#backup-list').replaceChildren(...(data.backups || []).map(item => {
      const drill = item.last_drill ? `restore drill ${item.last_drill.ok ? 'OK ✓' : 'FAILED'}` : 'never drilled';
      return make('li', '', `${item.file} · ${(item.size_bytes / 1024).toFixed(0)} KB · ${drill}`);
    }));
  }

  document.addEventListener('crq:me', event => {
    const me = event.detail;
    renderSwitch(me);
    const owner = me.org && me.org.role === 'owner';
    if (!q('#people')) return;   // BLANK-5: this screen is emptied for a redesign (People lived in Settings)
    q('#people').hidden = !owner;
    if (owner) loadMembers();
    q('#backup-box').hidden = !(owner && me.org.id === 1);   // backups hold every org: installation owner only
    if (owner && me.org.id === 1) loadBackups();
  });

  document.addEventListener('DOMContentLoaded', () => {
    q('#org-switch').addEventListener('change', async event => {
      const result = await (await fetch('/api/orgs/switch', json('POST', { org_id: Number(event.target.value) }))).json();
      if (result.ok) location.reload();
    });
    if (!q('#invite-form')) return;   // BLANK-5: this screen is emptied for a redesign
    q('#invite-form').addEventListener('submit', async event => {
      event.preventDefault();
      const role = event.target.role.value;
      say('Making the link…');
      const result = await (await fetch('/api/orgs/current/invites', json('POST', { role }))).json();
      // R1-C: a link the owner can paste into WhatsApp or an e-mail ("an analyst", "an owner", "a viewer")
      const article = /^[aeiou]/.test(role) ? 'an' : 'a';
      const link = `${location.origin}/login?invite=${encodeURIComponent(result.code ?? '')}`;
      say(result.ok ? `Invite link for ${article} ${role} (works once, for 7 days). Send it on WhatsApp or by e-mail: ${link}` : problems(result));
      if (result.ok && navigator.clipboard) navigator.clipboard.writeText(link).then(() => say(`${q('#people-message').textContent} · Copied ✓`)).catch(() => {});
    });
    q('#make-backup').addEventListener('click', async () => {
      say('Making a backup and restoring it on a copy…');
      const result = await (await fetch('/api/backups', { method: 'POST' })).json();
      say(result.ok ? `Backup ${result.file} made; restore drill passed (${result.drill.tables} tables match).` : problems(result));
      loadBackups();
    });
    q('#new-org-form').addEventListener('submit', async event => {
      event.preventDefault();
      const result = await (await fetch('/api/orgs', json('POST', { name: event.target.name.value }))).json();
      if (result.ok) location.reload(); else say(problems(result));
    });
  });
})();
