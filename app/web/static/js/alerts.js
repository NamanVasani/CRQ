// Exploit alerts (S8-T1): newly KEV-listed weaknesses that match this organisation's findings.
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

  async function load() {
    try {
      const data = await (await fetch('/api/alerts?limit=50')).json();
      const body = q('#kev-alert-rows');
      body.replaceChildren();
      for (const alert of data.alerts) {
        const row = make('tr');
        const assets = make('td');
        for (const asset of alert.assets) {
          const line = make('div', '', `${asset.name}${asset.software.length ? ` (${asset.software.join(', ')})` : ''}: ${asset.label_text}`);
          assets.append(line);
        }
        row.append(make('td', '', new Date(alert.created_at).toLocaleString()), make('td', '', alert.cve_id), assets,
          make('td', '', alert.date_added || 'not given'));
        body.append(row);
      }
      q('#kev-alert-count').textContent = data.alerts.length ? `${data.alerts.length} alert${data.alerts.length === 1 ? '' : 's'}` : 'New attacks on your software';
      if (!data.alerts.length) {
        const row = make('tr');
        const cell = make('td', 'empty', 'No alerts yet. CRQ checks once a day.');
        cell.colSpan = 4;
        row.append(cell);
        body.append(row);
      }
    } catch (error) { /* the rest of the page still works */ }
  }

  document.addEventListener('DOMContentLoaded', load);
})();
