// CRQ inventory (S2). Plain JavaScript; all server text is inserted with textContent (never as HTML).
'use strict';

function invEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function showImportResult(result) {
  const box = document.querySelector('#import-result');
  box.replaceChildren();
  const summary = result.ok
    ? `Imported ${result.imported_assets} asset(s) and ${result.imported_software} software item(s).`
    : `Nothing was saved: ${result.errors.length} error(s). Fix them and upload again.`;
  box.append(invEl('p', result.ok ? 'import-ok' : 'import-bad', summary));
  const list = invEl('ul', 'import-messages');
  for (const [kind, items] of [['ERROR', result.errors], ['WARNING', result.warnings]]) {
    for (const item of items || []) {
      const where = item.row ? `row ${item.row}: ` : '';
      list.append(invEl('li', kind === 'ERROR' ? 'is-error' : 'is-warning', `${kind}  ${where}${item.message}`));
    }
  }
  if (list.childElementCount) box.append(list);
}

async function uploadCsv(event) {
  event.preventDefault();
  const file = document.querySelector('#import-file').files[0];
  if (!file) return;
  const response = await fetch(`/api/inventory/import?filename=${encodeURIComponent(file.name)}`, {
    method: 'POST', headers: { 'Content-Type': 'text/csv' }, body: file,
  });
  showImportResult(await response.json());
  if (response.ok) document.dispatchEvent(new Event('crq:inventory-changed'));
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelector('#import-form').addEventListener('submit', uploadCsv);
});

// ---------- inventory screens (S2-T3) ----------
const rupee = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
let editingId = null;

function lossText(asset) {
  if (asset.loss_likely_inr === null || asset.loss_likely_inr === undefined) return 'no estimate yet';
  return `₹${rupee.format(asset.loss_low_inr)} · ₹${rupee.format(asset.loss_likely_inr)} · ₹${rupee.format(asset.loss_high_inr)}`;
}

function softwareText(item) {
  return [item.vendor, item.product, item.version || '(version unknown)'].filter(Boolean).join(' ');
}

async function loadInventory() {
  const response = await fetch('/api/inventory');
  const data = await response.json();
  const body = document.querySelector('#inventory-rows');
  body.replaceChildren();
  for (const asset of data.assets) {
    const row = invEl('tr');
    row.dataset.assetId = asset.id;
    const name = invEl('td');
    name.append(invEl('div', 'asset-name', asset.name),
      invEl('div', 'asset-meta', `${asset.asset_type} · ${asset.criticality_tier} · ${asset.internet_facing ? 'internet-facing' : 'internal'}${asset.owner ? ` · owner ${asset.owner}` : ''}`));
    const software = invEl('td');
    if (asset.software.length) asset.software.forEach(item => software.append(invEl('div', 'asset-meta', softwareText(item))));
    else software.append(invEl('span', 'none', 'None listed'));
    const actions = invEl('td', 'inv-actions');
    const edit = invEl('button', 'button button-small', 'Edit');
    edit.type = 'button';
    edit.addEventListener('click', () => openForm(asset));
    const remove = invEl('button', 'button button-small button-danger', 'Delete');
    remove.type = 'button';
    remove.addEventListener('click', () => deleteAsset(asset));
    actions.append(edit, remove);
    row.append(name, software, invEl('td', 'num', lossText(asset)), invEl('td', `source is-${asset.source}`, asset.source), actions);
    body.append(row);
  }
  if (!data.assets.length) {
    const row = invEl('tr');
    const cell = invEl('td', 'none', 'No assets yet. Add one, import a CSV, or answer the questionnaire.');
    cell.colSpan = 5;
    row.append(cell);
    body.append(row);
  }
}

function softwareRow(item = {}) {
  const row = invEl('div', 'software-row');
  for (const [field, label] of [['vendor', 'Vendor'], ['product', 'Product'], ['version', 'Version']]) {
    const input = invEl('input');
    input.name = field;
    input.placeholder = label;
    input.setAttribute('aria-label', label);
    input.maxLength = 200;
    input.value = item[field] || '';
    row.append(input);
  }
  const remove = invEl('button', 'button button-small', '×');
  remove.type = 'button';
  remove.setAttribute('aria-label', 'Remove this software');
  remove.addEventListener('click', () => row.remove());
  row.append(remove);
  return row;
}

function openForm(asset = null) {
  const form = document.querySelector('#asset-form');
  form.reset();
  editingId = asset ? asset.id : null;
  document.querySelector('#asset-form-title').textContent = asset ? `Edit ${asset.name}` : 'Add asset';
  document.querySelector('#asset-form-messages').replaceChildren();
  const rows = document.querySelector('#software-rows');
  rows.replaceChildren();
  if (asset) {
    for (const field of ['name', 'asset_type', 'criticality_tier', 'owner']) form.elements[field].value = asset[field] || '';
    form.elements.internet_facing.checked = asset.internet_facing;
    for (const field of ['loss_low_inr', 'loss_likely_inr', 'loss_high_inr']) {
      form.elements[field].value = asset[field] === null ? '' : rupee.format(asset[field]);
    }
    asset.software.forEach(item => rows.append(softwareRow(item)));
  }
  if (!rows.childElementCount) rows.append(softwareRow());
  form.hidden = false;
  form.elements.name.focus();
}

function formData() {
  const form = document.querySelector('#asset-form');
  const data = {};
  for (const field of ['name', 'asset_type', 'criticality_tier', 'owner', 'loss_low_inr', 'loss_likely_inr', 'loss_high_inr']) {
    data[field] = form.elements[field].value;
  }
  data.internet_facing = form.elements.internet_facing.checked;
  data.software = [...document.querySelectorAll('#software-rows .software-row')].map(row => ({
    vendor: row.querySelector('[name=vendor]').value,
    product: row.querySelector('[name=product]').value,
    version: row.querySelector('[name=version]').value,
  })).filter(item => item.vendor || item.product || item.version);
  return data;
}

function showFormMessages(errors, warnings) {
  const box = document.querySelector('#asset-form-messages');
  box.replaceChildren();
  const list = invEl('ul', 'import-messages');
  errors.forEach(message => list.append(invEl('li', 'is-error', `ERROR  ${message}`)));
  warnings.forEach(message => list.append(invEl('li', 'is-warning', `WARNING  ${message}`)));
  if (list.childElementCount) box.append(list);
}

async function saveAsset(event) {
  event.preventDefault();
  const response = await fetch(editingId ? `/api/inventory/assets/${encodeURIComponent(editingId)}` : '/api/inventory/assets', {
    method: editingId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(formData()),
  });
  const result = await response.json();
  if (!result.ok) {
    showFormMessages(result.errors || [], result.warnings || []);
    return;
  }
  document.querySelector('#asset-form').hidden = true;
  inventoryChanged();
  if (result.warnings.length) {
    const box = document.querySelector('#import-result');
    box.replaceChildren(invEl('p', 'import-ok', `Saved ${result.asset.name}.`));
    const list = invEl('ul', 'import-messages');
    result.warnings.forEach(message => list.append(invEl('li', 'is-warning', `WARNING  ${message}`)));
    box.append(list);
  }
}

async function deleteAsset(asset) {
  if (!confirm(`Delete "${asset.name}" from the inventory?`)) return;
  const response = await fetch(`/api/inventory/assets/${encodeURIComponent(asset.id)}`, { method: 'DELETE' });
  if (response.ok) inventoryChanged();
}

function inventoryChanged() {
  document.dispatchEvent(new Event('crq:inventory-changed'));
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelector('#add-asset').addEventListener('click', () => openForm());
  document.querySelector('#add-software').addEventListener('click', () => document.querySelector('#software-rows').append(softwareRow()));
  document.querySelector('#cancel-asset').addEventListener('click', () => { document.querySelector('#asset-form').hidden = true; });
  document.querySelector('#asset-form').addEventListener('submit', saveAsset);
  document.addEventListener('crq:inventory-changed', loadInventory);
  loadInventory();
});

// ---------- guided questionnaire (S2-T4) ----------
async function loadQuestions() {
  const data = await (await fetch('/api/inventory/questionnaire')).json();
  const box = document.querySelector('#questions');
  box.replaceChildren();
  for (const question of data.questions) {
    const label = invEl('label', 'question');
    label.append(invEl('span', 'question-text', question.question));
    const select = invEl('select');
    select.name = question.id;
    for (const answer of question.answers) {
      const option = invEl('option', '', answer.label);
      option.value = answer.value;
      select.append(option);
    }
    label.append(select);
    box.append(label);
  }
}

async function sendAnswers(event) {
  event.preventDefault();
  const answers = {};
  document.querySelectorAll('#questions select').forEach(select => { answers[select.name] = select.value; });
  const response = await fetch('/api/inventory/questionnaire', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(answers),
  });
  const result = await response.json();
  const box = document.querySelector('#questionnaire-result');
  box.replaceChildren(invEl('p', result.ok ? 'import-ok' : 'import-bad', result.ok
    ? (result.created.length ? `Added ${result.created.length} self-reported asset(s): ${result.created.join(', ')}.` : 'Nothing to add.')
    : `Nothing was saved: ${result.errors.length} problem(s).`));
  const list = invEl('ul', 'import-messages');
  (result.errors || []).forEach(message => list.append(invEl('li', 'is-error', `ERROR  ${message}`)));
  (result.warnings || []).forEach(message => list.append(invEl('li', 'is-warning', `WARNING  ${message}`)));
  if (list.childElementCount) box.append(list);
  if (result.created && result.created.length) inventoryChanged();
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelector('#questionnaire-form').addEventListener('submit', sendAnswers);
  loadQuestions();
});

// ---------- data-quality panel (S2-T5) ----------
async function loadQuality() {
  const q = await (await fetch('/api/inventory/quality')).json();
  document.querySelector('#quality-coverage').textContent = `Coverage ${q.coverage_percent}%`;
  const parts = [
    `${q.complete_assets} of ${q.assets} assets complete`,
    `${q.software_without_version} software item(s) without a version`,
    `${q.assets_without_loss_estimate} asset(s) without a loss estimate`,
  ];
  if (q.assets_without_software) parts.push(`${q.assets_without_software} asset(s) with no software listed`);
  parts.push(`${q.self_reported_assets} self-reported`);
  document.querySelector('#quality-summary').textContent = parts.join(' · ');
  const fill = document.querySelector('#quality-fill');
  fill.style.width = `${q.coverage_percent}%`;
  fill.className = q.coverage_percent >= 90 ? 'is-good' : q.coverage_percent >= 60 ? 'is-fair' : 'is-poor';
  const list = document.querySelector('#quality-todo');
  list.replaceChildren();
  for (const item of q.todo) list.append(invEl('li', '', `${item.asset_name}: add ${item.needs.join(', ')}`));
  if (q.todo_total > q.todo.length) list.append(invEl('li', 'none', `… and ${q.todo_total - q.todo.length} more`));
  document.querySelector('#quality-todo-box').hidden = q.todo_total === 0;
}

document.addEventListener('DOMContentLoaded', () => {
  document.addEventListener('crq:inventory-changed', loadQuality);
  loadQuality();
});
