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
  async function loadAlerts() {
    let data;
    try { data = await (await fetch('/api/v2/alerts')).json(); } catch { return; }
    const list = q('#plain-alert-list');
    list.replaceChildren();
    q('#plain-alert-count').textContent = data.alerts.length ? `${data.alerts.length} alert(s)` : '';
    if (!data.alerts.length) list.append(make('li', 'empty', 'No alerts. Good news: attackers have not started using a new weakness in your software. CRQ checks every day.'));
    for (const alert of data.alerts) {
      const item = make('li', `alert-card is-${(alert.urgency || 'Urgent').toLowerCase()}`);
      const details = make('details');
      details.append(make('summary', '', 'Details'),
                     make('p', 'hint', `Weakness ID (for your IT person): ${alert.cve_id}. Source: ${alert.source}.`),
                     make('p', 'hint', alert.messages_sent ? `Sent to you ${alert.messages_sent} time(s).` : 'Not sent to e-mail or Telegram (set one up below).'));
      const body = make('div', 'alert-body');
      body.append(make('p', 'alert-text', alert.text), make('p', 'alert-todo', `What to do: ${alert.what_to_do}`),
                  make('p', 'hint', `Affects: ${alert.things.join(', ')} · ${alert.date}`), details);
      const fix = Object.assign(make('a', 'button button-primary', 'Fix now'), { href: '#actions' });
      fix.setAttribute('aria-label', `Fix now: ${alert.programs.join(', ') || 'see the Action Plan'}`);
      item.append(make('span', `status ${alert.urgency === 'Soon' ? 'is-warn' : 'is-bad'}`, alert.urgency || 'Urgent'), body, fix);
      list.append(item);
    }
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
      const response = await fetch('/api/assessments', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      let result = {};
      try { result = await response.json(); } catch { result = {}; }
      message.textContent = result.ok ? "Today's check is saved." : 'Could not save (your role may only look).';
      if (result.ok) document.dispatchEvent(new CustomEvent('crq:assessment-saved', { detail: result }));
    });
    loadAlerts();
    loadReports();
  });
  for (const name of ['crq:assessment-saved', 'crq:inventory-changed']) document.addEventListener(name, loadReports);
  window.addEventListener('hashchange', () => { if (['#alerts', '#reports'].includes(location.hash)) { loadAlerts(); loadReports(); } });   // UI-W1: one module
})();
