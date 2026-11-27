// Non-CVE scenarios (S4-T2): phishing, ransomware … shown apart from CVE risk, defaults labelled,
// every value editable. Plain JavaScript; all server text goes in with textContent (never as HTML).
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
  let editing = null;

  function sourceBadge(item) {
    const mine = Object.values(item.inputs).some(input => !input.is_default);
    const badge = make('span', `label ${mine ? 'is-mine' : 'is-default'}`, mine ? 'Your values' : 'Default');
    badge.title = mine ? 'You changed at least one value' : item.inputs.lambda.source;
    return badge;
  }

  function editRow(item) {
    const row = make('tr', 'scenario-edit');
    const cell = make('td');
    cell.colSpan = 7;
    const form = make('form', 'form-grid');
    const fields = [['lambda', 'Times per year (λ)'], ['loss_low', 'Low ₹'], ['loss_likely', 'Likely ₹'], ['loss_high', 'High ₹']];
    for (const [field, text] of fields) {
      const label = make('label', '', text + ' ');
      const input = make('input');
      input.name = field;
      input.inputMode = 'decimal';
      input.value = item.inputs[field].value;
      label.append(input);
      form.append(label);
    }
    const message = make('div', 'import-result');
    const actions = make('div', 'form-actions');
    const save = make('button', 'button button-primary', 'Save');
    save.type = 'submit';
    const reset = make('button', 'button', 'Back to defaults');
    reset.type = 'button';
    const cancel = make('button', 'button', 'Cancel');
    cancel.type = 'button';
    actions.append(save, reset, cancel);
    form.append(actions, message);
    const send = async (method, body) => {
      const response = await fetch(`/api/risk/scenarios/${item.key}`, { method, headers: { 'Content-Type': 'application/json' },
                                                                       body: body ? JSON.stringify(body) : undefined });
      const result = await response.json();
      if (!result.ok) { message.textContent = result.errors.join(' · '); return; }
      editing = null;
      document.dispatchEvent(new Event('crq:inventory-changed'));   // reload the dashboard numbers
    };
    form.addEventListener('submit', event => {
      event.preventDefault();
      const body = {};
      for (const [field] of fields) body[field] = Number(String(form.elements[field].value).replace(/,/g, ''));
      send('PUT', body);
    });
    reset.addEventListener('click', () => send('DELETE'));
    cancel.addEventListener('click', () => { editing = null; render(window.crqLatest); });
    cell.append(form);
    row.append(cell);
    return row;
  }

  function render(data) {
    if (!data || !data.scenarios) return;
    const s = data.scenarios;
    const withError = window.crqInrWithError || ((value) => inr.format(value));
    q('#scenario-total').textContent = `${withError(s.total.ale, s.total.ale_error)} expected per year · bad year ${inr.format(s.total.p95)}`;
    if (window.crqExplain) window.crqExplain(q('#scenario-total'), 'scenarios|total|ale');
    const body = q('#scenario-rows');
    body.replaceChildren();
    for (const item of s.items) {
      const row = make('tr');
      row.dataset.key = item.key;
      const name = make('td');
      name.append(make('div', 'asset-name', item.name), make('div', 'asset-type', item.what));
      if (item.controls.length) name.append(make('div', 'asset-meta', item.controls.map(c => c.text).join(' · ')));
      const loss = item.inputs;
      const edit = make('button', 'button button-small', 'Edit');
      edit.type = 'button';
      edit.addEventListener('click', () => { editing = item.key; render(data); });
      const editCell = make('td');
      editCell.append(edit);
      const source = make('td');
      source.append(sourceBadge(item));
      const explain = (node, field) => (window.crqExplain ? window.crqExplain(node, `scenario|${item.key}|${field}`) : node);
      row.append(name, make('td', 'num', item.lambda.toString()),
                 explain(make('td', 'num', `${inr.format(loss.loss_low.value)} · ${inr.format(loss.loss_likely.value)} · ${inr.format(loss.loss_high.value)}`), 'loss'),
                 explain(make('td', 'num', withError(item.ale, item.ale_error)), 'ale'), explain(make('td', 'num', inr.format(item.p95)), 'p95'), source, editCell);
      body.append(row);
      if (editing === item.key) body.append(editRow(item));
    }
    q('#scenario-source').textContent = `Defaults: ${s.default_source}`;
  }

  document.addEventListener('crq:dashboard', event => { window.crqLatest = event.detail; render(event.detail); });
})();
