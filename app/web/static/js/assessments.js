// Assessment history (S4-T4): frozen snapshots, newest first. Saving one never changes an older one.
// Plain JavaScript; server text goes in with textContent (never as HTML).
'use strict';

(() => {
  const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  async function check(id, cell) {
    cell.textContent = 'checking…';
    const result = await (await fetch(`/api/assessments/${id}/verify`)).json();
    cell.textContent = result.reproducible ? 'same numbers ✓' : (result.same_model_version ? 'different!' : 'made by an older model');
  }

  function render(list) {
    const body = q('#assessment-rows');
    body.replaceChildren();
    if (!list.length) {
      const row = make('tr');
      const cell = make('td', 'empty', 'No snapshots yet → click "Save a snapshot now" above to start your risk history.');
      cell.colSpan = 7;
      row.append(cell);
      body.append(row);
    }
    for (const item of list) {
      const row = make('tr');
      row.dataset.id = item.id;
      const result = make('td', 'hint');
      const button = make('button', 'button button-small', 'Re-check');
      button.type = 'button';
      button.addEventListener('click', () => check(item.id, result));
      const actions = make('td');
      const tornado = make('button', 'button button-small', 'Tornado');
      tornado.type = 'button';
      tornado.addEventListener('click', () => document.dispatchEvent(new CustomEvent('crq:show-tornado', { detail: item })));
      actions.append(button, document.createTextNode(' '), tornado);
      const fingerprint = make('td', '', '');
      fingerprint.append(make('code', '', item.input_hash.slice(0, 12)));
      fingerprint.title = `${item.input_hash} · seed ${item.seed} · ${item.iterations.toLocaleString('en-IN')} years · ${item.model_version}`;
      const explain = (node, field) => (window.crqExplain ? window.crqExplain(node, `snapshot|${item.id}|${field}`) : node);
      row.append(make('td', '', `#${item.id} · ${new Date(item.created_at).toLocaleString()}`),
                 explain(make('td', 'num', (window.crqInrWithError || inr.format)(item.total.ale, item.total.ale_error)), 'total'),
                 explain(make('td', 'num', inr.format(item.cve.ale)), 'cve'),
                 explain(make('td', 'num', inr.format(item.scenarios_total.ale)), 'other'), fingerprint, actions, result);
      body.append(row);
    }
  }

  function fillCompare(list) {
    const form = q('#compare-form');
    for (const [name, pick] of [['old', 1], ['new', 0]]) {
      const select = form.elements[name];
      select.replaceChildren(...list.map(item => {
        const option = make('option', '', `#${item.id} · ${new Date(item.created_at).toLocaleDateString()}`);
        option.value = item.id;
        return option;
      }));
      if (list[pick]) select.value = list[pick].id;   // default: the newest snapshot vs the one before it
    }
    form.hidden = list.length < 2;
  }

  function showCompare(result) {
    const signed = value => `${value > 0 ? '+' : ''}${inr.format(value)}`;
    q('#compare-result').hidden = false;
    q('#compare-headline').textContent = result.headline;
    q('#compare-split').textContent = `Software weaknesses (CVE): ${signed(result.cve.change)} · other risks: ${signed(result.other.change)}`;
    const body = q('#compare-rows');
    body.replaceChildren();
    for (const row of result.assets) {
      const tr = make('tr');
      const change = make('td', `num ${row.change > 0 ? 'is-up' : row.change < 0 ? 'is-down' : ''}`, signed(row.change));
      tr.append(make('td', '', row.status === 'in both' ? row.name : `${row.name} (${row.status})`),
        make('td', 'num', inr.format(row.before)), make('td', 'num', inr.format(row.after)), change,
        make('td', 'hint', row.reasons.join(' · ')));
      body.append(tr);
    }
    q('#compare-notes').replaceChildren(...result.notes.map(note => make('li', '', note)));
  }

  async function load() {
    try {
      const list = (await (await fetch('/api/assessments')).json()).assessments;
      render(list);
      fillCompare(list);
    } catch (error) { /* the rest of the page still works */ }
  }

  document.addEventListener('DOMContentLoaded', () => {
    load();
    q('#compare-form').addEventListener('submit', async event => {
      event.preventDefault();
      const form = event.target;
      const response = await fetch(`/api/assessments/compare?old=${form.elements.old.value}&new=${form.elements.new.value}`);
      if (response.ok) showCompare(await response.json());
    });
    q('#save-assessment').addEventListener('click', async () => {
      const message = q('#assessment-message');
      message.textContent = 'Saving…';
      const response = await fetch('/api/assessments', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      const result = await response.json();
      message.textContent = result.ok ? `Saved snapshot #${result.id}. Older snapshots are never changed.` : result.errors.join(' · ');
      document.dispatchEvent(new CustomEvent('crq:assessment-saved', { detail: result }));
      load();
    });
  });
})();
