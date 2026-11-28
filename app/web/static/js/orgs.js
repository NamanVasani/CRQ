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
      row.append(make('td', '', member.email), roleCell, actions);
      body.append(row);
    }
  }

  document.addEventListener('crq:me', event => {
    const me = event.detail;
    renderSwitch(me);
    const owner = me.org && me.org.role === 'owner';
    q('#people').hidden = !owner;
    if (owner) loadMembers();
  });

  document.addEventListener('DOMContentLoaded', () => {
    q('#org-switch').addEventListener('change', async event => {
      const result = await (await fetch('/api/orgs/switch', json('POST', { org_id: Number(event.target.value) }))).json();
      if (result.ok) location.reload();
    });
    q('#invite-form').addEventListener('submit', async event => {
      event.preventDefault();
      const role = event.target.role.value;
      const result = await (await fetch('/api/orgs/current/invites', json('POST', { role }))).json();
      say(result.ok ? `Invite code for a ${role}: ${result.code} (${result.note})` : problems(result));
    });
    q('#new-org-form').addEventListener('submit', async event => {
      event.preventDefault();
      const result = await (await fetch('/api/orgs', json('POST', { name: event.target.name.value }))).json();
      if (result.ok) location.reload(); else say(problems(result));
    });
  });
})();
