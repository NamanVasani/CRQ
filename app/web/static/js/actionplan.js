// WF-1 Action Plan (wireframe "Web app · Action Plan"): risk now → risk when all tasks are done (POST /api/v2/whatif),
// tasks done so far, each task with cost, time, one "Fixing this lowers your yearly risk by about ₹X" line (the
// server's saved_inr, from the same calculation as the Dashboard), why, steps and Mark done (PUT /api/v2/actions/done).
// merge-habits: the staff habits are tasks here too (system tasks first, then habits); Mark done saves the same
// habit answer as before.
'use strict';

(() => {
  const { q, make, fresh, memo, sendJson, rupees, errorText, say, plural, problem } = window.CRQ;
  const FIRST_SYSTEMS = 10;       // the rest waits behind "Show N more systems"
  const open = new Set();         // what the owner unfolded stays unfolded when the list is drawn again
  let target = '';                // #actions?system=ID (from Alerts and the Dashboard): open and show that system

  const chip = (text, extra = '') => make('span', `chip ${extra}`.trim(), text);
  function costText(task) { return task.cost_inr ? `Cost: about ${rupees(task.cost_inr)}` : 'Cost: Free'; }
  function timeText(task) { return `Time: ${(task.time || '').replace(/^about /, '')}`; }

  function stepsList(task) {
    const list = make('ol', 'task-steps');
    for (const step of task.steps || []) list.append(make('li', '', step));
    return list;
  }

  async function mark(task, done, button) {
    button.disabled = true;
    button.textContent = done ? 'Saving…' : 'Undoing…';
    const result = await sendJson('/api/v2/actions/done', 'PUT', { key: task.key, done });
    if (!result.ok) {
      button.disabled = false;
      button.textContent = done ? 'Mark done' : 'Done ✓';
      say(q('#ap-message'), 'error', errorText(result));
      return;
    }
    say(q('#ap-message'), 'ok', done ? `Done: ${task.task} ✓${task.saved_inr > 0 ? ' Your risk is updated.' : ''}` : `${task.task} is back on your list.`);
    document.dispatchEvent(new Event('crq:risk-changed'));
    loadPlan();
  }

  // mark-done-confirm-version: an update (or "find the version") is done only when the owner tells CRQ the new
  // version. The pop-up offers the same newest-first list as Add manually, plus "Other version"; CRQ checks it and the
  // ₹ drops only when it is really safe. "I'll check later" closes it and changes nothing.
  const OTHER = '__other__';
  let picking = null;
  const vq = id => q(`#ap-version-${id}`);

  function pickedVersion() {
    return vq('pick').value === OTHER ? vq('other').value.trim() : vq('pick').value;
  }

  async function openPicker(task, button) {
    const pick = task.pick || {};
    picking = { task, button };
    const isChore = task.key.startsWith('version:');
    replacement = '';
    vq('title').textContent = isChore ? `Which version of ${pick.product || 'it'} do you have?` : 'Which version did you update to?';
    vq('help').textContent = isChore
      ? 'CRQ checks this version for known problems and updates your plan.'
      : `Now: ${pick.current || 'unknown'}.${task.target_version ? ` Safe: ${task.target_version}.` : ''} Your ₹ risk drops only when the new version is safe.`;
    vq('where').textContent = `Not sure? ${pick.where || ''}`;
    vq('save').textContent = isChore ? 'Save version' : 'Save and mark done';
    vq('anyway').hidden = true;
    say(vq('result'), '', '');
    const select = vq('pick');
    select.replaceChildren(make('option', '', 'Loading versions…'));
    vq('other-wrap').hidden = true;
    vq('other').value = '';
    q('#ap-version').showModal();
    // H1: an upgrade can end in another product (Windows 10 → Windows 11): the owner says which one first
    const products = !isChore && task.key.startsWith('upgrade:') ? (pick.replacements || []) : [];
    const product = vq('product');
    vq('product-wrap').hidden = !products.length;
    product.replaceChildren(...products.map(item => Object.assign(make('option', '', item.product), { value: item.entry_id })),
                            Object.assign(make('option', '', `Still ${pick.product || 'the same product'}, a newer version`), { value: '' }));
    await fillVersions(products.length ? products[0].entry_id : '');
  }

  let replacement = '';   // the catalogue id of the product that replaced the old one, '' = the same product
  async function fillVersions(entry) {
    replacement = entry;
    const pick = (picking && picking.task.pick) || {};
    const chosen = (pick.replacements || []).find(item => item.entry_id === entry);
    vq('pick-wrap').hidden = Boolean(chosen && chosen.cloud);   // a cloud service has no version to give
    vq('where').textContent = chosen ? (chosen.cloud ? `${chosen.product} is kept up to date by its provider, so there is no version to choose.`
      : `Not sure? ${chosen.where || 'Open it and look under Help → About.'}`) : `Not sure? ${pick.where || ''}`;
    vq('other-wrap').hidden = true;
    vq('anyway').hidden = true;
    const select = vq('pick');
    let versions = [];
    const id = entry || pick.entry_id;
    if (id && !(chosen && chosen.cloud)) {
      const newer = !entry && pick.current ? `?newer_than=${encodeURIComponent(pick.current)}` : '';
      const found = await window.CRQ.fresh(`/api/inventory/catalogue/${encodeURIComponent(id)}/versions${newer}`);
      if (!picking || replacement !== entry) return;   // changed again meanwhile
      const sort = (window.CRQ_versions || {}).newestFirst || (list => list);
      versions = sort(found.versions || []);
    }
    const options = [make('option', '', versions.length ? 'Choose the version…' : 'Choose…')];
    options[0].value = '';
    for (const version of versions) {
      const option = make('option', '', version === pick.current ? `${version} (what you have now)` : version);
      option.value = version;
      options.push(option);
    }
    const other = make('option', '', 'Other version (type it)');
    other.value = OTHER;
    options.push(other);
    select.replaceChildren(...options);
    if (!versions.length) { select.value = OTHER; vq('other-wrap').hidden = false; }
    select.focus();
  }

  async function saveVersion(anyway) {
    if (!picking) return;
    const pick = picking.task.pick || {};
    const cloud = (pick.replacements || []).some(item => item.entry_id === replacement && item.cloud);
    const version = cloud ? 'cloud' : pickedVersion();
    if (!version) { say(vq('result'), 'error', 'Choose the new version, or type it.'); return; }
    const buttons = [vq('save'), vq('anyway'), vq('later')];
    buttons.forEach(b => { b.disabled = true; });
    const result = await sendJson('/api/v2/actions/version', 'POST', { key: picking.task.key, version, save_anyway: anyway, replace_with: replacement || null });
    buttons.forEach(b => { b.disabled = false; });
    if (!result.ok) {
      say(vq('result'), 'error', errorText(result));
      vq('anyway').hidden = !(result.code === 'still_at_risk' || result.code === 'not_verified');
      return;
    }
    q('#ap-version').close();
    const saved = result.safe && result.saved > 0 ? ` Your yearly risk went down by ${rupees(result.saved)}.` : '';
    say(q('#ap-message'), result.safe ? 'ok' : 'error', `${result.message}${saved}`);
    picking = null;
    document.dispatchEvent(new Event('crq:risk-changed'));
    document.dispatchEvent(new Event('crq:inventory-changed'));
    loadPlan();
  }

  document.addEventListener('DOMContentLoaded', () => {
    vq('pick').addEventListener('change', () => {
      const other = vq('pick').value === OTHER;
      vq('other-wrap').hidden = !other;
      vq('anyway').hidden = true;
      if (other) vq('other').focus();
    });
    vq('product').addEventListener('change', () => fillVersions(vq('product').value));
    vq('other').addEventListener('input', () => { vq('anyway').hidden = true; });
    vq('save').addEventListener('click', () => saveVersion(false));
    vq('anyway').addEventListener('click', () => saveVersion(true));
    vq('later').addEventListener('click', () => { q('#ap-version').close(); });
    q('#ap-version').addEventListener('close', () => { if (picking) picking.button.focus(); picking = null; });
    vq('form').addEventListener('submit', event => { event.preventDefault(); saveVersion(false); });
  });

  // fix-8: "Mark all done" on a system row ticks off every open step of that system that needs no version
  async function markMany(tasks, button) {
    button.disabled = true;
    button.textContent = 'Saving…';
    tasks = tasks.filter(task => !task.needs_version);
    for (const task of tasks) {
      const result = await sendJson('/api/v2/actions/done', 'PUT', { key: task.key, done: true });
      if (!result.ok) {
        say(q('#ap-message'), 'error', errorText(result));
        break;
      }
    }
    say(q('#ap-message'), 'ok', `Done: ${tasks.length} step${tasks.length === 1 ? '' : 's'} ✓ Updates need their new version: use Mark done on each.`);
    document.dispatchEvent(new Event('crq:risk-changed'));
    loadPlan();
  }

  // one plain line; the ₹ is the server's own figure, so it never contradicts the Dashboard
  let hasSystems = false;
  function savingText(task) {
    if (task.saved_inr > 0) return `Fixing this lowers your yearly risk by about ${rupees(task.saved_inr)}.`;
    if (!hasSystems) return '';   // the card at the top already says: add your systems
    // fix-8: no ₹ for a task that does not move the Dashboard by itself; the server says why in plain words
    return task.saving_note || 'This does not change your ₹ figure right now, but it still blocks real attacks.';
  }

  // the same words and colours as the Dashboard: orange = act now
  function urgency(task) {
    if (task.kev) return make('span', 'pill pill-orange', 'Attacked now');
    if (task.key.startsWith('upgrade:')) return make('span', 'pill pill-orange', 'Out of support');
    return null;
  }

  // number: the big dot, or '' for a smaller fix inside a system. foldWhy: the reason opens together with the steps
  function openCard(task, number, first, foldWhy = false) {
    const card = make('div', `card task${first ? ' is-open-first' : ''}`);
    card.dataset.key = task.key;
    if (task.asset_id) card.dataset.assetId = task.asset_id;
    const main = make('div', 'task-main');
    const chips = make('div', 'chips');
    chips.append(...[urgency(task)].filter(Boolean), chip(costText(task)), chip(timeText(task)));
    const saving = savingText(task);
    main.append(make('span', 'task-name', task.task), ...(saving ? [make('span', 'task-saving', saving)] : []), chips);
    if (task.needs_details) {   // its ₹ is not counted yet: the way to get it
      const link = make('a', 'link-strong', 'Add your business details →');
      link.href = '#settings-profile';
      main.append(link);
    }
    const words = task.key.startsWith('version:') ? 'Add version' : 'Mark done';
    const button = make('button', 'btn btn-dark', words);
    button.type = 'button';
    button.setAttribute('aria-label', `${words}: ${task.task}`);
    button.addEventListener('click', () => (task.needs_version ? openPicker(task, button) : mark(task, true, button)));
    if (task.confirm_note) main.append(make('span', 'note', task.confirm_note));
    if (number) card.append(make('span', 'num-dot num-dot-lg', String(number)));
    card.append(main, button);
    const steps = stepsList(task);
    const why = task.why ? make('p', 'task-why', task.why) : null;
    if (!first) {
      const show = on => { steps.hidden = !on; if (why && foldWhy) why.hidden = !on; };
      show(open.has(task.key));
      const how = make('button', 'linkish', 'How to do it');
      how.type = 'button';
      const label = () => {
        how.setAttribute('aria-expanded', String(!steps.hidden));
        how.textContent = steps.hidden ? 'How to do it' : 'Hide steps';
      };
      label();
      how.addEventListener('click', () => {
        show(steps.hidden);
        if (steps.hidden) open.delete(task.key); else open.add(task.key);
        label();
      });
      main.append(how);
    }
    if (why) card.append(why);
    card.append(steps);
    return card;
  }

  function toggleList(label, items, id) {
    const list = make('div', 'stack-12 task-subs');
    list.hidden = !open.has(id);
    list.append(...items);
    const toggle = make('button', 'linkish', list.hidden ? label : 'Hide');
    toggle.type = 'button';
    toggle.setAttribute('aria-expanded', String(!list.hidden));
    toggle.addEventListener('click', () => {
      list.hidden = !list.hidden;
      if (list.hidden) open.delete(id); else open.add(id);
      toggle.setAttribute('aria-expanded', String(!list.hidden));
      toggle.textContent = list.hidden ? label : 'Hide';
    });
    return [toggle, list];
  }

  // fix-8: one row per system: its main fix (Mark done) and, when it has more, "Mark all done" and the sub-tasks
  function systemRow(tasks, number) {
    const [main, ...more] = tasks;
    const card = openCard(main, number, false, true);
    card.classList.add('task-system');
    card.querySelector('.task-main').prepend(make('span', 'eyebrow', main.asset_name || 'System'));
    const simple = tasks.filter(task => !task.needs_version);
    if (more.length) {
      if (simple.length > 1 || (simple.length && simple.length < tasks.length)) {
        const all = make('button', 'btn', simple.length === tasks.length ? 'Mark all done' : 'Mark other steps done');
        all.type = 'button';
        all.setAttribute('aria-label', `Mark ${simple.length} steps done: ${main.asset_name || ''}`);
        all.addEventListener('click', () => markMany(simple, all));
        card.querySelector('.btn-dark').after(all);
      }
      const [toggle, list] = toggleList(`${more.length} more fix${more.length === 1 ? '' : 'es'} for this system`,
        more.map(task => openCard(task, '', false)), `more:${main.asset_id}`);
      card.querySelector('.task-main').append(toggle);
      card.append(list);
    }
    return card;
  }

  function habitRow(tasks, number) {
    const card = make('div', 'card task task-system');
    const main = make('div', 'task-main');
    main.append(make('span', 'task-name', `Good habits (${tasks.length})`),
                make('span', 'task-saving', 'Simple rules for you and your staff. Each one says if it changes your ₹ figure.'));
    const [toggle, list] = toggleList(`Show the ${tasks.length} habit${tasks.length === 1 ? '' : 's'}`,
      tasks.map(task => openCard(task, '', false)), 'habits');
    main.append(toggle);
    card.append(make('span', 'num-dot num-dot-lg', String(number)), main, list);
    return card;
  }

  function doneCard(task, number) {
    const card = make('div', 'card task is-done');
    card.dataset.key = task.key;
    const main = make('div', 'task-main');
    main.append(make('span', 'task-name', task.task));
    if (task.done_on) main.append(make('span', 'note', `Done on ${window.CRQ.day(task.done_on)}`));
    if (task.fixed) {   // M9: an update confirmed with its new version; it opens again by itself if a new problem comes up
      card.append(make('span', 'num-dot num-dot-lg num-dot-done', String(number)), main, make('span', 'pill pill-yellow', 'Fixed ✓'));
      return card;
    }
    const button = make('button', 'btn btn-done', 'Done ✓');
    button.type = 'button';
    button.setAttribute('aria-label', `Undo done: ${task.task}`);
    button.addEventListener('click', () => mark(task, false, button));
    card.append(make('span', 'num-dot num-dot-lg num-dot-done', String(number)), main, button);
    return card;
  }

  // counted the way the list is shown: systems (fixed when none of its steps is left) and habits; the bar uses the same count
  function progress(left, done) {
    if (!left.length && !done.length) return ['No tasks yet', 0];
    const busy = new Set(left.map(task => task.asset_id).filter(Boolean));
    const all = new Set([...left, ...done].map(task => task.asset_id).filter(Boolean));
    const habits = list => list.filter(task => !task.asset_id).length;
    const words = [];
    if (all.size) words.push(`${all.size - busy.size} of ${plural(all.size, 'system')} with something to fix ${all.size === 1 ? 'is' : 'are'} done`);
    const total = habits(left) + habits(done);
    if (total) words.push(`${habits(done)} of ${plural(total, 'good habit')} in place`);
    return [words.join(' · '), Math.round(((all.size - busy.size + habits(done)) / (all.size + total)) * 100)];
  }

  function showTarget() {
    if (!target) return;
    const card = [...document.querySelectorAll('#ap-tasks .task')].find(node => node.dataset.assetId === target);
    if (!card) { say(q('#ap-message'), 'ok', 'Nothing left to do for that system right now.'); return; }
    if (card.hidden) q('#ap-show-all').click();
    const how = [...card.querySelectorAll('.linkish')].find(node => node.textContent === 'How to do it');
    if (how) how.click();
    card.classList.add('is-target');
    card.scrollIntoView({ block: 'center' });
    const button = card.querySelector('button');
    if (button) button.focus({ preventScroll: true });
  }

  let loading = 0;
  async function loadPlan() {
    const mine = ++loading;
    const savedPlan = memo.read('/api/v2/actions');
    const savedSummary = memo.read('/api/v2/summary');
    if (savedPlan && savedSummary) draw(savedPlan, savedSummary);
    else q('#ap-progress').textContent = 'Working out your plan… this can take a few seconds.';
    const [plan, summary] = await Promise.all([fresh('/api/v2/actions'), fresh('/api/v2/summary')]);
    if (mine !== loading) return;
    q('#ap-error').replaceChildren();
    if (!plan.ok) {
      q('#ap-risk-card').hidden = !savedPlan;
      q('#ap-error').append(problem(plan, loadPlan));
      return;
    }
    draw(plan, summary);
    target = '';
    window.CRQ.again(summary.figure && summary.figure.state === 'working', () => { if (!q('dialog[open]')) loadPlan(); });
    const left = plan.tasks || [];
    const after = q('#ap-after');
    if (left.length && summary.has_assets) {
      const result = await sendJson('/api/v2/whatif', 'POST', { keys: left.map(t => t.key) });
      const ready = !summary.figure || summary.figure.state !== 'working';
      if (mine === loading && result.ok && ready && result.saved > 0) after.textContent = `→ ${rupees(result.after)} when all done`;
    }
  }

  // deep test: "Today: 3 things" first (the same 3 as the Dashboard's Top 3 fixes), the rest behind "Show more"
  function draw(plan, summary) {
    const left = plan.tasks || [];
    const done = plan.done || [];
    const total = left.length + done.length;
    q('#ap-risk').textContent = summary.ok && summary.has_assets ? window.CRQ.figureWords(summary, '') : '₹0';
    const [words, percent] = progress(left, done);
    q('#ap-progress').textContent = words;
    q('#ap-bar').className = `track-fill w-${percent}`;
    hasSystems = Boolean(plan.has_systems);
    q('#ap-risk-card').hidden = !hasSystems;
    const empty = q('#ap-empty');
    empty.hidden = hasSystems;
    empty.replaceChildren();
    if (!hasSystems) {   // merge-habits: the habits are listed even before any system is added
      empty.append('No systems yet. Add them in ');
      const link = make('a', '', 'My Business');
      link.href = '#business';
      empty.append(link, ' and CRQ puts their fixes at the top of this list.');
    }
    const today = left.slice(0, plan.today || 3);
    const rest = left.slice(today.length);
    let number = 0;
    const parts = [];
    if (today.length) parts.push(make('h2', 'card-title', `Today: ${plural(today.length, 'thing')}`));
    else if (total) parts.push(make('p', 'card empty', 'Everything on your list is done. CRQ checks again every night and adds a task here if something new comes up.'));
    parts.push(...today.map((task, index) => openCard(task, ++number, index === 0)));
    // fix-8: the rest grouped BY SYSTEM (one row each: its main fix, the others behind "more fixes"), in the same
    // shared priority order, then every other habit in one "Good habits (N)" group
    const best = (plan.best_habits || []).map(key => rest.find(task => task.key === key)).filter(Boolean);
    if (best.length) {   // the habits that take the most off the ₹ figure (the server picks them); the others stay in their group
      parts.push(make('h2', 'card-title', `Best-value ${best.length === 1 ? 'habit' : 'habits'} for your whole business`));
      parts.push(...best.map(task => openCard(task, ++number, false)));
    }
    const systems = [];
    const bySystem = new Map();
    const habitsLeft = [];
    for (const task of rest) {
      if (best.includes(task)) continue;
      if (!task.asset_id) { habitsLeft.push(task); continue; }
      if (!bySystem.has(task.asset_id)) { bySystem.set(task.asset_id, []); systems.push(task.asset_id); }
      bySystem.get(task.asset_id).push(task);
    }
    if (systems.length) parts.push(make('h2', 'card-title', 'Then, system by system'));
    const rows = systems.map(id => systemRow(bySystem.get(id), ++number));
    parts.push(...rows);
    const later = rows.slice(FIRST_SYSTEMS);
    if (later.length && !open.has('systems')) {
      later.forEach(row => { row.hidden = true; });
      const all = make('button', 'btn', `Show ${plural(later.length, 'more system')}`);
      all.type = 'button';
      all.id = 'ap-show-all';
      all.addEventListener('click', () => {
        open.add('systems');
        later.forEach(row => { row.hidden = false; });
        all.remove();
        later[0].querySelector('button').focus();
      });
      parts.push(all);
    }
    if (habitsLeft.length) {
      parts.push(make('h2', 'card-title', 'For you and your staff'));
      parts.push(habitRow(habitsLeft, ++number));
    }
    if (done.length) parts.push(make('h2', 'card-title', 'Done'));
    parts.push(...done.map(task => doneCard(task, '✓')));
    q('#ap-tasks').replaceChildren(...parts);
    showTarget();
    q('#ap-after').textContent = '';
  }

  document.addEventListener('DOMContentLoaded', () => {
    q('#ap-print').addEventListener('click', () => window.print());
    // a printed checklist has every task, also the folded ones, to tick off. Its steps are printed for the first task
    // and for each one the owner opened (all steps of 50 systems would be 48 pages). The screen goes back to how it was
    let folded = [];
    window.addEventListener('beforeprint', () => {
      folded = [...document.querySelectorAll('#ap-tasks .task[hidden], #ap-tasks .task-subs[hidden]')];
      folded.forEach(node => { node.hidden = false; });
    });
    window.addEventListener('afterprint', () => { folded.forEach(node => { node.hidden = true; }); folded = []; });
  });
  document.addEventListener('crq:page', event => {
    if (event.detail !== 'actions') return;
    target = new URLSearchParams(location.hash.split('?')[1] || '').get('system') || '';
    say(q('#ap-message'), '', '');
    loadPlan();
  });
  document.addEventListener('crq:inventory-changed', () => { if (window.CRQ.page() === 'actions') loadPlan(); });
})();
