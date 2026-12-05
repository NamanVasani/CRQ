// Customer UI v2 (V2-P3): Alerts in plain words, and Reports & Compliance (progress over time, readiness bars).
// Plain JavaScript; server text via textContent only. Bars are <meter> elements (no inline styles: strict CSP).
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const rupees = value => (window.crqRupees ? window.crqRupees(value) : `₹${Math.round(value)}`);
  const meter = (value, max, label) => {
    const bar = make('meter', '', `${Math.round(value)}`);
    Object.assign(bar, { min: 0, max, value });
    bar.setAttribute('aria-label', label);
    return bar;
  };
  // UI-W2: a wireframe bar (a <span> whose width is set through the style object: allowed by the strict CSP).
  const bar = (percent, label) => {
    const outer = make('div', 'bar');
    outer.setAttribute('role', 'img');
    outer.setAttribute('aria-label', label);
    const fill = make('span');
    fill.style.width = `${Math.max(0, Math.min(100, percent))}%`;
    outer.append(fill);
    return outer;
  };

  // ---------- Alerts ----------
  // FIX-M3: a badge with the number of new alerts in the menu, an honest "No alerts" that says what CRQ watches, the
  // e-mail / Telegram hint only when this CRQ can send, and "Fix now" opening the matching Action Plan task.
  function emptyText(watch) {
    if (!watch.programs) return 'No alerts. Add your software in My Business so CRQ can watch it for attacks.';
    const names = watch.names.length ? ` (${watch.names.join(', ')}${watch.watched > watch.names.length ? '…' : ''})` : '';
    let text = `No alerts. CRQ checks every day for new attacks on ${watch.watched} of your ${watch.programs} program(s)${names}.`;
    if (watch.programs > watch.watched) {
      text += ` ${watch.programs - watch.watched} can't be checked automatically` +
        `${watch.not_watched.length ? ` (${watch.not_watched.join(', ')})` : ''}: keep them updated yourself.`;
    }
    return text;
  }

  function showBadge(count) {
    const badge = q('#nav-alert-badge');
    if (!badge) return;
    badge.hidden = !count;
    badge.textContent = count ? String(count) : '';
    badge.setAttribute('aria-label', `${count} new alert${count === 1 ? '' : 's'}`);
  }

  // BLANK-5: the Alerts & Reports screen is emptied for a redesign. Only the menu badge (new alerts) still updates.
  if (!q('#plain-alerts')) {
    const badgeOnly = async () => {
      try { const data = await (await fetch('/api/v2/alerts')).json(); if (data.alerts) showBadge(data.new || 0); } catch { /* offline: no badge */ }
    };
    document.addEventListener('DOMContentLoaded', badgeOnly);
    return;
  }

  let fixTarget = null;   // asset ids of the alert whose "Fix now" was clicked
  function showFixTask(tries = 0) {
    if (!fixTarget || location.hash !== '#actions') return;
    const card = [...document.querySelectorAll('#mod-actions .task-card[data-key]')]
      .find(item => fixTarget.some(id => item.dataset.key.startsWith(`update:${id}:`) || item.dataset.key.startsWith(`upgrade:${id}:`)));   // FIX-M2: out-of-support tasks are "upgrade:"
    if (!card) { if (tries < 25) setTimeout(() => showFixTask(tries + 1), 200); return; }
    fixTarget = null;
    card.scrollIntoView({ block: 'center' });
    card.classList.add('is-target');
    setTimeout(() => card.classList.remove('is-target'), 4000);
  }

  async function loadAlerts() {
    let data;
    try { data = await (await fetch('/api/v2/alerts')).json(); } catch { return; }
    if (!data.alerts) return;
    const list = q('#plain-alert-list');
    list.replaceChildren();
    showBadge(data.new || 0);
    q('#plain-alert-count').textContent = data.alerts.length ? `${data.alerts.length} alert${data.alerts.length === 1 ? '' : 's'}` : '';
    q('#plain-alert-channels').hidden = !(data.channels_ready && (data.channels_ready.email || data.channels_ready.telegram));
    if (!data.alerts.length) list.append(make('li', 'empty', emptyText(data.watching)));
    for (const alert of data.alerts) {
      const item = make('li', `alert-card is-${(alert.urgency || 'Urgent').toLowerCase()}`);
      const details = make('details');
      details.append(make('summary', '', 'Details for your IT person'),
                     make('p', 'hint', `Weakness ID: ${alert.cve_id}. Source: ${alert.source}.`));
      const body = make('div', 'alert-body');
      body.append(make('p', 'alert-text', alert.text), make('p', 'alert-todo', `What to do: ${alert.what_to_do}`),
                  make('p', 'hint', `Affects: ${alert.things.join(', ')} · ${alert.date}`), details);
      const fix = Object.assign(make('a', 'button button-primary', 'Fix now'), { href: '#actions' });
      fix.setAttribute('aria-label', `Fix now: ${alert.programs.join(', ') || 'see the Action Plan'}`);
      fix.addEventListener('click', () => { fixTarget = alert.asset_ids || []; setTimeout(showFixTask, 300); });
      item.append(make('span', `status ${alert.urgency === 'Soon' ? 'is-warn' : 'is-bad'}`, alert.urgency || 'Urgent'), body, fix);
      list.append(item);
    }
  }

  // ---------- FIX-M3: the three insurer questions ----------
  async function loadInsurer() {
    let data;
    try { data = await (await fetch('/api/v2/insurer')).json(); } catch { return; }
    if (!data.questions) return;
    const box = q('#insurer-fields');
    box.replaceChildren();
    for (const [key, question] of Object.entries(data.questions)) {
      const set = make('fieldset', 'insurer-question');
      set.append(make('legend', '', question));
      const row = make('div', 'choice-row');
      for (const [value, words] of [['yes', 'Yes'], ['no', 'No']]) {
        const label = make('label', 'choice');
        const input = Object.assign(document.createElement('input'), { type: 'radio', name: key, value });
        input.checked = data.answers[key] === (value === 'yes');
        label.append(input, ` ${words}`);
        row.append(label);
      }
      set.append(row);
      box.append(set);
    }
    q('#insurer-form').elements.incidents_note.value = data.answers.incidents_note || '';
  }

  async function saveInsurer(event) {
    event.preventDefault();
    const form = event.target;
    const message = q('#insurer-message');
    message.textContent = 'Saving…';
    const body = { incidents_note: form.elements.incidents_note.value };
    for (const key of ['remote_access', 'payment_checks', 'incidents']) {
      const picked = form.querySelector(`input[name="${key}"]:checked`);
      body[key] = picked ? picked.value === 'yes' : null;
    }
    const response = await fetch('/api/v2/insurer', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    let result = {};
    try { result = await response.json(); } catch { result = {}; }
    if (response.status === 403) result = { errors: ['Your role can only look. Ask an owner.'] };
    message.textContent = result.ok ? 'Saved ✓ The insurer / bank report now uses these answers.' : (result.errors || ['Could not save. Try again.']).join(' · ');
  }

  // ---------- Reports & Compliance ----------
  function renderChart(points) {
    const chart = q('#progress-chart');
    chart.replaceChildren();
    chart.hidden = !points.length;
    const shown = points.slice(-6);
    const most = Math.max(...shown.map(p => p.expected_loss), 1);
    chart.setAttribute('aria-label', `Expected loss of your last ${shown.length} saved check(s): ${shown.map(p => `${p.date} ${rupees(p.expected_loss)}`).join(', ')}`);
    for (const point of shown) {
      const column = make('div', 'column');
      const fill = make('div', 'column-bar');
      fill.style.height = `${Math.max(3, Math.round(100 * point.expected_loss / most))}%`;
      column.append(make('span', 'column-value', rupees(point.expected_loss)), fill, make('span', 'column-label', point.date.slice(5)));
      chart.append(column);
    }
  }

  function renderProgress(points) {
    renderChart(points);
    const rows = q('#progress-rows');
    rows.replaceChildren();
    if (!points.length) {
      const row = make('tr');
      const cell = make('td', 'empty', 'No saved checks yet → click "Save today\'s check" above, then again next month to see your progress.');
      cell.colSpan = 3;
      row.append(cell);
      rows.append(row);
      return;
    }
    const most = Math.max(...points.map(p => p.expected_loss), 1);
    for (const point of [...points].reverse()) {
      const row = make('tr');
      const loss = make('td');
      loss.append(meter(point.expected_loss, most, `Expected loss ${rupees(point.expected_loss)}`), ' ', rupees(point.expected_loss));
      let change = '–';
      if (point.change !== null) change = point.change > 0 ? `up ${rupees(point.change)}` : point.change < 0 ? `down ${rupees(-point.change)}` : 'no change';
      row.append(make('td', '', point.date), loss, make('td', '', change));
      rows.append(row);
    }
  }

  function renderCompliance(data) {
    const list = q('#compliance-list');
    list.replaceChildren();
    for (const framework of data.frameworks) {
      const item = make('li');
      item.dataset.key = framework.key;
      const head = make('div', 'compliance-head');
      head.append(make('strong', '', framework.name), bar(framework.percent, `${framework.name}: ${framework.percent}% ready`),
                  make('span', 'compliance-percent', `${framework.percent}% · ${framework.words}`));
      const more = make('details');
      more.append(make('summary', '', framework.missing.length ? `What is missing (${framework.missing.length})` : 'All listed items done'));
      const missing = make('ul');
      for (const text of framework.missing) missing.append(make('li', '', text));
      for (const text of framework.met) missing.append(make('li', 'task-done', `✓ ${text}`));
      more.append(missing);
      item.append(head, make('p', 'hint', framework.what), more);
      list.append(item);
    }
    q('#compliance-disclaimer').textContent = data.disclaimer;
  }

  let reportsRun = 0;   // only the newest answer is drawn (quick changes can answer out of order)
  async function loadReports() {
    const run = ++reportsRun;
    let data;
    try { data = await (await fetch('/api/v2/reports')).json(); } catch { return; }
    if (run !== reportsRun) return;
    renderProgress(data.progress);
    renderCompliance(data.compliance);
  }

  document.addEventListener('DOMContentLoaded', () => {
    q('#progress-save').addEventListener('click', async () => {
      const message = q('#progress-message');
      message.textContent = 'Saving…';
      q('#progress-save').disabled = true;
      const response = await fetch('/api/assessments', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      let result = {};
      try { result = await response.json(); } catch { result = {}; }
      q('#progress-save').disabled = false;
      message.textContent = result.ok ? "Today's check is saved ✓" : 'Could not save (your role may only look).';
      if (result.ok) document.dispatchEvent(new CustomEvent('crq:assessment-saved', { detail: result }));
    });
    loadAlerts();
    loadReports();
    loadInsurer();
    q('#insurer-form').addEventListener('submit', saveInsurer);
  });
  window.addEventListener('hashchange', () => { if (location.hash === '#actions') showFixTask(); });
  for (const name of ['crq:assessment-saved', 'crq:inventory-changed']) document.addEventListener(name, loadReports);
  window.addEventListener('hashchange', () => { if (['#alerts', '#reports', '#insurer-questions'].includes(location.hash)) { loadAlerts(); loadReports(); loadInsurer(); } });   // UI-W1: one module
})();
