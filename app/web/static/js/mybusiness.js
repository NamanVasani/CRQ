// MB-1 / WF-1: the My Business screen. Three tabs, always visible, exactly one open: "Answer simple questions" (only
// the questions), "Pick from list" (Software -> Version -> Add, then an optional "Tell us more" pop-up) and "Upload Excel or CSV"
// (upload.js runs the import). Under the picker and the upload box: every system that came that way, in the ONE
// server-side priority order. No Edit here (upload the file again to change systems); "I don't use this" removes one (remove.js).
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

  // every call gives up after 20 seconds with a clear message, so nothing hangs
  async function call(url, options = {}) {
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), 20000);
    try {
      const response = await fetch(url, { ...options, signal: stop.signal });
      let data = {};
      try { data = await response.json(); } catch { data = {}; }
      if (response.status === 403) return { ok: false, errors: (data.errors && data.errors.length) ? data.errors : ['Your role can only look, not change things. Ask an owner.'] };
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

  // the Threat check, folded into the list: what the public threat data says about each program, in plain words
  function threatLines(asset) {
    const check = asset.check;
    const lines = [];
    if (!asset.software.length) lines.push('No software listed for this system yet: add its program and version in your Excel or CSV file and upload it again.');
    for (const row of (check && check.software) || []) {
      const name = `${row.software}${row.version ? ` ${row.version}` : ''}`;
      if (row.status === 'possible') {   // H3: only the beginning of the version is known
        lines.push(`${name}: you gave only the beginning of the version. Up to ${window.CRQ.plural(row.problems, 'known problem')} may apply${row.kev_possible ? `, ${row.kev_possible} of them used by attackers` : ''}, depending on the full number.`);
        if (row.eol && row.eol.eol_date) lines.push(`Its maker ${row.eol.state === 'ended' ? 'stopped' : 'stops'} security updates on ${longDate(row.eol.eol_date)}.`);
        continue;
      }
      if (row.problems) lines.push(`${name} has ${window.CRQ.plural(row.problems, 'known security problem')}.`);
      else lines.push(`${name}: ${row.label.replace(' – ', ', ')}.`);
      if (row.problems && row.unknown) lines.push(`${row.unknown} more could not be checked for this version.`);
      const chance = row.problems && row.epss_max ? Math.round(row.epss_max * 100) : 0;
      if (row.kev) lines.push(`Attackers worldwide are already using ${row.problems === 1 ? 'it' : row.kev === 1 ? 'one of them' : `${row.kev} of them`}.`);
      else if (row.problems) lines.push(`No known attacks use ${row.problems === 1 ? 'it' : 'them'} yet${chance ? `, but there is about a ${chance}% chance that attackers start in the next 30 days` : ''}.`);
      if (row.eol && row.eol.eol_date) lines.push(`Its maker ${row.eol.state === 'ended' ? 'stopped' : 'stops'} security updates on ${longDate(row.eol.eol_date)}.`);
    }
    return lines;
  }

  function longDate(iso) {
    const day = new Date(`${iso}T00:00:00`);
    return Number.isNaN(day.getTime()) ? iso : day.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  // the Action Plan's own first task for a system ("Update … to 2.4.62 or newer"), so both screens say the same thing
  let plan = new Map();
  async function loadPlan() {
    const summary = await window.CRQ.fresh('/api/v2/summary');
    if (!summary.ok) return;
    plan = new Map((summary.systems || []).filter(row => row.has_task).map(row => [row.id, row.main_fix]));
    for (const box of document.querySelectorAll('.todo-box')) fillTodo(box);
  }
  function fillTodo(box) {
    const task = plan.get(box.dataset.assetId);
    box.replaceChildren(make('span', 'eyebrow', 'What to do'), make('span', '', task || box.dataset.advice));
    if (!task) return;
    const link = make('a', 'link-strong', 'Show me how');
    link.href = `#actions?system=${encodeURIComponent(box.dataset.assetId)}`;
    box.append(link);
  }

  function detailsRow(asset) {
    const row = make('tr', 'row-details');
    row.hidden = true;
    const cell = make('td');
    cell.colSpan = 4;
    const box = make('div', 'threat');
    const list = make('ul');
    for (const line of threatLines(asset)) list.append(make('li', '', line));
    box.append(list);
    // CERT-In (Govt. of India) notes that match this system: title, severity and the official note
    for (const note of asset.certin || []) {
      const line = make('p', 'certin-line');
      line.append(make('span', 'pill pill-peach', `CERT-In ${note.severity}`), ' ',
        `${note.title} (${longDate(note.date)})${note.label === 'possible' ? '. This may be about your version: please check it' : ''}. ${note.fix} `);
      const link = make('a', '', `Official note ${note.civn_id}`);
      link.href = note.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      line.append(link);
      box.append(line);
    }
    if (asset.check && asset.check.advice) {
      const todo = make('div', 'todo-box');
      todo.dataset.assetId = asset.id;
      todo.dataset.advice = asset.check.advice;
      fillTodo(todo);
      box.append(todo);
    }
    cell.append(box);
    row.append(cell);
    return row;
  }


  function drawRow(asset) {
    const row = make('tr', 'mb-row');
    row.dataset.assetId = asset.id;
    const first = asset.software[0];
    const name = make('td', 'strong mb-name', asset.name);
    if (first && softwareName(first) !== asset.name) name.title = softwareName(first);
    const version = make('td', 'mb-version', versionWords(asset.software));
    version.dataset.label = 'Version';
    const tier = make('td', 'mb-tier');
    tier.dataset.label = 'How important';
    tier.append(window.CRQ.tierPill(asset.criticality_tier));
    const status = make('td');
    status.dataset.label = 'Threat status';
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
    if ((asset.certin || []).length) {
      const tag = make('span', 'pill pill-orange certin-tag', 'CERT-In');
      tag.title = asset.certin.map(n => `${n.severity}: ${n.title}`).join('\n');
      name.append(' ', tag);
    }
    const actions = make('div', 'mb-actions');
    actions.append(toggle);
    if (mayChange) actions.append(window.CRQ.removeButton(asset));
    name.append(actions);
    row.append(name, version, tier, status);
    return [row, details];
  }

  // Pick from list / Upload Excel or CSV: under each box, every system that came that way (asset "source": "manual" from the
  // picker, "imported" from a CSV), in the same server-side priority order as the full list
  const PATH_LISTS = {
    pick: { source: 'manual', title: 'Systems you added from the list', empty: 'Nothing added from the list yet. Choose your software above and press Add.' },
    csv: { source: 'imported', title: 'Systems from your files', empty: 'No systems from a file yet. Choose your file above and press Import.' },
  };
  function drawPathList(name) {
    const spec = PATH_LISTS[name];
    const mine = assets.filter(asset => asset.source === spec.source);
    q(`#mb-${name}-count`).textContent = `${spec.title} (${mine.length})`;
    const empty = q(`#mb-${name}-empty`);
    empty.textContent = spec.empty;
    empty.hidden = mine.length > 0;
    q(`#mb-${name}-table`).hidden = mine.length === 0;
    q(`#mb-${name}-rows`).replaceChildren(...mine.flatMap(drawRow));
  }

  // ---------- the three tabs (always visible; exactly one open) ----------
  // The page opens on the server's "default_tab": the way this business added systems most recently (audit log),
  // or "Answer simple questions" when there are none. A tab the user clicks stays open until they leave the page.
  let path = '';
  let picked = false;
  function showPath(name) {
    path = name;
    for (const tab of document.querySelectorAll('#mb-tabs .tab')) tab.setAttribute('aria-selected', String(tab.dataset.path === name));
    q('#mb-path-questions').hidden = name !== 'questions';
    q('#mb-path-pick').hidden = name !== 'pick';
    q('#mb-path-csv').hidden = name !== 'csv';
  }
  const OPEN = { questions: () => openQuestions(), pick: () => openPicker(), csv: () => openCsv() };

  // the next step, always in view once there is at least one system (however it was added)
  function drawNext() {
    q('#mb-next').hidden = !assets.length;
    q('#mb-next-text').textContent = `You have ${window.CRQ.plural(assets.length, 'system')} in CRQ. CRQ checks ${assets.length === 1 ? 'it' : 'them'} every night.`;
  }

  let run = 0;
  let mayChange = false;   // a viewer has no "I don't use this"
  async function loadList() {
    const mine = ++run;
    const [data, questions, may] = await Promise.all([window.CRQ.getJson('/api/inventory'), window.CRQ.getJson('/api/v2/business/questions'), window.CRQ.canChange()]);
    if (mine !== run) return;
    mayChange = may;
    if (questions && questions.sizes) { sizes = questions.sizes; fillCosts(); }
    if (questions && questions.questions) wizard = questions;
    if (picked && path === 'questions' && wizard && !document.querySelector('#mb-questions-list select')) openQuestions();
    if (!data || !data.assets) {
      for (const name of Object.keys(PATH_LISTS)) q(`#mb-${name}-count`).textContent = 'Could not load your list. Check your internet connection and reload the page.';
      if (!picked) OPEN.questions();
      return;
    }
    assets = data.assets;
    Object.keys(PATH_LISTS).forEach(drawPathList);
    drawNext();
    if (assets.length) loadPlan();
    const wanted = location.hash.includes('?list') ? listTab() : '';
    if (!picked) OPEN[wanted || (data.default_tab in OPEN ? data.default_tab : 'questions')]();
    const checking = assets.some(asset => asset.check && asset.check.software.some(row => row.status === 'checking'));
    window.CRQ.again(checking, () => { if (!document.querySelector('.mb-check[aria-expanded=true]')) loadList(); else window.CRQ.again(true, loadList); });
  }

  // ---------- Software -> Version picker (offline catalog; anything else can be typed) ----------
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
  // M13: "7zip" finds 7-Zip and "server 2012" finds Windows Server 2012: every typed word must fit, in any order and
  // without caring about spaces or dashes; one wrong, missing or extra letter is forgiven in words of 5 letters and more
  const squash = text => text.toLowerCase().replace(/[^a-z0-9]+/g, '');
  function near(a, b) {
    if (Math.abs(a.length - b.length) > 1) return false;
    let i = 0;
    while (i < a.length && a[i] === b[i]) i += 1;
    const [x, y] = [a.slice(i), b.slice(i)];
    return x.slice(1) === y.slice(1) || x === y.slice(1) || x.slice(1) === y || (x[0] === y[1] && x[1] === y[0] && x.slice(2) === y.slice(2));
  }
  function loose(text) {
    const typedWords = words(text);
    const whole = squash(text);
    return catalog.filter(item => {
      const name = `${item.vendor} ${item.product}`;
      if (whole.length >= 3 && (squash(name).includes(whole) || (item.aliases || []).some(alias => squash(alias).startsWith(whole)))) return true;
      const have = [...words(name), ...(item.aliases || []).flatMap(words)];
      const numbers = item.versions.flatMap(version => words(String(version)));
      return typedWords.every(word => have.some(h => h.startsWith(word)) || (/^\d/.test(word) && numbers.includes(word))
        || (word.length >= 5 && have.some(h => near(word, h))));
    });
  }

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
    const found = ranked.flatMap(group => group.sort(byName));
    const exact = item => squash(`${item.vendor} ${item.product}`).includes(squash(text)) ? 0 : 1;   // "server 2012": Windows Server 2012 before SQL Server
    return found.length ? found : loose(text).sort((x, y) => exact(x) - exact(y) || byName(x, y));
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
    if (shown.length === 1) rows.unshift(Object.assign(make('li', 'combo-empty', 'Not in the list. Pick "Other" below to add it with the name you typed.'), { role: 'presentation' }));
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
      // H3: "6.8" next to "6.8.13" is only the beginning of a version: say so before it is chosen
      const rough = version => versions.some(other => other.startsWith(`${version}.`) || other.startsWith(`${version}-`));
      for (const version of versions) {
        add(version, `${version}${rough(version) ? ' (full number not known)' : ''}${endedOn(entry, version) ? ' — out of support' : ''}`);
      }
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
    const typed = swInput().value.trim();
    chosen = item;
    if (item.other && typed && !same(typed, OTHER)) q('#mb-manual').elements.other_software.value = typed;   // M13: never thrown away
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
  let pending = null;   // the picked software, waiting for the optional "Tell us more" answers
  function addManual(event) {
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
    setMessage(out, '', '');
    pending = { vendor, product, version, category: entry ? entry.category : '' };
    const more = q('#mb-more-form');
    more.reset();
    setMessage(q('#mb-more-result'), '', '');
    q('#mb-more').showModal();
  }

  // Save: the owner's answers; Skip: Medium, Not sure, the type from the catalog and the default size
  async function saveMore(useAnswers) {
    if (!pending || saving) return;
    const form = q('#mb-more-form');
    const { vendor, product, version, category } = pending;
    const tier = useAnswers ? form.elements.importance.value || 'medium' : 'medium';
    const net = useAnswers ? form.elements.internet.value : 'unsure';
    let loss = lossFor(tier);
    const size = useAnswers ? sizes.find(s => s.key === form.elements.cost.value) : null;
    if (size) loss = { loss_low_inr: Math.round(size.likely_inr * 0.25 * 100) / 100, loss_likely_inr: size.likely_inr, loss_high_inr: size.likely_inr * 3 };
    const body = {
      name: uniqueName(softwareName({ vendor, product })), asset_type: (useAnswers && form.elements.kind.value) || TYPE_BY_CATEGORY[category] || 'Other',
      criticality_tier: tier, internet_facing: net === 'yes' || (net !== 'no' && ONLINE.has(category)), owner: null, ...loss,
      software: [{ vendor: vendor || null, product, version: version || null }],
    };
    const buttons = [q('#mb-more-save'), q('#mb-more-skip')];
    saving = true;
    buttons.forEach(button => { button.disabled = true; });
    const result = await sendJson('/api/inventory/assets', 'POST', body);
    saving = false;
    buttons.forEach(button => { button.disabled = false; });
    if (!result.ok) { setMessage(q('#mb-more-result'), 'is-error', errorText(result)); return; }
    q('#mb-more').close();
    pending = null;
    resetManual();
    setMessage(q('#mb-manual-result'), 'is-ok', `Added ${body.name} ✓ It is in your list below. Add the next one, or press "See what to fix first" at the top.`);
    changed();
  }

  // ---------- Answer simple questions (the business wizard) ----------
  function openQuestions() {
    const list = q('#mb-questions-list');
    setMessage(q('#mb-questions-result'), '', '');
    if (!wizard) list.replaceChildren(make('p', 'empty', 'Loading the questions…'));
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
    showPath('questions');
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
    picked = true;
    const added = (result.created || []).length;
    const known = (result.skipped || []).length;   // a system with that name is already in the list: it is not changed
    setMessage(out, added ? 'is-ok' : 'is-error', `${added ? `${window.CRQ.plural(added, 'system')} added ✓ (${result.created.join(', ')}).` : 'Nothing was added.'}`
      + (known ? ` Already in your list, so not changed: ${result.skipped.join(', ')}.` : ''));
    if (!added) return;
    changed();
  }

  // M2: "See my systems" opens the tab that has the systems, not the questions
  function listTab() {
    const count = name => assets.filter(asset => asset.source === PATH_LISTS[name].source).length;
    return count('csv') > count('pick') ? 'csv' : count('pick') ? 'pick' : '';
  }

  function openPicker() {
    showPath('pick');
  }
  function openCsv() {
    if (window.CRQ.uploadFresh) window.CRQ.uploadFresh();
    showPath('csv');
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
    q('#mb-more-save').addEventListener('click', () => saveMore(true));
    q('#mb-more-skip').addEventListener('click', () => saveMore(false));
    q('#mb-more').addEventListener('cancel', () => { pending = null; });
    for (const tab of document.querySelectorAll('#mb-tabs .tab')) {
      tab.addEventListener('click', () => { picked = true; OPEN[tab.dataset.path](); });
    }
    q('#mb-questions-form').addEventListener('submit', saveQuestions);
    document.addEventListener('crq:upload-saved', () => { picked = true; showPath('csv'); loadList(); });
    try { catalog = (await fetch('/static/catalog/software-catalog.json').then(r => r.json())).products || []; } catch { catalog = []; }
    if (!chosen) fillVersions();
  });
  document.addEventListener('crq:page', event => { if (event.detail === 'business') { picked = false; loadList(); } });
  document.addEventListener('crq:inventory-changed', () => { if (window.CRQ.page() === 'business') { picked = true; loadList(); } });   // the open tab stays open
})();
