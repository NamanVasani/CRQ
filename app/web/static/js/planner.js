// Budget planner (S7-T3): fix options, a budget, and the best set with "₹ spent → ₹ risk reduced".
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
  let options = [];

  function describe(option) {
    const parts = option.fixes.map(fix => `${fix.cve_id} on ${fix.asset_id}`);
    return parts.concat(option.controls.map(control => `control: ${control.replace('_', ' ')}`)).join(' · ');
  }

  function renderOptions() {
    const body = q('#plan-options');
    body.replaceChildren();
    if (!options.length) {
      const row = make('tr');
      const cell = make('td', 'empty', 'No fix options yet → type a fix and its cost below, then click "+ Add fix option".');
      cell.colSpan = 4;
      row.append(cell);
      body.append(row);
    }
    options.forEach((option, index) => {
      const row = make('tr');
      const remove = make('button', 'button button-small button-danger', 'Remove');
      remove.type = 'button';
      remove.addEventListener('click', () => save(options.filter((_, i) => i !== index)));
      const actions = make('td');
      actions.append(remove);
      row.append(make('td', '', option.name), make('td', 'num', inr.format(option.cost_inr)), make('td', 'hint', describe(option)), actions);
      body.append(row);
    });
  }

  function checkbox(box, value, label) {
    const wrap = make('label', 'check');
    const input = make('input');
    input.type = 'checkbox';
    input.value = value;
    wrap.append(input, document.createTextNode(` ${label}`));
    box.append(wrap);
  }

  async function load() {
    try {
      const data = await (await fetch('/api/planner/options')).json();
      options = data.options;
      renderOptions();
      const cves = q('#plan-cve-choices');
      cves.replaceChildren();
      for (const choice of data.choices.cves) {
        checkbox(cves, `${choice.asset_id}|${choice.cve_id}`, `${choice.cve_id} on ${choice.asset_name} (${choice.label.replace('_', ' ')})`);
      }
      const controls = q('#plan-control-choices');
      controls.replaceChildren();
      for (const choice of data.choices.controls) checkbox(controls, choice.key, choice.question);
    } catch (error) { /* the rest of the page still works */ }
  }

  async function save(list) {
    const response = await fetch('/api/planner/options', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(list) });
    const result = await response.json();
    q('#plan-message').textContent = result.ok ? 'Fix options saved.' : (result.errors || [result.detail || result.error]).join(' · ');
    if (result.ok) { options = result.options; renderOptions(); }
    return result.ok;
  }

  function showPlan(plan) {
    q('#plan-result').hidden = false;
    q('#plan-headline').textContent = plan.headline;
    q('#plan-numbers').textContent = `Expected loss per year: ${inr.format(plan.before.ale)} now → ${inr.format(plan.after.ale)} after the plan `
      + `(bad year P95: ${inr.format(plan.before.p95)} → ${inr.format(plan.after.p95)}). Budget ${inr.format(plan.budget_inr)}, spent ${inr.format(plan.spent_inr)}.`;
    const chosen = q('#plan-chosen');
    chosen.replaceChildren();
    for (const option of plan.chosen) {
      const payback = option.payback_years ? `, pays back in ${option.payback_years} years` : '';
      chosen.append(make('li', '', `${option.name}: costs ${inr.format(option.cost_inr)}, saves ${inr.format(option.reduction_alone)} a year on its own${payback}`));
    }
    if (!plan.chosen.length) chosen.append(make('li', 'hint', 'Nothing chosen.'));
    const assets = q('#plan-assets');
    assets.replaceChildren();
    for (const row of plan.per_asset.filter(item => item.change !== 0)) {
      const tr = make('tr');
      tr.append(make('td', '', row.name), make('td', 'num', inr.format(row.before)), make('td', 'num', inr.format(row.after)),
        make('td', 'num', inr.format(row.change)));
      assets.append(tr);
    }
    const notes = q('#plan-assumptions');
    notes.replaceChildren(...plan.assumptions.map(text => make('li', '', text)));
  }

  document.addEventListener('DOMContentLoaded', () => {
    load();
    document.addEventListener('crq:inventory-changed', load);
    q('#plan-option-form').addEventListener('submit', async event => {
      event.preventDefault();
      const form = event.target;
      const fixes = [...q('#plan-cve-choices').querySelectorAll('input:checked')].map(input => {
        const [assetId, cveId] = input.value.split('|');
        return { asset_id: assetId, cve_id: cveId };
      });
      const controls = [...q('#plan-control-choices').querySelectorAll('input:checked')].map(input => input.value);
      if (await save([...options, { name: form.name.value, cost_inr: form.cost_inr.value, fixes, controls }])) {
        form.reset();
      }
    });
    q('#plan-form').addEventListener('submit', async event => {
      event.preventDefault();
      q('#plan-message').textContent = 'Planning…';
      const result = await (await fetch(`/api/planner/plan?budget=${encodeURIComponent(event.target.budget.value)}`)).json();
      q('#plan-message').textContent = result.ok ? '' : (result.errors || [result.detail]).join(' · ');
      if (result.ok) showPlan(result);
      q('#plan-report').href = `/report?budget=${encodeURIComponent(event.target.budget.value)}`;
    });
  });
})();
