// WF-1 Dashboard (wireframe "Web app · Dashboard"): expected loss this year with its range and level, the biggest
// risk and what to do first, the four biggest kinds of attack, your systems with their threat status and the
// top 3 fixes with what doing all three saves. All figures come from CRQ's own APIs; nothing is sample data.
'use strict';

(() => {
  const { q, make, getJson, fresh, memo, rupees, problem, figureWords, again } = window.CRQ;
  const LEVEL_SPOT = { Low: 15, Medium: 45, High: 72, 'Very high': 92 };

  // the threat status of a system as a short wireframe pill: orange = act now, peach = do soon, yellow = fine, grey = can't tell
  const SHORT = {
    problems: ['Update needed', 'pill-peach'], out_of_support: ['Out of support', 'pill-orange'], checked_ok: ['No known problems', 'pill-yellow'],
    managed: ['Managed by provider', 'pill-grey'], cant_check: ["Can't check automatically", 'pill-grey'],
    possible: ['Full version needed', 'pill-peach'], partly_checked: ['Partly checked', 'pill-grey'],
    version_needed: ['Version needed', 'pill-peach'], no_software: ['Add software', 'pill-peach'], checking: ['Checking…', 'pill-grey'],
  };
  function statusPill(check) {
    let [text, colour] = SHORT[check && check.status] || ['Not checked yet', 'pill-grey'];
    if (check && check.kev) [text, colour] = ['Attacked now', 'pill-orange'];
    else if (check && (check.risky_unknown || []).length && ['version_needed', 'checked_ok', 'partly_checked', 'cant_check', 'managed'].includes(check.status)) {
      [text, colour] = ['Version needed', 'pill-orange'];   // deep test: an often-attacked app with no version is risky
    }
    const pill = make('span', `pill ${colour}`, text);
    if (check && check.label && check.label !== text) pill.title = check.label;
    return pill;
  }
  window.CRQ.statusPill = statusPill;

  // the importance chip shown next to each system, so the priority order makes sense
  const TIER_WORDS = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low' };
  function tierPill(tier) {
    // an outline, never a colour: importance is not a danger (colour means threat status only)
    return make('span', 'pill pill-outline tier-pill', TIER_WORDS[tier] || tier || '—');
  }
  window.CRQ.tierPill = tierPill;

  function taskFacts(task) {
    const cost = task.cost_inr ? `about ${rupees(task.cost_inr)}` : 'Free';
    const time = (task.time || '').replace(/^about /, '');
    // fix-8: a ₹ saving only when marking it done really lowers this Dashboard figure
    return `${cost} · ${time} · ${task.saved_inr > 0 ? `saves about ${rupees(task.saved_inr)}/yr` : (task.saving_note || 'no ₹ change')}`;
  }
  window.CRQ.taskFacts = taskFacts;

  function greeting() {
    const hour = new Date().getHours();
    return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  }

  function updated(iso) {
    if (!iso) return '';
    const when = new Date(iso);
    if (Number.isNaN(when.getTime())) return '';
    const today = new Date().toDateString() === when.toDateString();
    const time = when.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }).toLowerCase();
    return ` · Threat data checked ${today ? 'today' : when.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}, ${time}`;
  }

  function drawScenarios(payload) {
    const box = q('#dash-scenarios');
    const items = ((payload && payload.scenarios && payload.scenarios.items) || []).filter(item => item.ale > 0)
      .sort((a, b) => b.ale - a.ale).slice(0, 4);
    box.hidden = !items.length;   // only when the owner answered the business questions themselves
    box.replaceChildren(...items.map(item => {
      const col = make('div', 'col c-200');
      const card = make('div', 'card card-fill');
      const stack = make('div', 'stack');
      const what = (item.what || '').split(/[;(]|, (?:e\.g\.|for example|and)/)[0].trim();
      stack.append(make('span', 'eyebrow', item.name), make('span', 'figure', rupees(item.ale)),
                   make('span', 'note', what.charAt(0).toUpperCase() + what.slice(1)));
      card.append(stack);
      col.append(card);
      return col;
    }));
  }

  // fix-8: the Action Plan's order (its #1 task's system first) and its own words for "What to do"
  let mayChange = false;
  let allSystems = false;   // "See all N systems" opens the full list here (My Business splits it by how it was added)
  function drawSystems(all, summary) {
    const rows = (summary && summary.systems) || [];
    const place = new Map(rows.map((row, index) => [row.id, index]));
    const fix = new Map(rows.map(row => [row.id, row.main_fix]));
    const open = new Set(rows.filter(row => row.has_task).map(row => row.id));
    const assets = [...all].sort((a, b) => (place.has(a.id) ? place.get(a.id) : 1e9) - (place.has(b.id) ? place.get(b.id) : 1e9));
    q('#dash-systems-title').textContent = assets.length ? `Your systems (${assets.length})` : 'Your systems';
    const lines = (allSystems ? assets : assets.slice(0, 5)).map(asset => {
      const row = make('tr', 'dash-sys');
      row.dataset.assetId = asset.id;
      const first = asset.software[0];
      const name = make('td', 'strong', asset.name);
      if (first && first.version) name.title = `${first.product} ${first.version}`;
      // "I don't use this" where the whole list is shown (this is also the only list with the systems from the questions)
      if (mayChange && (allSystems || assets.length <= 5)) name.append(window.CRQ.removeButton(asset));
      const status = make('td', 'dash-status');
      const tier = tierPill(asset.criticality_tier);
      tier.textContent += ' importance';
      status.append(statusPill(asset.check), ' ', tier);
      const todo = make('td', 'muted');
      const task = fix.get(asset.id);
      if (task && open.has(asset.id)) {   // opens this system in the Action Plan
        const link = make('a', '', task.replace(` on ${asset.name}`, ''));
        link.href = `#actions?system=${encodeURIComponent(asset.id)}`;
        todo.append(link);
      } else todo.textContent = task || (asset.check && asset.check.advice) || 'Add its software in My Business';
      row.append(name, status, todo);
      return row;
    });
    if (assets.length > 5) {
      const more = make('tr');
      const cell = make('td');
      cell.colSpan = 3;
      const button = make('button', 'linkish link-strong', allSystems ? 'Show fewer' : `See all ${assets.length} systems`);
      button.type = 'button';
      button.setAttribute('aria-expanded', String(allSystems));
      button.addEventListener('click', () => {
        allSystems = !allSystems;
        drawSystems(all, summary);
        q('#dash-systems button').focus({ preventScroll: allSystems });
      });
      cell.append(button);
      more.append(cell);
      lines.push(more);
    }
    q('#dash-systems').replaceChildren(...lines);
  }

  // deep test: the Top 3 and "Do all 3 →" come from the summary itself: the Action Plan's "Today" list, worked out
  // on the server with the same numbers as the headline, so the Dashboard never contradicts itself
  function drawFixes(summary) {
    const top = summary.top_fixes || [];
    q('#dash-fixes').replaceChildren(...top.map((task, index) => {
      const item = make('li', 'fix');
      const text = make('div', 'fix-text');
      text.append(make('span', 'fix-name', task.task), make('span', 'fix-facts', taskFacts(task)));
      item.append(make('span', 'num-dot', String(index + 1)), text);
      return item;
    }));
    const total = q('#dash-fix-total');
    if (!top.length) {
      q('#dash-fixes').append(make('li', 'empty', 'Nothing urgent to fix. Well done.'));
      total.hidden = true;
      return;
    }
    total.hidden = false;
    const these = top.length === 1 ? 'this' : `all ${top.length}`;
    // M4: a drop is promised only when the figure really drops
    if (summary.top_saved === null) total.textContent = 'CRQ is still working out how much these steps save.';
    else if (summary.top_saved > 0 && rupees(summary.top_after) !== rupees(summary.expected_loss)) {
      total.replaceChildren(`Do ${these} → risk drops to about `, make('strong', '', rupees(summary.top_after)));
    } else total.textContent = `Do ${these}: your ₹ figure stays about the same, but these steps block real attacks.`;
  }

  let loading = 0;
  async function load() {
    const mine = ++loading;
    const saved = memo.read('/api/v2/summary');
    q('#dash-working').hidden = false;
    if (saved) drawSummary(saved, memo.read('/api/v2/alerts'));
    const [summary, alerts] = await Promise.all([fresh('/api/v2/summary'), fresh('/api/v2/alerts')]);
    if (mine !== loading) return;
    q('#dash-working').hidden = true;
    q('#dash-error').replaceChildren();
    if (!summary.ok) {
      if (!saved) q('#dash-title').textContent = greeting();
      if (!saved) for (const id of ['#dash-sub', '#dash-summary', '#dash-plan']) q(id).hidden = true;   // nothing to open yet
      q('#dash-error').append(problem(summary, load));
      return;
    }
    if (!drawSummary(summary, alerts)) return;
    const [payload, inventory, may] = await Promise.all([getJson('/api/dashboard'), getJson('/api/inventory'), window.CRQ.canChange()]);
    if (mine !== loading) return;
    mayChange = may;
    drawScenarios(payload);
    const systems = (inventory && inventory.assets) || [];
    drawSystems(systems, summary);
    q('#dash-see-systems').hidden = !systems.some(asset => ['manual', 'imported'].includes(asset.source));   // the lists on My Business
    again(summary.figure && summary.figure.state === 'working', load);
  }

  function drawSummary(summary, alerts) {
    const data = summary;
    q('#demo-badge').hidden = data.data_mode !== 'demo';   // the public demo says it is a made-up company
    q('#dash-title').textContent = `${greeting()}, ${summary.company || 'there'}`;
    q('#dash-sub').hidden = false;
    q('#dash-sub').textContent = summary.has_assets ? `Your cyber risk in rupees${updated(summary.last_checked)}` : 'Three steps and you know your cyber risk in rupees.';
    const prof = summary.profile || {};
    const hasTurnover = Boolean(prof.turnover_inr || prof.turnover_band);
    q('#dash-profile').hidden = hasTurnover && Boolean(prof.employees) && Boolean(prof.sector);
    q('#dash-profile-why').textContent = hasTurnover
      ? 'Your business type or number of people is missing. It makes the ₹ figures fit you better.'
      : summary.figure && summary.figure.left_out ? 'Add your business type, number of people and yearly turnover, and CRQ adds the risks it leaves out today.'
        : 'These ₹ figures are for a typical small business. Add your yearly turnover to make them yours.';

    const urgent = ((alerts && alerts.alerts) || []).find(a => a.urgency === 'Urgent' && !a.resolved);
    q('#dash-alert').hidden = !urgent;
    if (urgent) q('#dash-alert-text').textContent = urgent.title;   // fix-8: never cut at a '.' ("10.14")

    const hasSystems = Boolean(summary.has_assets);
    q('#dash-empty').hidden = hasSystems;
    q('#dash-summary').hidden = !hasSystems;
    q('#dash-plan').hidden = !hasSystems;
    if (!hasSystems) q('#dash-profile').hidden = true;
    q('#dash-full').hidden = !hasSystems;
    if (!hasSystems) return false;

    // H5 / C3: an incomplete figure is "at least ₹X" or "still working this out", with the reason, and no reassuring level
    const figure = summary.figure || { state: 'ready', partial: false, notes: [] };
    const known = summary.level in LEVEL_SPOT;
    const loss = figureWords(summary);
    q('#dash-loss').textContent = loss.charAt(0).toUpperCase() + loss.slice(1);
    q('#dash-loss').classList.toggle('is-words', figure.state === 'working');
    q('#dash-level').textContent = known ? `${summary.level} risk` : figure.state === 'working' ? 'Working' : 'Not complete';
    const notes = q('#dash-figure');
    notes.hidden = !figure.notes.length;
    notes.replaceChildren(...figure.notes.map(note => make('p', '', note)));
    if (figure.left_out) {
      const link = make('a', '', 'Add your business details →');
      link.href = '#settings-profile';
      notes.append(link);
    }
    for (const box of document.querySelectorAll('#dash-full .scale, #dash-full .scale-words')) box.hidden = !known;
    const range = q('#dash-range');
    // fix-8: how often a costly year comes and what it costs, from the simulation; it ends with the same average
    range.hidden = figure.state === 'working';
    range.replaceChildren(summary.likely_range.words || '', summary.likely_range.words ? ' ' : '',
                          'A bad year (1 in 20): ', make('strong', '', rupees(summary.bad_year.amount)), '.');
    q('#dash-mark').className = `scale-mark spot-${LEVEL_SPOT[summary.level] || 50}`;

    const biggest = summary.biggest_risk;
    q('#dash-biggest').textContent = biggest ? biggest.name : summary.no_biggest;
    // fix-8: "Largest ₹ share" (not a second first step; that is "Do this first", the Action Plan's #1)
    q('#dash-biggest-text').textContent = biggest ? `: about ${rupees(biggest.expected_loss)} a year.` : '';
    const first = summary.quickest_fix;
    q('#dash-first').textContent = first ? `${first.task} →` : 'See your action plan →';
    q('#dash-first-why').textContent = (first && first.why) || '';
    drawFixes(summary);
    return true;
  }

  document.addEventListener('crq:page', event => { if (event.detail === 'dashboard') load(); });
  for (const name of ['crq:inventory-changed', 'crq:risk-changed', 'crq:alerts-changed']) {
    document.addEventListener(name, () => { if (window.CRQ.page() === 'dashboard') load(); });
  }
})();
