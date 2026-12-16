// MB-1 / WF-1: the My Business screen (wireframe "Web app · My Business", with the Threat check folded into each
// row's Details). The systems table (name, type, version, on the internet, importance, check result, Details /
// Edit / Delete), "Add a system" (MB-2: a searchable Software list -> Version list newest first with out-of-support
// marks, or typed; then importance, internet, kind and cost dropdowns), "Answer simple questions" and "Upload a CSV" (upload.js runs the import).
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

  // deep test: the app's version and the web server's version are two labelled values, never one number next to the
  // app's name ("Moodle — version not given · runs on Apache HTTP Server 2.4.63")
  const SERVER_WORDS = ['apache http server', 'httpd', 'nginx', 'tomcat', 'jetty', 'iis', 'internet information services',
                        'lighttpd', 'litespeed', 'openresty', 'caddy', 'gunicorn', 'node.js', 'php'];
  const isServer = software => SERVER_WORDS.some(word => softwareName(software).toLowerCase().includes(word));
  function versionWords(list) {
    if (!list.length) return '—';
    const servers = list.filter(isServer);
    const apps = list.filter(s => !isServer(s));
    if (!servers.length || !apps.length) return list.length === 1 ? (list[0].version || 'version not given')
      : list.map(s => `${softwareName(s)} ${s.version || '— version not given'}`).join(' · ');
    const app = apps.map(s => `${softwareName(s)} — ${s.version || 'version not given'}`).join(' · ');
    const server = servers.map(s => `${softwareName(s)}${s.version ? ` ${s.version}` : ''}`).join(', ');
    return `${app} · runs on ${server}`;
  }

  // ---------- threat status in a few words (from the Threat check data: NVD, EPSS, CISA KEV, end-of-life) ----------
  function threatOf(check) {
    if (!check) return ['is-muted', 'Not checked yet'];
    if (check.kev) return ['is-bad', 'Actively attacked'];
    switch (check.status) {
      case 'problems': return ['is-bad', 'Update available'];
      case 'out_of_support': return ['is-bad', 'Out of support'];
      case 'checked_ok': case 'managed': return ['is-good', 'OK'];
      case 'version_needed': return [(check.risky_unknown || []).length ? 'is-bad' : 'is-warn', 'Version needed'];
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
    const version = make('td', 'mb-version', versionWords(asset.software));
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
    if (questions && questions.sizes) { sizes = questions.sizes; fillCosts(); }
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

  // ---------- Software -> Version picker (offline catalog; anything else can be typed) ----------
  function entryFor(vendor, product) {
    const fits = catalog.filter(item => same(item.product, product) && (!vendor || same(item.vendor, vendor)));
    return fits.length === 1 ? fits[0] : null;
  }

  // version order: newest first. "11" > "10" > "8.1" > "8"; "2.10" > "2.9"; "2012 R2" > "2012"; "22H2" > "2004" > "1909".
  // The same rule as version_key() in scripts/build_catalog_versions.py (a test checks both agree on the catalog).
  const NAMED = { xp: [5, 1], vista: [6, 0], rtm: [0], x: [10], xi: [11], dc: [2015], se: [2025] };
  function versionKey(version) {
    const text = String(version).trim().toLowerCase();
    if (NAMED[text]) return NAMED[text];
    const halves = text.replace(/(\d{2})h([12])/g, (_, year, half) => String(Number(year) * 100 + (half === '1' ? 4 : 10)));
    const numbers = (halves.match(/\d+/g) || []).map(Number);
    return numbers.length ? numbers : [-1];
  }
  function versionCompare(a, b) {   // newest first
    const x = versionKey(a);
    const y = versionKey(b);
    for (let i = 0; i < Math.max(x.length, y.length); i += 1) {
      if (i >= x.length) return 1;
      if (i >= y.length) return -1;
      if (x[i] !== y[i]) return y[i] - x[i];
    }
    return 0;
  }
  const newestFirst = versions => [...versions].sort(versionCompare);
  window.CRQ_versions = { newestFirst };

  const OTHER_ITEM = { other: true };
  const VERSION_UNKNOWN = '__unknown';
  const VERSION_OTHER = '__other';
  const label = item => (item.other ? OTHER : (same(item.vendor, item.product) ? item.product : `${item.vendor} — ${item.product}`));
  const words = text => text.toLowerCase().split(/[^a-z0-9+.#]+/).filter(Boolean);
  let chosen = null;     // the catalog entry, OTHER_ITEM, or null
  let shown = [];
  let active = -1;

  // prefix search: product name first, then company name, then any word ("win" finds "Microsoft — Windows")
  function matches(typed) {
    const text = typed.trim().toLowerCase();
    const byName = (x, y) => label(x).localeCompare(label(y));
    if (!text) return [...catalog].sort(byName);
    const ranked = [[], [], []];
    for (const item of catalog) {
      const product = item.product.toLowerCase();
      const vendor = item.vendor.toLowerCase();
      if (product.startsWith(text)) ranked[0].push(item);
      else if (vendor.startsWith(text) || `${vendor} ${product}`.startsWith(text)) ranked[1].push(item);
      else if ([...words(vendor), ...words(product)].some(word => word.startsWith(text))) ranked[2].push(item);
    }
    return ranked.flatMap(group => group.sort(byName));
  }
  const swInput = () => q('#mb-sw-input');
  function setActive(index) {
    const list = q('#mb-sw-list');
    const options = list.querySelectorAll('[role=option]');
    active = Math.max(-1, Math.min(index, options.length - 1));
    options.forEach((option, i) => option.setAttribute('aria-selected', String(i === active)));
    if (active >= 0) {
      swInput().setAttribute('aria-activedescendant', options[active].id);
      options[active].scrollIntoView({ block: 'nearest' });
    } else swInput().removeAttribute('aria-activedescendant');
  }
  function openList() {
    const list = q('#mb-sw-list');
    shown = [...matches(swInput().value), OTHER_ITEM];
    const rows = shown.map((item, i) => {
      const row = make('li', item.other ? 'combo-opt combo-other' : 'combo-opt');
      row.id = `mb-sw-opt-${i}`;
      row.setAttribute('role', 'option');
      row.setAttribute('aria-selected', 'false');
      if (item.other || same(item.vendor, item.product)) row.textContent = label(item);
      else {
        const text = make('span');
        text.append(make('span', 'combo-vendor', `${item.vendor} — `), make('span', 'combo-product', item.product));
        row.append(text);
      }
      row.addEventListener('pointerdown', event => event.preventDefault());   // keep the typing box focused
      row.addEventListener('click', () => choose(item));
      return row;
    });
    if (shown.length === 1) rows.unshift(Object.assign(make('li', 'combo-empty', 'Nothing starts with that. Pick "Other" to type it.'), { role: 'presentation' }));
    list.replaceChildren(...rows);
    list.hidden = false;
    swInput().setAttribute('aria-expanded', 'true');
    setActive(swInput().value.trim() ? 0 : -1);
  }
  function closeList() {
    q('#mb-sw-list').hidden = true;
    swInput().setAttribute('aria-expanded', 'false');
    swInput().removeAttribute('aria-activedescendant');
    active = -1;
  }

  const todayIso = () => new Date().toISOString().slice(0, 10);
  const endedOn = (entry, version) => (entry && entry.eol && entry.eol[version] && entry.eol[version] < todayIso() ? entry.eol[version] : '');
  function fillVersions() {
    const box = q('#mb-version');
    const options = [];
    const add = (value, text) => { const option = make('option', '', text); option.value = value; options.push(option); };
    if (!chosen) add('', 'Pick the software first');
    else {
      const entry = chosen.other ? null : chosen;
      const versions = entry ? newestFirst(entry.versions) : [];
      add('', versions.length ? 'Choose the version…' : 'Choose…');
      for (const version of versions) add(version, endedOn(entry, version) ? `${version} — out of support` : version);
      add(VERSION_UNKNOWN, UNKNOWN_VERSION);
      add(VERSION_OTHER, 'Other version (type it)');
    }
    box.replaceChildren(...options);
    box.disabled = !chosen;
    versionPicked();
  }
  function versionPicked() {
    const value = q('#mb-version').value;
    const ended = chosen && !chosen.other ? endedOn(chosen, value) : '';
    q('#mb-version-note').hidden = !ended;
    q('#mb-version-why').textContent = ended ? `No security fixes since ${ended}. Plan an upgrade.` : '';
    q('#mb-version-other').hidden = value !== VERSION_OTHER;
    if (value === VERSION_OTHER) q('#mb-manual').elements.other_version.focus();
  }
  function choose(item) {
    chosen = item;
    swInput().value = label(item);
    closeList();
    q('#mb-sw-other').hidden = !item.other;
    fillVersions();
    if (item.other) q('#mb-manual').elements.other_software.focus();
    else q('#mb-version').focus();
  }
  function typing() {
    if (chosen) {
      chosen = null;
      q('#mb-sw-other').hidden = true;
      fillVersions();
    }
    openList();
  }
  function comboKeys(event) {
    const list = q('#mb-sw-list');
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (list.hidden) { openList(); if (event.key === 'ArrowUp') setActive(shown.length - 1); return; }
      setActive(event.key === 'ArrowDown' ? Math.min(active + 1, shown.length - 1) : Math.max(active - 1, 0));
    } else if (event.key === 'Enter') {
      if (!list.hidden && active >= 0) { event.preventDefault(); choose(shown[active]); }
      else if (!list.hidden) event.preventDefault();
    } else if (event.key === 'Escape') {
      if (!list.hidden) { event.preventDefault(); closeList(); }
    }
  }
  function comboBlur() {
    closeList();
    if (chosen) return;
    const typed = swInput().value.trim();
    const exact = typed && catalog.filter(item => same(label(item), typed) || same(item.product, typed) || same(`${item.vendor} ${item.product}`, typed));
    if (exact && exact.length === 1) choose(exact[0]);
  }
  function fillKinds() {
    const kinds = [...new Set(Object.values(TYPE_BY_CATEGORY))].sort((a, b) => (a === 'Other') - (b === 'Other') || a.localeCompare(b));
    q('#mb-kind').append(...kinds.map(kind => Object.assign(make('option', '', kind), { value: kind })));
  }
  function fillCosts() {
    const box = q('#mb-cost');
    const keep = box.value;
    const first = box.options[0];
    box.replaceChildren(first, ...sizes.map(size => Object.assign(make('option', '', `${size.label}: ${size.words}`), { value: size.key })));
    box.value = keep;
  }
  function resetManual() {
    const form = q('#mb-manual');
    form.reset();
    chosen = null;
    q('#mb-sw-other').hidden = true;
    fillVersions();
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
    if (!chosen) { setMessage(out, 'is-error', 'Pick the software from the list (or "Other / not in list" at the bottom).'); swInput().focus(); return; }
    const entry = chosen.other ? null : chosen;
    const vendor = entry ? entry.vendor : '';
    const product = entry ? entry.product : form.elements.other_software.value.trim();
    if (!product) { setMessage(out, 'is-error', 'Type the software name.'); form.elements.other_software.focus(); return; }
    let version = form.elements.version.value;
    if (version === VERSION_OTHER) version = form.elements.other_version.value.trim();
    else if (version === VERSION_UNKNOWN) version = '';
    const tier = form.elements.importance.value;
    if (!tier) { setMessage(out, 'is-error', 'Choose how important it is.'); form.elements.importance.focus(); return; }
    const category = entry ? entry.category : '';
    const net = form.elements.internet.value;
    let loss = lossFor(tier);
    const size = sizes.find(s => s.key === form.elements.cost.value);
    if (size) loss = { loss_low_inr: Math.round(size.likely_inr * 0.25 * 100) / 100, loss_likely_inr: size.likely_inr, loss_high_inr: size.likely_inr * 3 };
    const body = {
      name: uniqueName(softwareName({ vendor, product })), asset_type: form.elements.kind.value || TYPE_BY_CATEGORY[category] || 'Other',
      criticality_tier: tier, internet_facing: net === 'yes' || (net !== 'no' && ONLINE.has(category)), owner: null, ...loss,
      software: [{ vendor: vendor || null, product, version: version || null }],
    };
    const button = q('#mb-manual-save');
    saving = true;
    button.disabled = true;
    button.textContent = 'Adding…';
    const result = await sendJson('/api/inventory/assets', 'POST', body);
    saving = false;
    button.disabled = false;
    button.textContent = 'Add';
    if (!result.ok) { setMessage(out, 'is-error', errorText(result)); return; }
    resetManual();
    setMessage(out, 'is-ok', `Added ${body.name} ✓ It is now in your list.`);
    changed();
  }

  // ---------- Edit: version and importance ----------
  // deep test: Edit uses the same version dropdown as "Add manually" (newest first, out-of-support tag,
  // I don't know, Other version), one per program on the system (e.g. Moodle and the Apache it runs on)
  function versionField(software, index) {
    const entry = entryFor(software.vendor, software.product) || catalog.find(item => same(item.product, software.product)) || null;
    const versions = entry ? newestFirst(entry.versions) : [];
    const wrap = make('div', 'stack-6');
    const field = make('div', 'field');
    const id = `mb-edit-version-${index}`;
    const label = make('label', '', `${softwareName(software)} version`);
    label.htmlFor = id;
    const box = make('select');
    box.id = id;
    box.dataset.index = String(index);
    const add = (value, text) => { const option = make('option', '', text); option.value = value; box.append(option); };
    add(VERSION_UNKNOWN, UNKNOWN_VERSION);
    for (const version of versions) add(version, endedOn(entry, version) ? `${version} — out of support` : version);
    add(VERSION_OTHER, 'Other version (type it)');
    const current = software.version || '';
    if (!current) box.value = VERSION_UNKNOWN;
    else if (versions.includes(current)) box.value = current;
    else box.value = VERSION_OTHER;
    const other = make('label', 'field');
    other.append('Type the version ');
    const input = make('input');
    Object.assign(input, { maxLength: 100, autocomplete: 'off', placeholder: 'e.g. 6.4.2', value: versions.includes(current) ? '' : current });
    input.dataset.other = String(index);
    other.append(input);
    const note = make('span', 'mb-version-note');
    const shown = () => {
      other.hidden = box.value !== VERSION_OTHER;
      const ended = entry ? endedOn(entry, box.value) : '';
      note.hidden = !ended;
      note.replaceChildren(make('span', 'pill pill-peach', 'Out of support'), ` No security fixes since ${ended}. Plan an upgrade.`);
    };
    box.addEventListener('change', () => { shown(); if (box.value === VERSION_OTHER) input.focus(); });
    field.append(label, box, note);
    wrap.append(field, other);
    shown();
    return wrap;
  }

  function editedVersion(form, index) {
    const box = form.querySelector(`#mb-edit-version-${index}`);
    if (!box || box.value === VERSION_UNKNOWN) return null;
    if (box.value === VERSION_OTHER) {
      const typed = form.querySelector(`[data-other="${index}"]`).value.trim();
      return typed && !same(typed, UNKNOWN_VERSION) ? typed : null;
    }
    return box.value;
  }

  function openEdit(asset) {
    editing = asset;
    q('#mb-edit-title').textContent = `Edit ${asset.name}`;
    q('#mb-edit-programs').replaceChildren(...asset.software.map(versionField));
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
    const software = editing.software.map((s, index) => ({ vendor: s.vendor, product: s.product, version: editedVersion(form, index) }));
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
    swInput().focus();
  }
  function openCsv() {
    const dialog = q('#mb-csv');
    if (window.CRQ.uploadFresh) window.CRQ.uploadFresh();
    if (!dialog.open) dialog.showModal();
  }

  document.addEventListener('DOMContentLoaded', async () => {
    const form = q('#mb-manual');
    form.addEventListener('submit', addManual);
    swInput().addEventListener('input', typing);
    swInput().addEventListener('focus', () => { if (!chosen) openList(); });
    swInput().addEventListener('click', () => { if (q('#mb-sw-list').hidden) openList(); });
    swInput().addEventListener('keydown', comboKeys);
    swInput().addEventListener('blur', comboBlur);
    q('#mb-version').addEventListener('change', versionPicked);
    fillKinds();
    q('#mb-edit-form').addEventListener('submit', saveEdit);
    q('#mb-edit-cancel').addEventListener('click', () => { editing = null; q('#mb-edit').close(); });
    for (const id of ['#mb-upload-open', '#mb-csv-open']) q(id).addEventListener('click', openCsv);
    for (const id of ['#mb-add-open', '#mb-picker-open']) q(id).addEventListener('click', openPicker);
    q('#mb-csv-close').addEventListener('click', () => q('#mb-csv').close());
    q('#mb-questions-open').addEventListener('click', openQuestions);
    q('#mb-questions-close').addEventListener('click', () => q('#mb-questions').close());
    q('#mb-questions-form').addEventListener('submit', saveQuestions);
    try { catalog = (await fetch('/static/catalog/software-catalog.json').then(r => r.json())).products || []; } catch { catalog = []; }
    if (!chosen) fillVersions();
  });
  document.addEventListener('crq:page', event => { if (event.detail === 'business') loadList(); });
  document.addEventListener('crq:inventory-changed', () => { if (window.CRQ.page() === 'business') loadList(); });
})();
