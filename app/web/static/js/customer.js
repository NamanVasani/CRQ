// Customer UI v2 (V2-P1, restyled in UI-W1 to the approved wireframe): the Dashboard and My Business
// (three tabs: simple questions, add manually, upload a list; then the list with Status, Edit and Delete).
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
  const getJson = async url => (await fetch(url)).json();
  const sendJson = async (url, method, body) => {
    const response = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (response.status === 403) data = { ok: false, errors: ['Your role can only look, not change things. Ask an owner.'] };
    return data;
  };
  // "₹4.2 lakh" style, the same words the server uses (app/customer/profile.py rupees).
  const plain = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  const rupees = value => {
    if (Math.abs(value) >= 1e7) return `₹${(value / 1e7).toFixed(1).replace(/\.0$/, '')} crore`;
    if (Math.abs(value) >= 1e5) return `₹${(value / 1e5).toFixed(1).replace(/\.0$/, '')} lakh`;
    return `₹${plain.format(Math.abs(value) >= 1000 ? Math.round(value / 100) * 100 : value)}`;
  };
  window.crqRupees = rupees;
  const errorsOf = result => (result.errors || []).map(e => (typeof e === 'string' ? e : (e.text || `${e.row ? `Row ${e.row}: ` : ''}${e.message}`)));

  // ---------- Dashboard (UI-W1: the approved wireframe) ----------
  const greeting = () => {
    const hour = new Date().getHours();
    return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  };

  // FIX-M2: systems and the named other risks in one ranked list (the server's "where"), so the first bar is the Biggest risk.
  function drawSystems(data) {
    const list = q('#dash-systems');
    list.replaceChildren();
    const rows = data.where || [];
    if (!rows.length) {
      const empty = make('li', 'hint');
      empty.append('Nothing to show yet → ', Object.assign(make('a', '', 'add your systems'), { href: '#business' }), '.');
      list.append(empty);
      return;
    }
    const most = Math.max(...rows.map(row => row.expected_loss));
    for (const row of rows) {
      const item = make('li');
      const bar = make('div', 'bar');
      const fill = make('span');
      fill.style.width = `${Math.max(2, Math.round(100 * row.expected_loss / most))}%`;   // CSSOM, allowed by the strict CSP
      bar.append(fill);
      bar.setAttribute('aria-hidden', 'true');
      const name = make('span', 'system-name', row.name);
      if (row.kind === 'other') name.append(make('span', 'hint', ' · not tied to one system'));
      item.append(name, bar, make('span', 'amount', `${rupees(row.expected_loss)}/yr`));
      list.append(item);
    }
  }

  let summaryRun = 0;   // only the newest answer is drawn (quick changes can answer out of order)
  async function loadSummary() {
    const run = ++summaryRun;
    let data;
    try { data = await getJson('/api/v2/summary'); } catch { return; }
    if (run !== summaryRun) return;
    if (!data || !data.level) return;
    // FIX-M2: no systems yet → one clear empty state instead of numbers that only guess
    q('#dash-empty').hidden = !!data.has_assets;
    q('#dash-full').hidden = !data.has_assets;
    const checked = data.last_checked ? ` · Last checked: ${data.last_checked.slice(0, 10)}` : '';
    q('#dash-greeting').textContent = `${greeting()}, ${data.company}${checked}`;
    const level = q('#dash-level');
    level.textContent = data.level;
    level.dataset.level = data.level;
    q('#dash-share').textContent = data.share_of_turnover !== null && data.share_of_turnover !== undefined
      ? `About ${(data.share_of_turnover * 100).toFixed(1)}% of your yearly turnover` : 'Compared with a typical small business';
    // R1-B: the headline is the average; the "most years" words and the bad year sit under it and never contradict it.
    q('#dash-likely').textContent = `≈ ${rupees(data.expected_loss)} a year`;
    q('#dash-badyear').textContent = [data.likely_range?.words, data.bad_year?.words].filter(Boolean).join('. ');
    q('#dash-habits').textContent = String(data.habits_score ?? '–');
    q('#dash-habits-bar').style.width = `${data.habits_score || 0}%`;
    q('#dash-rule').textContent = data.rule;
    const cap = q('#dash-cap');   // RISK-T3: the cap note, or a nudge to add the turnover
    cap.replaceChildren();
    if (data.cap_note) {
      cap.append(data.cap_note);
      if (data.set_turnover) cap.append(' ', Object.assign(make('a', '', 'Add your turnover →'), { href: '#settings' }));
    }
    cap.hidden = !data.cap_note;
    const biggest = q('#dash-biggest');
    biggest.replaceChildren();
    q('#dash-biggest-name').textContent = data.biggest_risk ? data.biggest_risk.name : 'Nothing yet';
    if (data.biggest_risk) biggest.textContent = data.biggest_risk.text;
    else biggest.append('Tell CRQ about your business → ', Object.assign(make('a', '', 'My Business'), { href: '#business' }), '.');
    const quick = data.quickest_fix;
    q('#dash-quick-name').textContent = quick ? quick.task : 'Nothing to do right now';
    q('#dash-quick').textContent = quick
      ? `${quick.urgent ? 'Urgent · ' : ''}${quick.cost_inr ? rupees(quick.cost_inr) : 'Free'} · ${quick.time}${quick.saved_inr > 0 ? ` · saves about ${rupees(quick.saved_inr)} a year` : ''}` : '';
    const recent = q('#dash-recent');
    recent.replaceChildren();
    for (const item of data.recent) {
      const line = make('li', '', item.text);
      if (item.date) line.append(' ', make('span', 'when', `(${item.date})`));
      recent.append(line);
    }
    drawSystems(data);
  }

  // ---------- My Business: the list ----------
  const SIZE_WORDS = { small: 'Small', medium: 'Medium', large: 'Large' };
  let sizes = [];
  function sizeOf(asset) {
    if (asset.loss_likely_inr === null || asset.loss_likely_inr === undefined) return null;
    const preset = sizes.find(size => Math.abs(size.likely_inr - asset.loss_likely_inr) < 1 && Math.abs(asset.loss_low_inr - size.likely_inr * 0.25) < 1);
    return preset ? preset.key : 'custom';
  }

  // R1-A: the status comes from the server (app/intel/software_status.py) and is never "up to date" by default:
  // checked / N problems / out of support / version needed / can't check / managed by provider / checking.
  function statusOf(asset) {
    const check = asset.check;
    if (!check) return ['is-muted', 'Not checked yet', ''];
    return [check.kind, check.label, check.advice || ''];
  }

  // FIX-M1: show the company with the product ("Google Workspace", "Razorpay Payment Gateway"), never "Workspace".
  function softwareName(software) {
    const vendor = (software.vendor || '').trim();
    const product = software.product || '';
    return vendor && !product.toLowerCase().startsWith(vendor.toLowerCase()) ? `${vendor} ${product}` : product;
  }

  function rowButton(label, name, onClick, extra = '') {
    const button = make('button', `button button-small ${extra}`.trim(), label);
    button.type = 'button';
    button.setAttribute('aria-label', `${label} ${name}`);
    button.addEventListener('click', onClick);
    return button;
  }

  // FIX-M1: nothing may hang: every call gives up after 20 seconds with a clear message.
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

  function setMessage(box, kind, text) {
    box.className = `import-result ${kind}`;
    box.replaceChildren(make('p', '', text));
  }

  let businessRun = 0;
  let inventory = [];
  async function loadBusiness() {
    const run = ++businessRun;
    const rows = q('#biz-rows');
    if (!rows) return;   // BLANK-5: this screen is emptied for a redesign
    let data;
    try {
      // RISK-T2: the sizes follow the turnover band, which may have just changed, so read them again.
      [data, sizes] = await Promise.all([getJson('/api/inventory'), getJson('/api/v2/business/questions').then(r => r.sizes).catch(() => sizes)]);
    } catch {
      if (run === businessRun) {
        const cell = make('td', 'empty', 'Could not load your list. Check your internet connection and reload the page.');
        cell.colSpan = 6;
        rows.replaceChildren(Object.assign(make('tr'), {}));
        rows.firstChild.append(cell);
      }
      return;
    }
    if (run !== businessRun) return;
    inventory = data.assets;
    drawSizes();
    rows.replaceChildren();
    q('#biz-count').textContent = `(${data.assets.length})`;
    q('#biz-list-card').classList.toggle('is-empty', !data.assets.length);
    if (!data.assets.length) {
      const row = make('tr');
      const cell = make('td', 'empty');
      cell.colSpan = 6;
      const first = make('button', 'button button-primary', 'Add your first system');
      first.type = 'button';
      first.id = 'biz-add-first';
      first.addEventListener('click', () => { pickTab('manual'); q('#biz-manual').elements.name.focus(); });
      cell.append(make('p', '', 'Nothing here yet.'), first);
      row.append(cell);
      rows.append(row);
      return;
    }
    for (const asset of data.assets) {
      const row = make('tr');
      row.dataset.assetId = asset.id;
      const software = asset.software.map(softwareName).join(', ') || '–';
      const versions = asset.software.map(s => s.version || 'not given').join(', ') || '–';
      const size = sizeOf(asset);
      const sizeCell = make('td');
      if (size === null) sizeCell.append(make('span', 'hint', 'Not sure yet'));
      else if (size === 'custom') sizeCell.append(make('span', 'biz-size', 'Your amount'), make('span', 'hint', ` · about ${rupees(asset.loss_likely_inr)}`));
      else sizeCell.append(make('span', 'biz-size', SIZE_WORDS[size]), make('span', 'hint', ` · about ${rupees(asset.loss_likely_inr)}`));
      if (asset.loss_note) sizeCell.append(make('div', 'hint loss-note', asset.loss_note));   // RISK-T2: capped / please check
      const [kind, words, advice] = statusOf(asset);
      const statusCell = make('td', 'status-cell');
      const badge = make('span', `status ${kind}`, words);
      if (advice) badge.title = advice;
      statusCell.append(badge);
      if (advice && kind !== 'is-good') statusCell.append(make('div', 'status-advice', advice));
      const actions = make('td');
      const box = make('div', 'row-actions');
      box.append(rowButton('Edit', asset.name, () => startEdit(asset)),
                 rowButton('Delete', asset.name, event => removeAsset(asset, event.currentTarget), 'button-danger'));
      actions.append(box);
      row.append(make('td', 'asset-name', asset.name), make('td', '', software), make('td', '', versions), sizeCell, statusCell, actions);
      rows.append(row);
    }
  }

  async function removeAsset(asset, button) {
    if (!window.confirm(`Delete "${asset.name}"? It is removed from your list and your risk.`)) return;
    const out = q('#biz-list-message');
    button.disabled = true;
    button.textContent = 'Deleting…';
    setMessage(out, 'is-busy', `Deleting ${asset.name}…`);
    const result = await call(`/api/inventory/assets/${encodeURIComponent(asset.id)}`, { method: 'DELETE' });
    if (!result.ok) {
      button.disabled = false;
      button.textContent = 'Delete';
      setMessage(out, 'is-error', errorsOf(result)[0] || 'Could not delete it. Please try again.');
      return;
    }
    setMessage(out, 'is-ok', `${asset.name} deleted ✓`);
    if (editing && editing.id === asset.id) resetManual();
    changed();
  }

  // ---------- My Business: tabs (UI-W1) ----------
  const TABS = ['quick', 'manual', 'csv'];
  function pickTab(name, focus) {
    for (const key of TABS) {
      const tab = q(`#biz-tab-${key}`);
      const on = key === name;
      tab.setAttribute('aria-selected', String(on));
      tab.tabIndex = on ? 0 : -1;
      q(`#${tab.getAttribute('aria-controls')}`).hidden = !on;
      if (on && focus) tab.focus();
    }
  }

  // ---------- My Business: Company -> Software -> Version picker (FIX-M1) ----------
  // The list is app/web/static/catalog/software-catalog.json (offline). Anything not in it can be typed.
  const OTHER = 'Other / not in list';
  const UNKNOWN_VERSION = "I don't know";
  const TYPE_BY_CATEGORY = {
    os: 'Office PC / laptops', 'server-os': 'Server', office: 'Office PC / laptops', email: 'Email', accounting: 'Accounting / billing',
    web: 'Website / web app', server: 'Server', database: 'Database', remote: 'Remote access', network: 'Network (router / firewall / Wi-Fi)',
    storage: 'Storage / backup (NAS)', security: 'Office PC / laptops', payments: 'Payments', browser: 'Office PC / laptops',
    mobile: 'Phone / tablet', cloud: 'Cloud service', clinic: 'Other', tools: 'Other',
  };
  // the simple questions and old lists use short words; Edit shows them as the matching dropdown choice
  const OLD_TYPES = {
    website: 'Website / web app', 'web app': 'Website / web app', desktop: 'Office PC / laptops', 'desktops and laptops': 'Office PC / laptops',
    laptop: 'Office PC / laptops', server: 'Server', email: 'Email', 'remote access': 'Remote access', 'payment gateway': 'Payments',
    database: 'Database', nas: 'Storage / backup (NAS)', 'cloud service': 'Cloud service', router: 'Network (router / firewall / Wi-Fi)',
    firewall: 'Network (router / firewall / Wi-Fi)', 'file storage': 'Storage / backup (NAS)', accounting: 'Accounting / billing', phone: 'Phone / tablet',
  };
  let catalog = [];
  let typeTouched = false;
  let importanceTouched = false;
  const same = (a, b) => (a || '').trim().toLowerCase() === (b || '').trim().toLowerCase();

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
    const form = q('#biz-manual');
    const vendorBox = form.elements.vendor;
    const productBox = form.elements.product;
    const versionBox = form.elements.version;
    for (const box of [vendorBox, productBox]) {
      if (box.value === OTHER) {
        box.value = '';
        box.placeholder = box === vendorBox ? 'Type the company name' : 'Type the software name';
      }
    }
    const knownVendor = catalog.some(item => same(item.vendor, vendorBox.value));
    const products = catalog.filter(item => !knownVendor || same(item.vendor, vendorBox.value));
    fillList('#biz-product-list', [...products.map(item => [item.product, knownVendor ? '' : item.vendor]), [OTHER, '']]);
    const vendorList = [...new Set(catalog.filter(item => !productBox.value || changedField === 'vendor' || same(item.product, productBox.value)).map(item => item.vendor))];
    fillList('#biz-vendor-list', [...(vendorList.length ? vendorList : [...new Set(catalog.map(item => item.vendor))]).map(v => [v, '']), [OTHER, '']]);
    if (changedField === 'vendor' && knownVendor && productBox.value && !entryFor(vendorBox.value, productBox.value)) productBox.value = '';
    const entry = entryFor(vendorBox.value, productBox.value);
    if (entry && !vendorBox.value) vendorBox.value = entry.vendor;
    fillList('#biz-version-list', [...(entry ? entry.versions : []).map(v => [v, '']), [UNKNOWN_VERSION, '']]);
    if (entry && !typeTouched && !editing) form.elements.asset_type.value = TYPE_BY_CATEGORY[entry.category] || 'Other';
    const note = q('#biz-pick-note');
    if (!productBox.value.trim()) note.textContent = 'Not in the list? Pick “Other / not in list” or just type the name.';
    else if (!entry) note.textContent = catalog.some(item => same(item.product, productBox.value)) ? 'Pick the company too.' : 'Not in our list: saved as you typed it. CRQ can\'t check it automatically.';
    else if (entry.managed) note.textContent = 'Managed by provider: they install the security fixes. No version needed.';
    else if (entry.cpe) note.textContent = 'CRQ checks this for known problems. The version makes the check exact.';
    else note.textContent = 'CRQ can\'t check this one automatically, but it still counts in your risk.';
    versionBox.placeholder = entry && entry.managed ? 'Not needed' : 'Pick, type, or “I don\'t know”';
  }

  async function loadCatalog() {
    if (!q('#biz-manual')) return;   // BLANK-5: this screen is emptied for a redesign
    try { catalog = (await getJson('/static/catalog/software-catalog.json')).products || []; } catch { catalog = []; }
    refreshPicker();
  }

  // ---------- My Business: add manually / edit (UI-W1, FIX-M1) ----------
  const TIER_BY_SIZE = { large: 'critical', medium: 'high', small: 'medium' };
  let editing = null;
  let lossTouched = false;

  function drawSizes() {
    const holder = q('#biz-manual-sizes');
    if (!holder) return;
    const picked = q('#biz-manual input[name="loss"]:checked')?.value || 'medium';
    holder.replaceChildren();
    for (const size of sizes) {
      const label = make('label', 'choice');
      const input = make('input');
      Object.assign(input, { type: 'radio', name: 'loss', value: size.key, checked: size.key === picked });
      label.append(input, make('span', '', `${size.label} (about ${rupees(size.likely_inr)})`));
      holder.append(label);
    }
    if (picked === 'custom') q('#biz-manual').querySelector('input[name="loss"][value="custom"]').checked = true;
  }

  function parseAmount(text) {
    const value = Number(String(text || '').replace(/[₹,\s]/g, ''));
    return Number.isFinite(value) && value > 0 ? value : null;
  }

  function manualData(form) {
    const choice = form.querySelector('input[name="loss"]:checked')?.value;
    let likely = null;
    if (choice === 'custom') {
      likely = parseAmount(form.elements.amount.value);
      if (likely === null) return { error: 'Type your own amount in ₹ (for example 3,00,000), or pick Small, Medium or Large.' };
    } else {
      const size = sizes.find(s => s.key === choice);
      if (!size) return { error: 'Choose how much it would cost you.' };
      likely = size.likely_inr;
    }
    const vendor = form.elements.vendor.value.trim();
    const product = form.elements.product.value.trim();
    let version = form.elements.version.value.trim();
    if (same(version, UNKNOWN_VERSION)) version = '';
    if (vendor && !product) return { error: 'Pick or type the software name too (or clear the company).' };
    const software = editing ? editing.software.map(s => ({ vendor: s.vendor, product: s.product, version: s.version })) : [];
    if (product) {
      const first = { vendor, product, version };
      if (software.length) software[0] = first; else software.push(first);
    } else if (software.length) software.shift();
    return {
      name: form.elements.name.value.trim(), asset_type: form.elements.asset_type.value, criticality_tier: form.elements.importance.value,
      internet_facing: form.elements.internet_facing.checked, owner: editing ? editing.owner : null,
      loss_low_inr: Math.round(likely * 0.25 * 100) / 100, loss_likely_inr: likely, loss_high_inr: likely * 3, software,
    };
  }

  function resetManual() {
    const form = q('#biz-manual');
    editing = null;
    lossTouched = false;
    typeTouched = false;
    importanceTouched = false;
    form.reset();
    for (const option of [...form.elements.asset_type.options]) if (option.dataset.extra) option.remove();
    drawSizes();
    q('#biz-manual-title').textContent = 'Add manually';
    q('#biz-manual-save').textContent = 'Save';
    q('#biz-manual-again').hidden = false;
    q('#biz-manual-cancel').hidden = true;
    q('#biz-manual-more').hidden = true;
    form.elements.vendor.placeholder = 'e.g. WordPress, Microsoft';
    form.elements.product.placeholder = 'e.g. WordPress';
    refreshPicker();
  }

  function startEdit(asset) {
    resetManual();
    editing = asset;
    const form = q('#biz-manual');
    form.elements.name.value = asset.name;
    const type = OLD_TYPES[(asset.asset_type || '').toLowerCase()] || asset.asset_type;
    if (![...form.elements.asset_type.options].some(o => o.value === type)) {
      const extra = new Option(type, type);
      extra.dataset.extra = '1';
      form.elements.asset_type.append(extra);
    }
    form.elements.asset_type.value = type;
    form.elements.importance.value = asset.criticality_tier;
    form.elements.vendor.value = asset.software[0]?.vendor || '';
    form.elements.product.value = asset.software[0]?.product || '';
    form.elements.version.value = asset.software[0]?.version || '';
    form.elements.internet_facing.checked = Boolean(asset.internet_facing);
    const size = sizeOf(asset);
    if (size && size !== 'custom') form.querySelector(`input[name="loss"][value="${size}"]`).checked = true;
    else if (size === 'custom') {
      form.querySelector('input[name="loss"][value="custom"]').checked = true;
      form.elements.amount.value = plain.format(asset.loss_likely_inr);
    }
    q('#biz-manual-title').textContent = `Edit ${asset.name}`;
    q('#biz-manual-save').textContent = 'Save changes';
    q('#biz-manual-again').hidden = true;
    q('#biz-manual-cancel').hidden = false;
    const more = q('#biz-manual-more');
    more.hidden = asset.software.length < 2;
    more.textContent = `${asset.name} has ${asset.software.length} programs. This form changes the first one (${asset.software[0] ? softwareName(asset.software[0]) : ''}); the others are kept.`;
    q('#biz-manual-result').replaceChildren();
    refreshPicker();
    pickTab('manual');
    q('#biz-manual-card').scrollIntoView({ block: 'start' });
    form.elements.name.focus({ preventScroll: true });
  }

  let saving = false;
  async function saveManual(event) {
    event.preventDefault();
    if (saving) return;
    const form = event.target;
    const out = q('#biz-manual-result');
    out.replaceChildren();
    const again = event.submitter && event.submitter.value === 'again';
    if (!form.elements.name.value.trim()) {
      setMessage(out, 'is-error', 'Give the system a name (for example "Office website").');
      form.elements.name.focus();
      return;
    }
    const body = manualData(form);
    if (body.error) { setMessage(out, 'is-error', body.error); return; }
    const url = editing ? `/api/inventory/assets/${encodeURIComponent(editing.id)}` : '/api/inventory/assets';
    const buttons = [...form.querySelectorAll('.form-actions button')];
    const pressed = event.submitter || q('#biz-manual-save');
    const label = pressed.textContent;
    saving = true;
    buttons.forEach(button => { button.disabled = true; });
    pressed.textContent = 'Saving…';
    setMessage(out, 'is-busy', 'Saving…');
    const result = await call(url, { method: editing ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    saving = false;
    buttons.forEach(button => { button.disabled = false; });
    pressed.textContent = label;
    if (!result.ok) {
      out.className = 'import-result is-error';
      out.replaceChildren(...errorsOf(result).map(text => make('p', '', text.replace(/^an asset named (.*) already exists$/, 'You already have a system called $1. Pick another name, or Edit that one.'))));
      if (!out.childNodes.length) out.append(make('p', '', 'Could not save. Please try again.'));
      return;
    }
    const name = body.name;
    const wasEditing = Boolean(editing);
    resetManual();
    setMessage(out, 'is-ok', wasEditing ? `Saved changes to ${name} ✓` : `Added ${name} ✓ It is in your list below.`);
    if (again) form.elements.name.focus();
    changed();
  }

  // Other cards (and this module's own list and the Dashboard) reload on this event.
  const changed = () => document.dispatchEvent(new Event('crq:inventory-changed'));

  // ---------- My Business: the simple-questions wizard ----------
  let steps = [];
  let current = 0;

  function radio(name, value, label, checked) {
    const wrap = make('label');
    const input = make('input');
    Object.assign(input, { type: 'radio', name, value, checked: Boolean(checked) });
    wrap.append(input, make('span', '', label));
    return wrap;
  }

  function lossBlock(questionId, defaultSize) {
    const box = make('fieldset', 'biz-loss');
    box.hidden = true;
    box.append(make('legend', '', wizard.loss_question));
    const list = make('div', 'biz-choices');
    for (const size of wizard.sizes) {
      const choice = radio(`loss-${questionId}`, size.key, `${size.label}: ${size.words}`, size.key === (defaultSize || 'medium'));
      choice.querySelector('span').dataset.size = size.key;
      list.append(choice);
    }
    const own = radio(`loss-${questionId}`, 'custom', 'My own amount:');
    const amount = make('input');
    Object.assign(amount, { name: `amount-${questionId}`, inputMode: 'numeric', placeholder: 'e.g. 3,00,000' });
    amount.setAttribute('aria-label', 'Your own amount in ₹');
    own.append(amount);
    list.append(own, radio(`loss-${questionId}`, 'unsure', 'Not sure (ask me later)'));
    box.append(list);
    return box;
  }

  let wizard = null;
  async function buildWizard() {
    const [questions, prof] = await Promise.all([getJson('/api/v2/business/questions'), getJson('/api/v2/profile')]);
    wizard = questions;
    sizes = questions.sizes;
    const holder = q('#biz-steps');
    holder.replaceChildren();
    // R1-B: the first step is about the business itself: yearly turnover (a ₹ number, optional) and records kept.
    const about = make('fieldset', 'biz-step');
    about.dataset.step = 'about';
    about.append(make('legend', '', 'About your business'));
    const turnoverLabel = make('label', 'stack', 'Yearly turnover in ₹ (optional)');
    const turnoverInput = make('input');
    Object.assign(turnoverInput, { name: 'turnover_inr', inputMode: 'numeric', placeholder: 'e.g. 2,00,00,000 for ₹2 crore',
      value: prof.turnover_inr ? plain.format(prof.turnover_inr) : '' });   // FIX-M1: 2,00,00,000 not 20000000
    turnoverLabel.append(turnoverInput);
    about.append(turnoverLabel, make('p', 'hint', 'Leave it empty if you prefer not to say.'));
    about.append(make('p', '', questions.records_question.question));
    const recordList = make('div', 'biz-choices');
    for (const choice of questions.records_question.choices) recordList.append(radio('records', choice.value, choice.label, prof.records_band === choice.value));
    recordList.append(radio('records', '', 'Not sure', !prof.records_band));
    about.append(recordList);
    holder.append(about);
    // The loss sizes follow the turnover (Small 0.5%, Medium 2%, Large 5%): save it at once and redraw the size words.
    turnoverInput.addEventListener('change', async () => {
      const saved = await sendJson('/api/v2/profile', 'PUT', { turnover_inr: turnoverInput.value.trim() || null });
      if (saved.ok === false) return;
      const fresh = await getJson('/api/v2/business/questions');
      wizard.sizes = fresh.sizes;
      for (const span of holder.querySelectorAll('span[data-size]')) {
        const size = fresh.sizes.find(item => item.key === span.dataset.size);
        if (size) span.textContent = `${size.label}: ${size.words}`;
      }
    });
    for (const question of questions.questions) {
      const step = make('fieldset', 'biz-step');
      step.dataset.step = question.id;
      step.append(make('legend', '', question.question));
      if (question.hint) step.append(make('p', 'hint', question.hint));
      const list = make('div', 'biz-choices');
      for (const choice of question.choices) list.append(radio(`q-${question.id}`, choice.value, choice.label, choice.value === 'no'));
      step.append(list);
      const loss = lossBlock(question.id, question.default_size);
      step.append(loss);
      list.addEventListener('change', () => { loss.hidden = step.querySelector(`[name="q-${question.id}"]:checked`).value === 'no'; });
      holder.append(step);
    }
    steps = [...holder.querySelectorAll('.biz-step')];
    show(0);
  }

  function show(index) {
    current = Math.max(0, Math.min(index, steps.length - 1));
    steps.forEach((step, i) => { step.hidden = i !== current; });
    q('#biz-step-count').textContent = `Question ${current + 1} of ${steps.length}`;
    q('#biz-back').disabled = current === 0;
    q('#biz-next').hidden = current === steps.length - 1;
    q('#biz-finish').hidden = current !== steps.length - 1;
    steps[current].querySelector('input')?.focus();
  }

  function collect() {
    const form = q('#biz-wizard');
    const answers = {};
    const losses = {};
    for (const question of wizard.questions) {
      const value = form.querySelector(`[name="q-${question.id}"]:checked`)?.value || 'no';
      answers[question.id] = value;
      if (value === 'no') continue;
      const loss = form.querySelector(`[name="loss-${question.id}"]:checked`)?.value || 'unsure';
      losses[question.id] = loss === 'custom' ? { custom: form.querySelector(`[name="amount-${question.id}"]`).value } : loss;
    }
    const about = {
      turnover_inr: form.querySelector('[name="turnover_inr"]').value.trim() || null,
      records_band: form.querySelector('[name="records"]:checked')?.value || null,
    };
    return { answers, losses, about };
  }

  async function finish(event) {
    event.preventDefault();
    const out = q('#biz-result');
    const { answers, losses, about } = collect();
    const button = q('#biz-finish');
    button.disabled = true;
    button.textContent = 'Saving…';   // FIX-M1: visible feedback while it saves
    setMessage(out, 'is-busy', 'Saving…');
    const profileResult = await sendJson('/api/v2/profile', 'PUT', about);
    const result = await call('/api/v2/business/wizard', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answers, losses }) });
    button.disabled = false;
    button.textContent = 'Add to my business';
    out.replaceChildren();
    if (!result.ok || profileResult.ok === false) {
      out.className = 'import-result is-error';
      for (const text of [...errorsOf(profileResult.ok === false ? profileResult : {}), ...errorsOf(result)]) out.append(make('p', '', text));
      return;
    }
    out.className = 'import-result is-ok';
    out.append(make('p', '', result.created.length ? `Added ✓ ${result.created.join(', ')}. They are in your list below.` : 'Nothing new to add.'));
    for (const text of result.warnings || []) out.append(make('p', 'hint', text));
    q('#biz-wizard').hidden = true;
    q('#biz-start').hidden = false;
    changed();
  }

  document.addEventListener('DOMContentLoaded', async () => {
    if (!q('#biz-start')) { loadSummary(); return; }   // BLANK-5: this screen is emptied for a redesign (the Dashboard part still loads)
    q('#biz-start').addEventListener('click', async () => {
      q('#biz-result').replaceChildren();
      await buildWizard();
      q('#biz-start').hidden = true;
      q('#biz-wizard').hidden = false;
      show(0);
    });
    q('#biz-back').addEventListener('click', () => show(current - 1));
    q('#biz-next').addEventListener('click', () => show(current + 1));
    q('#biz-wizard').addEventListener('submit', finish);
    for (const key of TABS) q(`#biz-tab-${key}`).addEventListener('click', () => pickTab(key));
    q('#biz-tab-quick').parentElement.addEventListener('keydown', event => {   // arrow keys move between tabs
      const index = TABS.findIndex(key => q(`#biz-tab-${key}`).getAttribute('aria-selected') === 'true');
      if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
        event.preventDefault();
        pickTab(TABS[(index + (event.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length], true);
      }
    });
    q('#biz-manual').addEventListener('submit', saveManual);
    q('#biz-manual').addEventListener('change', event => {
      const name = event.target.name;
      if (name === 'loss') {
        lossTouched = true;
        if (!importanceTouched && !editing && TIER_BY_SIZE[event.target.value]) q('#biz-manual').elements.importance.value = TIER_BY_SIZE[event.target.value];
      }
      if (name === 'asset_type') typeTouched = true;
      if (name === 'importance') importanceTouched = true;
      if (name === 'vendor' || name === 'product') refreshPicker(name);
    });
    for (const name of ['vendor', 'product']) q('#biz-manual').elements[name].addEventListener('input', () => refreshPicker(name));
    q('#biz-manual').elements.amount.addEventListener('focus', () => { q('#biz-manual').querySelector('input[name="loss"][value="custom"]').checked = true; lossTouched = true; });
    q('#biz-manual-cancel').addEventListener('click', () => { resetManual(); q('#biz-manual-result').replaceChildren(); });
    try { sizes = (await getJson('/api/v2/business/questions')).sizes; } catch { sizes = []; }
    loadCatalog();
    loadSummary();
    loadBusiness();
  });
  for (const name of ['crq:inventory-changed', 'crq:assessment-saved']) {
    document.addEventListener(name, () => { loadSummary(); loadBusiness(); });
  }
})();
