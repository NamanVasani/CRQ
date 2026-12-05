// MB-1 / WF-1: the My Business screen (wireframe "Web app · My Business", with the Threat check folded into each
// row's Details). The systems table (name, type, version, on the internet, importance, check result, Details /
// Edit / Delete), "Add a system" (Company -> Software -> Version from the offline catalog, or typed; importance;
// internet; optional cost of a bad week), "Answer simple questions" and "Upload a CSV" (upload.js runs the import).
// Plain JavaScript; every text from the server goes in with textContent (never as HTML).
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const OTHER = 'Other / not in list';
  const UNKNOWN_VERSION = "I don't know";
  const TIERS = [['critical', 'Critical'], ['high', 'High'], ['medium', 'Medium'], ['low', 'Low']];
  const TIER_WORDS = Object.fromEntries(TIERS);
  const SIZE_BY_TIER = { critical: 'large', high: 'medium', medium: 'small', low: 'small' };
  const TYPE_BY_CATEGORY = {
    os: 'Office PC / laptops', 'server-os': 'Server', office: 'Office PC / laptops', email: 'Email', accounting: 'Accounting / billing',
    web: 'Website / web app', server: 'Server', database: 'Database', remote: 'Remote access', network: 'Network (router / firewall / Wi-Fi)',
    storage: 'Storage / backup (NAS)', security: 'Office PC / laptops', payments: 'Payments', browser: 'Office PC / laptops',
    mobile: 'Phone / tablet', cloud: 'Cloud service', clinic: 'Other', tools: 'Other',
  };
  const ONLINE = new Set(['web', 'remote', 'payments', 'cloud', 'email']);
  const same = (a, b) => (a || '').trim().toLowerCase() === (b || '').trim().toLowerCase();

  let catalog = [];
  let sizes = [];
  let wizard = null;
  let assets = [];
  let editing = null;

  // every call gives up after 20 seconds with a clear message, so nothing hangs
  async function call(url, options = {}) {
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), 20000);
    try {
      const response = await fetch(url, { ...options, signal: stop.signal });
      let data = {};
      try { data = await response.json(); } catch { data = {}; }
      if (response.status === 403) return { ok: false, errors: ['Your role can only look, not change things. Ask an owner.'] };
      if (!response.ok && data.ok === undefined) data = { ok: false, errors: ['CRQ could not do that. Please try again.'] };
      if (response.ok && data.ok === undefined) data.ok = true;
      return data;
    } catch {
      return { ok: false, errors: ['Could not reach CRQ. Check your internet connection and try again.'] };
    } finally { clearTimeout(timer); }
  }
  const sendJson = (url, method, body) => call(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const errorText = result => {
    const first = (result.errors || [])[0];
    const text = typeof first === 'string' ? first : (first && (first.text || first.message)) || 'Could not save. Please try again.';
    return text.replace(/^an asset named "?(.*?)"? already exists$/, 'You already have a system called $1.');
  };
  function setMessage(box, kind, text) {
    box.className = `msg ${kind}`.trim();
    box.textContent = text || '';
  }
  const changed = () => document.dispatchEvent(new Event('crq:inventory-changed'));

  function softwareName(software) {
    const vendor = (software.vendor || '').trim();
    const product = software.product || '';
    return vendor && !product.toLowerCase().startsWith(vendor.toLowerCase()) ? `${vendor} ${product}` : product;
  }

  // ---------- threat status in a few words (from the Threat check data: NVD, EPSS, CISA KEV, end-of-life) ----------
  function threatOf(check) {
    if (!check) return ['is-muted', 'Not checked yet'];
    if (check.kev) return ['is-bad', 'Actively attacked'];
    switch (check.status) {
      case 'problems': return ['is-bad', 'Update available'];
      case 'out_of_support': return ['is-bad', 'Out of support'];
      case 'checked_ok': case 'managed': return ['is-good', 'OK'];
      case 'version_needed': return ['is-warn', 'Version needed'];
      case 'no_software': return ['is-warn', 'Add software'];
      case 'cant_check': return ['is-muted', "Can't check"];
      case 'checking': return ['is-muted', 'Checking…'];
      default: return ['is-muted', 'Not checked yet'];
    }
  }

  // the Threat check, folded into the list: what NVD, EPSS, CISA KEV and end-of-life data say, and what to do
  function threatLines(asset) {
    const check = asset.check;
    const lines = [];
    if (!asset.software.length) lines.push('No software listed for this system yet: Edit it and add the program and version.');
    for (const row of (check && check.software) || []) {
      const name = `${row.software}${row.version ? ` ${row.version}` : ''}`;
      if (row.problems) lines.push(`NVD: ${row.problems} known hole${row.problems === 1 ? '' : 's'} in ${name}`);
      else lines.push(`${name}: ${row.label}`);
      if (row.kev) lines.push(`CISA KEV: attackers are using ${row.kev} of these holes right now`);
      else if (row.problems) lines.push('CISA KEV: none of these holes is on the list of holes in active use');
      if (row.epss_max !== undefined && row.epss_max !== null) lines.push(`EPSS: ${Math.round(row.epss_max * 100)}% chance the worst hole is used in the next 30 days`);
      if (row.eol && row.eol.eol_date) lines.push(`End of life: security updates ${row.eol.state === 'ended' ? 'stopped' : 'stop'} on ${row.eol.eol_date}`);
    }
    return lines;
  }

  function detailsRow(asset) {
    const row = make('tr', 'row-details');
    row.hidden = true;
    const cell = make('td');
    cell.colSpan = 7;
    const box = make('div', 'threat');
    const list = make('ul');
    for (const line of threatLines(asset)) list.append(make('li', '', line));
    box.append(list);
    if (asset.check && asset.check.advice) {
      const todo = make('div', 'todo-box');
      todo.append(make('span', 'eyebrow', 'What to do'), make('span', '', asset.check.advice));
      box.append(todo);
    }
    cell.append(box);
    row.append(cell);
    return row;
  }

  function rowButton(label, name, onClick) {
    const button = make('button', 'btn-small', label);
    button.type = 'button';
    button.setAttribute('aria-label', `${label} ${name}`);
    button.addEventListener('click', onClick);
    return button;
  }

  function drawRow(asset) {
    const row = make('tr', 'mb-row');
    row.dataset.assetId = asset.id;
    const first = asset.software[0];
    const name = make('td', 'strong mb-name', asset.name);
    if (first && softwareName(first) !== asset.name) name.title = softwareName(first);
    const version = make('td', 'mb-version', first ? (first.version || '—') : '—');
    const status = make('td');
    status.append(window.CRQ.statusPill(asset.check));
    status.querySelector('.pill').classList.add('mb-status');
    const details = detailsRow(asset);
    const toggle = make('button', 'linkish mb-check', 'Threat check');
    toggle.type = 'button';
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-label', `Threat check for ${asset.name}`);
    toggle.addEventListener('click', () => {
      details.hidden = !details.hidden;
      toggle.setAttribute('aria-expanded', String(!details.hidden));
    });
    name.append(toggle);
    const actions = make('td');
    const box = make('div', 'cell-actions');
    box.append(rowButton('Edit', asset.name, () => openEdit(asset)),
               rowButton('Delete', asset.name, event => removeAsset(asset, event.currentTarget)));
    actions.append(box);
    row.append(name, make('td', 'muted', asset.asset_type || '—'), version, make('td', 'mb-internet', asset.internet_facing ? 'Yes' : 'No'),
               make('td', 'mb-tier', TIER_WORDS[asset.criticality_tier] || asset.criticality_tier), status, actions);
    return [row, details];
  }

  let run = 0;
  async function loadList() {
    const mine = ++run;
    const [data, questions] = await Promise.all([window.CRQ.getJson('/api/inventory'), window.CRQ.getJson('/api/v2/business/questions')]);
    if (mine !== run) return;
    if (questions && questions.sizes) sizes = questions.sizes;
    if (questions && questions.questions) wizard = questions;
    if (!data || !data.assets) {
      q('#mb-count').textContent = 'Could not load your list. Check your internet connection and reload the page.';
      return;
    }
    assets = data.assets;
    const count = assets.length;
    q('#mb-count').textContent = `${count} system${count === 1 ? '' : 's'}`;
    q('#mb-empty').hidden = count > 0;
    q('#mb-table').hidden = count === 0;
    q('#mb-rows').replaceChildren(...assets.flatMap(drawRow));
  }

  async function removeAsset(asset, button) {
    if (!window.confirm(`Delete "${asset.name}"? It is removed from your list and your risk.`)) return;
    const out = q('#mb-list-message');
    button.disabled = true;
    button.textContent = 'Deleting…';
    const result = await call(`/api/inventory/assets/${encodeURIComponent(asset.id)}`, { method: 'DELETE' });
    if (!result.ok) {
      button.disabled = false;
      button.textContent = 'Delete';
      setMessage(out, 'is-error', errorText(result));
      return;
    }
    setMessage(out, 'is-ok', `${asset.name} deleted ✓`);
    changed();
  }

  // ---------- importance chips ----------
  function drawChips(holderId, name, picked) {
    const holder = q(holderId);
    holder.replaceChildren(...TIERS.map(([value, label]) => {
      const chip = make('label', 'choice');
      const input = make('input');
      Object.assign(input, { type: 'radio', name, value, checked: value === picked });
      chip.append(input, make('span', '', label));
      return chip;
    }));
  }
  const pickedTier = form => form.querySelector('input[name="importance"]:checked')?.value || '';
  const NET = [['yes', 'Yes'], ['no', 'No'], ['unsure', 'Not sure']];
  function drawNet(holderId, picked) {
    q(holderId).replaceChildren(...NET.map(([value, label]) => {
      const chip = make('label', 'choice');
      const input = make('input');
      Object.assign(input, { type: 'radio', name: 'internet', value, checked: value === picked });
      chip.append(input, make('span', '', label));
      return chip;
    }));
  }
  const pickedNet = form => form.querySelector('input[name="internet"]:checked')?.value || '';

  // ---------- Company -> Software -> Version picker (offline catalog; anything else can be typed) ----------
  function fillList(id, values) {
    q(id).replaceChildren(...values.map(([value, label]) => {
      const option = make('option');
      option.value = value;
      if (label) option.label = label;
      return option;
    }));
  }
  function entryFor(vendor, product) {
    const fits = catalog.filter(item => same(item.product, product) && (!vendor || same(item.vendor, vendor)));
    return fits.length === 1 ? fits[0] : null;
  }
  function refreshPicker(changedField) {
    const form = q('#mb-manual');
    const { vendor, product } = form.elements;
    for (const box of [vendor, product]) {
      if (box.value === OTHER) {
        box.value = '';
        box.placeholder = box === vendor ? 'Type the company name' : 'Type the software name';
      }
    }
    const knownVendor = catalog.some(item => same(item.vendor, vendor.value));
    const products = catalog.filter(item => !knownVendor || same(item.vendor, vendor.value));
    fillList('#mb-product-list', [...products.map(item => [item.product, knownVendor ? '' : item.vendor]), [OTHER, '']]);
    const vendors = [...new Set(catalog.filter(item => !product.value || changedField === 'vendor' || same(item.product, product.value)).map(item => item.vendor))];
    fillList('#mb-vendor-list', [...(vendors.length ? vendors : [...new Set(catalog.map(item => item.vendor))]).map(v => [v, '']), [OTHER, '']]);
    if (changedField === 'vendor' && knownVendor && product.value && !entryFor(vendor.value, product.value)) product.value = '';
    const entry = entryFor(vendor.value, product.value);
    if (entry && !vendor.value) vendor.value = entry.vendor;
    fillList('#mb-version-list', [...(entry ? entry.versions : []).map(v => [v, '']), [UNKNOWN_VERSION, '']]);
  }

  function uniqueName(base) {
    const taken = new Set(assets.map(a => a.name.toLowerCase()));
    if (!taken.has(base.toLowerCase())) return base;
    for (let n = 2; ; n += 1) if (!taken.has(`${base} (${n})`.toLowerCase())) return `${base} (${n})`;
  }
  function lossFor(tier) {
    const size = sizes.find(s => s.key === SIZE_BY_TIER[tier]);
    if (!size) return { loss_low_inr: null, loss_likely_inr: null, loss_high_inr: null };
    const likely = size.likely_inr;
    return { loss_low_inr: Math.round(likely * 0.25 * 100) / 100, loss_likely_inr: likely, loss_high_inr: likely * 3 };
  }

  let saving = false;
  async function addManual(event) {
    event.preventDefault();
    if (saving) return;
    const form = event.target;
    const out = q('#mb-manual-result');
    const vendor = form.elements.vendor.value.trim();
    const product = form.elements.product.value.trim();
    let version = form.elements.version.value.trim();
    if (same(version, UNKNOWN_VERSION)) version = '';
    const tier = pickedTier(form);
    if (!product) { setMessage(out, 'is-error', 'Pick or type the software name.'); form.elements.product.focus(); return; }
    if (!tier) { setMessage(out, 'is-error', 'Choose how important it is.'); return; }
    const entry = entryFor(vendor, product);
    const category = entry ? entry.category : '';
    const net = pickedNet(form);
    let loss = lossFor(tier);
    const typed = form.elements.cost.value.trim();
    if (typed) {
      const amount = Number(typed.replace(/[₹,\s]/g, ''));
      if (!Number.isFinite(amount) || amount <= 0) { setMessage(out, 'is-error', 'Type the cost as a ₹ amount, for example 2,00,000, or leave it blank.'); return; }
      loss = { loss_low_inr: Math.round(amount * 0.25), loss_likely_inr: amount, loss_high_inr: amount * 3 };
    }
    const body = {
      name: uniqueName(softwareName({ vendor, product })), asset_type: TYPE_BY_CATEGORY[category] || 'Other',
      criticality_tier: tier, internet_facing: net === 'yes' || (net !== 'no' && ONLINE.has(category)), owner: null, ...loss,
      software: [{ vendor: vendor || null, product, version: version || null }],
    };
    const button = q('#mb-manual-save');
    saving = true;
    button.disabled = true;
    button.textContent = 'Checking…';
    const result = await sendJson('/api/inventory/assets', 'POST', body);
    saving = false;
    button.disabled = false;
    button.textContent = 'Save and check';
    if (!result.ok) { setMessage(out, 'is-error', errorText(result)); return; }
    form.reset();
    drawChips('#mb-manual-importance', 'importance', '');
    drawNet('#mb-manual-internet', '');
    form.elements.vendor.placeholder = 'e.g. AnyDesk Software';
    form.elements.product.placeholder = 'e.g. AnyDesk';
    refreshPicker();
    setMessage(out, 'is-ok', `Added ${body.name} ✓`);
    changed();
  }

  // ---------- Edit: version and importance ----------
  function openEdit(asset) {
    editing = asset;
    const form = q('#mb-edit-form');
    const first = asset.software[0];
    q('#mb-edit-title').textContent = `Edit ${asset.name}`;
    form.elements.version.value = first ? (first.version || '') : '';
    form.elements.version.disabled = !first;
    const entry = first ? entryFor(first.vendor, first.product) || catalog.find(item => same(item.product, first.product)) : null;
    fillList('#mb-edit-versions', [...(entry ? entry.versions : []).map(v => [v, '']), [UNKNOWN_VERSION, '']]);
    drawChips('#mb-edit-importance', 'importance', asset.criticality_tier);
    drawNet('#mb-edit-internet', asset.internet_facing ? 'yes' : 'no');
    setMessage(q('#mb-edit-result'), '', '');
    q('#mb-edit').showModal();
  }

  async function saveEdit(event) {
    event.preventDefault();
    if (!editing || saving) return;
    const form = q('#mb-edit-form');
    const out = q('#mb-edit-result');
    let version = form.elements.version.value.trim();
    if (same(version, UNKNOWN_VERSION)) version = '';
    const software = editing.software.map(s => ({ vendor: s.vendor, product: s.product, version: s.version }));
    if (software.length) software[0].version = version || null;
    const body = {
      name: editing.name, asset_type: editing.asset_type, criticality_tier: pickedTier(form) || editing.criticality_tier,
      internet_facing: pickedNet(form) ? pickedNet(form) === 'yes' : Boolean(editing.internet_facing), owner: editing.owner, loss_low_inr: editing.loss_low_inr,
      loss_likely_inr: editing.loss_likely_inr, loss_high_inr: editing.loss_high_inr, software,
    };
    const button = q('#mb-edit-save');
    saving = true;
    button.disabled = true;
    button.textContent = 'Saving…';
    const result = await sendJson(`/api/inventory/assets/${encodeURIComponent(editing.id)}`, 'PUT', body);
    saving = false;
    button.disabled = false;
    button.textContent = 'Save and check';
    if (!result.ok) { setMessage(out, 'is-error', errorText(result)); return; }
    q('#mb-edit').close();
    setMessage(q('#mb-list-message'), 'is-ok', `Saved changes to ${editing.name} ✓`);
    editing = null;
    changed();
  }

  // ---------- Answer simple questions (the business wizard) ----------
  function openQuestions() {
    const list = q('#mb-questions-list');
    setMessage(q('#mb-questions-result'), '', '');
    if (!wizard) { list.replaceChildren(make('p', 'empty', 'Loading the questions…')); loadList().then(() => wizard && openQuestions()); }
    else {
      list.replaceChildren(...wizard.questions.map(question => {
        const label = make('label', 'field', question.question);
        const box = make('select');
        box.name = `q-${question.id}`;
        for (const choice of question.choices) {
          const option = make('option', '', choice.label);
          option.value = choice.value;
          box.append(option);
        }
        label.append(box);
        return label;
      }));
    }
    if (!q('#mb-questions').open) q('#mb-questions').showModal();
  }

  async function saveQuestions(event) {
    event.preventDefault();
    if (!wizard || saving) return;
    const out = q('#mb-questions-result');
    const answers = {};
    const losses = {};
    for (const question of wizard.questions) {
      answers[question.id] = q(`#mb-questions-list [name="q-${question.id}"]`).value;
      losses[question.id] = question.default_size || 'medium';
    }
    if (Object.values(answers).every(value => value === 'no')) { setMessage(out, 'is-error', 'Pick at least one thing your business uses.'); return; }
    saving = true;
    const button = q('#mb-questions-save');
    button.disabled = true;
    button.textContent = 'Adding…';
    const result = await window.CRQ.sendJson('/api/v2/business/wizard', 'POST', { answers, losses });
    saving = false;
    button.disabled = false;
    button.textContent = 'Add these systems';
    if (!result.ok) { setMessage(out, 'is-error', errorText(result)); return; }
    q('#mb-questions').close();
    setMessage(q('#mb-list-message'), 'is-ok', 'Your answers were added to the list ✓ Add versions with Edit for a full check.');
    changed();
  }

  function openPicker() {
    const form = q('#mb-manual');
    form.scrollIntoView({ block: 'start' });
    form.elements.vendor.focus();
  }
  function openCsv() {
    const dialog = q('#mb-csv');
    if (!dialog.open) dialog.showModal();
  }

  document.addEventListener('DOMContentLoaded', async () => {
    const form = q('#mb-manual');
    drawChips('#mb-manual-importance', 'importance', '');
    drawNet('#mb-manual-internet', '');
    form.addEventListener('submit', addManual);
    for (const name of ['vendor', 'product']) {
      form.elements[name].addEventListener('input', () => refreshPicker(name));
      form.elements[name].addEventListener('change', () => refreshPicker(name));
    }
    q('#mb-edit-form').addEventListener('submit', saveEdit);
    q('#mb-edit-cancel').addEventListener('click', () => { editing = null; q('#mb-edit').close(); });
    for (const id of ['#mb-upload-open', '#mb-csv-open']) q(id).addEventListener('click', openCsv);
    for (const id of ['#mb-add-open', '#mb-picker-open']) q(id).addEventListener('click', openPicker);
    q('#mb-csv-close').addEventListener('click', () => q('#mb-csv').close());
    q('#mb-questions-open').addEventListener('click', openQuestions);
    q('#mb-questions-close').addEventListener('click', () => q('#mb-questions').close());
    q('#mb-questions-form').addEventListener('submit', saveQuestions);
    try { catalog = (await fetch('/static/catalog/software-catalog.json').then(r => r.json())).products || []; } catch { catalog = []; }
    refreshPicker();
  });
  document.addEventListener('crq:page', event => { if (event.detail === 'business') loadList(); });
  document.addEventListener('crq:inventory-changed', () => { if (window.CRQ.page() === 'business') loadList(); });
})();
