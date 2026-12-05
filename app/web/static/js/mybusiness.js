// MB-1: the My Business screen. A list of the owner's systems (name + version, importance, threat status with a
// small "Details" part, Edit and Delete), then "Add a system": add manually (Company -> Software -> Version from
// the offline software catalog, or typed) or import a CSV (upload.js runs the background import).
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
    box.className = `import-result ${kind}`;
    box.replaceChildren(text ? make('p', '', text) : '');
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

  function detailsOf(asset) {
    const box = make('details', 'mb-details');
    box.append(make('summary', '', 'Details'));
    const list = make('ul');
    for (const row of (asset.check && asset.check.software) || []) {
      let line = `${row.software}${row.version ? ` ${row.version}` : ''}: ${row.label}`;
      if (row.kev) line += ` · ${row.kev} being used by attackers now`;
      if (row.eol && row.eol.eol_date) line += ` · support ${row.eol.state === 'ended' ? 'ended' : 'ends'} ${row.eol.eol_date}`;
      list.append(make('li', '', line));
    }
    if (list.childNodes.length) box.append(list);
    if (asset.check && asset.check.advice) {
      const todo = make('div', 'mb-todo');
      todo.append(make('span', 'mb-todo-label', 'What to do'), make('p', '', asset.check.advice));
      box.append(todo);
    }
    return box;
  }

  function rowButton(label, name, onClick, extra = '') {
    const button = make('button', `mb-button mb-small ${extra}`.trim(), label);
    button.type = 'button';
    button.setAttribute('aria-label', `${label} ${name}`);
    button.addEventListener('click', onClick);
    return button;
  }

  function drawRow(asset) {
    const item = make('li', 'mb-row');
    item.dataset.assetId = asset.id;
    const main = make('div', 'mb-row-main');
    const first = asset.software[0];
    const version = first ? (first.version || 'version not given') : 'no software';
    const name = make('div', 'mb-name');
    name.append(make('strong', '', asset.name), make('span', 'mb-version', version));
    const [kind, words] = threatOf(asset.check);
    const facts = make('div', 'mb-facts');
    facts.append(make('span', 'mb-tier', TIER_WORDS[asset.criticality_tier] || asset.criticality_tier), make('span', `status ${kind}`, words));
    const actions = make('div', 'mb-row-actions');
    actions.append(rowButton('Edit', asset.name, () => openEdit(asset)),
                   rowButton('Delete', asset.name, event => removeAsset(asset, event.currentTarget), 'mb-danger'));
    main.append(name, facts, actions);
    item.append(main, detailsOf(asset));
    return item;
  }

  let run = 0;
  async function loadList() {
    const mine = ++run;
    let data;
    try {
      [data, sizes] = await Promise.all([
        fetch('/api/inventory').then(r => r.json()),
        fetch('/api/v2/business/questions').then(r => r.json()).then(r => r.sizes || sizes).catch(() => sizes),
      ]);
    } catch {
      if (mine === run) q('#mb-count').textContent = 'Could not load your list. Check your internet connection and reload the page.';
      return;
    }
    if (mine !== run || !data || !data.assets) return;
    assets = data.assets;
    const count = assets.length;
    q('#mb-count').textContent = `${count} system${count === 1 ? '' : 's'}`;
    q('#mb-empty').hidden = count > 0;
    q('#mb-rows').hidden = count === 0;
    q('#mb-rows').replaceChildren(...assets.map(drawRow));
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
      const chip = make('label', 'mb-chip');
      const input = make('input', 'visually-hidden');
      Object.assign(input, { type: 'radio', name, value, checked: value === picked });
      chip.append(input, make('span', '', label));
      return chip;
    }));
  }
  const pickedTier = form => form.querySelector('input[name="importance"]:checked')?.value || '';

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
    const body = {
      name: uniqueName(softwareName({ vendor, product })), asset_type: TYPE_BY_CATEGORY[category] || 'Other',
      criticality_tier: tier, internet_facing: ONLINE.has(category), owner: null, ...lossFor(tier),
      software: [{ vendor: vendor || null, product, version: version || null }],
    };
    const button = q('#mb-manual-save');
    saving = true;
    button.disabled = true;
    button.textContent = 'Adding…';
    const result = await sendJson('/api/inventory/assets', 'POST', body);
    saving = false;
    button.disabled = false;
    button.textContent = 'Add system';
    if (!result.ok) { setMessage(out, 'is-error', errorText(result)); return; }
    form.reset();
    drawChips('#mb-manual-importance', 'importance', '');
    form.elements.vendor.placeholder = 'Type or pick, e.g. Microsoft';
    form.elements.product.placeholder = 'Type or pick, e.g. Windows 11';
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
      internet_facing: Boolean(editing.internet_facing), owner: editing.owner, loss_low_inr: editing.loss_low_inr,
      loss_likely_inr: editing.loss_likely_inr, loss_high_inr: editing.loss_high_inr, software,
    };
    const button = q('#mb-edit-save');
    saving = true;
    button.disabled = true;
    button.textContent = 'Saving…';
    const result = await sendJson(`/api/inventory/assets/${encodeURIComponent(editing.id)}`, 'PUT', body);
    saving = false;
    button.disabled = false;
    button.textContent = 'Save';
    if (!result.ok) { setMessage(out, 'is-error', errorText(result)); return; }
    q('#mb-edit').close();
    setMessage(q('#mb-list-message'), 'is-ok', `Saved changes to ${editing.name} ✓`);
    editing = null;
    changed();
  }

  // ---------- Add manually / Import CSV ----------
  function pick(name) {
    for (const key of ['manual', 'csv']) {
      const tab = q(`#mb-tab-${key}`);
      const on = key === name;
      tab.setAttribute('aria-selected', String(on));
      tab.tabIndex = on ? 0 : -1;
      q(`#mb-${key}`).hidden = !on;
    }
  }

  document.addEventListener('DOMContentLoaded', async () => {
    if (!q('#mb-manual')) return;
    q('#mb-tab-manual').addEventListener('click', () => pick('manual'));
    q('#mb-tab-csv').addEventListener('click', () => pick('csv'));
    const form = q('#mb-manual');
    drawChips('#mb-manual-importance', 'importance', '');
    form.addEventListener('submit', addManual);
    for (const name of ['vendor', 'product']) {
      form.elements[name].addEventListener('input', () => refreshPicker(name));
      form.elements[name].addEventListener('change', () => refreshPicker(name));
    }
    q('#mb-edit-form').addEventListener('submit', saveEdit);
    q('#mb-edit-cancel').addEventListener('click', () => { editing = null; q('#mb-edit').close(); });
    loadList();
    try { catalog = (await fetch('/static/catalog/software-catalog.json').then(r => r.json())).products || []; } catch { catalog = []; }
    refreshPicker();
  });
  document.addEventListener('crq:inventory-changed', loadList);
  document.addEventListener('crq:assessment-saved', loadList);
})();
