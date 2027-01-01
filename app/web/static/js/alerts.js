// WF-1 Alerts (wireframe "Web app · Alerts"): All / Act today / Reminders / Resolved.
// "Act today" and older alerts come from GET /api/v2/alerts (a hole in your own software newly on CISA's list of
// holes attackers use now). Reminders are the out-of-support programs still on your Action Plan. Dismiss moves an
// alert to Resolved (PUT /api/v2/alerts/resolved) and Bring back undoes it.
'use strict';

(() => {
  const { q, make, getJson, sendJson, errorText, say, plural, problem } = window.CRQ;
  const FIRST = 10;     // the rest waits behind "Show N more"
  let all = false;
  let tab = 'all';
  let items = [];
  let watching = null;

  function when(date) {
    if (!date) return '';
    const day = new Date(`${date}T00:00:00`);
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const days = Math.round((today - day) / 864e5);
    if (days === 0) return 'Today';
    if (days === 1) return 'Yesterday';
    return day.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  function button(text, style, onClick, href) {
    const node = make(href ? 'a' : 'button', `btn ${style}`.trim(), text);
    if (href) node.href = href; else { node.type = 'button'; node.addEventListener('click', onClick); }
    return node;
  }

  async function resolve(item, resolved, control) {
    control.disabled = true;
    const result = await sendJson('/api/v2/alerts/resolved', 'PUT', { id: item.id, resolved });
    if (!result.ok) { control.disabled = false; say(q('#al-message'), 'error', errorText(result)); return; }
    say(q('#al-message'), 'ok', resolved ? 'Moved to Resolved ✓' : 'Back in your alerts ✓');
    document.dispatchEvent(new Event('crq:alerts-changed'));
    load();
  }

  function card(item) {
    const box = make('div', 'card alert-card');
    const main = make('div', 'alert-main');
    const meta = make('div', 'alert-meta');
    const pill = item.kind === 'reminder' ? make('span', 'pill pill-peach', 'Reminder')
      : item.resolved ? make('span', 'pill pill-yellow', 'Resolved')
        : item.urgent ? make('span', 'pill pill-orange', 'Act today') : make('span', 'pill pill-peach', 'Still to fix');
    meta.append(pill, make('span', '', item.when));
    const text = make('p', 'alert-text', item.url ? '' : item.text);
    if (item.url) {
      const link = make('a', '', item.text);
      link.href = item.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      text.append(link);
    }
    if (item.certin) box.classList.add('alert-certin');
    main.append(meta, make('span', 'alert-title', item.title));
    if (item.text) main.append(text);
    if (item.cves && item.cves.length) {   // fix-8: the weaknesses of this one system, in Details
      const more = make('details', 'alert-cves');
      more.append(make('summary', '', `Details for your IT person (${plural(item.cves.length, 'problem')})`),
                  make('p', 'note', item.cves.join(', ')));
      main.append(more);
    }
    const actions = make('div', 'btn-row');
    const task = item.system ? `#actions?system=${encodeURIComponent(item.system)}` : '#actions';   // straight to that system
    if (item.kind === 'reminder') actions.append(button('Show me how', 'btn-dark', null, task));
    else if (item.resolved) {
      actions.append(button('See dashboard', '', null, '#dashboard'));
      const back = button('Bring back', '', () => resolve(item, false, back));
      actions.append(back);
    } else {
      actions.append(button('Show me how', item.urgent ? 'btn-orange' : 'btn-dark', null, task));
      const dismiss = button('Dismiss', '', () => resolve(item, true, dismiss));
      dismiss.setAttribute('aria-label', `Dismiss: ${item.title}`);
      actions.append(dismiss);
    }
    box.append(main, actions);
    return box;
  }

  function draw() {
    for (const node of document.querySelectorAll('#page-alerts .tab')) node.setAttribute('aria-selected', String(node.dataset.tab === tab));
    const inTab = name => items.filter(item => (name === 'all' ? !item.resolved
      : name === 'today' ? item.urgent && !item.resolved
        : name === 'reminders' ? !item.urgent && !item.resolved : item.resolved));
    for (const node of document.querySelectorAll('#page-alerts .tab')) {
      node.dataset.label = node.dataset.label || node.textContent;
      node.textContent = `${node.dataset.label} (${inTab(node.dataset.tab).length})`;
    }
    const shown = inTab(tab);
    const list = q('#al-list');
    if (shown.length) {
      const cards = (all ? shown : shown.slice(0, FIRST)).map(card);
      if (cards.length < shown.length) cards.push(button(`Show ${shown.length - cards.length} more`, '', () => { all = true; draw(); list.children[FIRST].querySelector('.btn').focus(); }));
      list.replaceChildren(...cards);
      return;
    }
    const empty = make('div', 'card');
    const words = {
      all: 'No alerts right now. ', today: 'Nothing to do today. ', reminders: 'No reminders. ', resolved: 'Nothing resolved yet. ',
    }[tab];
    let watched = '';
    if (watching && watching.programs) {
      watched = `CRQ watches ${watching.watched} of your ${watching.programs} programs every night`
        + (watching.names && watching.names.length ? ` (${watching.names.join(', ')}…)` : '') + '.';
    } else watched = 'Add your systems in My Business and CRQ watches them every night.';
    empty.append(make('p', 'empty', words + (tab === 'resolved' ? '' : watched)));
    list.replaceChildren(empty);
  }

  async function load() {
    const [data, plan] = await Promise.all([getJson('/api/v2/alerts'), getJson('/api/v2/actions')]);
    if (!data.ok) { q('#al-list').replaceChildren(problem(data, load)); return; }
    watching = data.watching;
    items = data.alerts.map(alert => (alert.kind === 'certin' ? {
      // CERT-In (Govt. of India) warning: the sentence, then the official note
      kind: 'alert', certin: true, id: alert.id, resolved: alert.resolved, urgent: alert.urgency === 'Urgent', when: when(alert.date),
      title: alert.title, text: `Official CERT-In note ${alert.cve_id}`, url: alert.url, system: alert.asset_ids[0], cves: alert.cve_ids.length > 1 ? alert.cve_ids : [],
    } : {
      // fix-8: one alert per system; the full title from the server (never cut at a '.', so "10.14" stays whole)
      kind: 'alert', id: alert.id, resolved: alert.resolved, urgent: alert.urgency === 'Urgent', when: when(alert.date),
      title: alert.title, text: '', cves: alert.cve_ids, system: alert.asset_ids[0],
    }));
    // fix-8: one "Out of support" reminder per system (its programs together), not one per program
    const bySystem = new Map();
    for (const task of (plan && plan.tasks) || []) {
      if (!task.key.startsWith('upgrade:')) continue;
      const id = task.asset_id || task.key;
      if (!bySystem.has(id)) bySystem.set(id, []);
      bySystem.get(id).push(task);
    }
    for (const tasks of bySystem.values()) {
      const title = tasks.length === 1 ? tasks[0].task
        : `Upgrade ${tasks.length} programs on ${tasks[0].asset_name}: their makers no longer fix security problems`;
      items.push({ kind: 'reminder', urgent: false, resolved: false, when: 'Out of support', title, system: tasks[0].asset_id,
                   text: tasks.length === 1 ? tasks[0].why : tasks.map(t => t.task).join(' · ') });
    }
    draw();
  }

  document.addEventListener('DOMContentLoaded', () => {
    for (const node of document.querySelectorAll('#page-alerts .tab')) {
      node.addEventListener('click', () => { tab = node.dataset.tab; all = false; draw(); });
    }
  });
  document.addEventListener('crq:page', event => { if (event.detail === 'alerts') load(); });
})();
