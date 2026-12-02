// Audit log (S7-T8): who changed what, and when. Read only: the log can only grow.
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

  function summary(detail) {
    if (detail.changed) {
      return Object.entries(detail.changed).map(([field, [before, after]]) => `${field}: ${JSON.stringify(before)} → ${JSON.stringify(after)}`).join(' · ');
    }
    const text = JSON.stringify(detail);
    return text === '{}' ? '' : (text.length > 160 ? `${text.slice(0, 160)}…` : text);
  }

  async function load() {
    try {
      const data = await (await fetch('/api/audit?limit=50')).json();
      const body = q('#audit-rows');
      body.replaceChildren();
      for (const entry of data.entries) {
        const row = make('tr');
        row.append(make('td', '', new Date(entry.at).toLocaleString()), make('td', '', entry.user), make('td', '', entry.action),
          make('td', '', entry.target), make('td', 'hint', summary(entry.detail)));
        body.append(row);
      }
      if (!data.entries.length) {
        const row = make('tr');
        const cell = make('td', 'empty', 'Nothing recorded yet. Changes you make (for example adding an asset) will appear here.');
        cell.colSpan = 5;
        row.append(cell);
        body.append(row);
      }
    } catch (error) { /* the rest of the page still works */ }
  }

  document.addEventListener('DOMContentLoaded', () => {
    load();
    q('#audit-refresh').addEventListener('click', load);
    for (const name of ['crq:inventory-changed', 'crq:assessment-saved']) document.addEventListener(name, load);
  });
})();
