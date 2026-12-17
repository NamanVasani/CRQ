// WF-1 Action Plan (wireframe "Web app · Action Plan"): risk now → risk when all tasks are done (POST /api/v2/whatif),
// tasks done so far, each task with cost, time, one "Fixing this lowers your yearly risk by about ₹X" line (the
// server's saved_inr, from the same calculation as the Dashboard), why, steps and Mark done (PUT /api/v2/actions/done).
// merge-habits: the staff habits are tasks here too (system tasks first, then habits); Mark done saves the same
// habit answer as before.
'use strict';

(() => {
  const { q, make, fresh, memo, sendJson, rupees, errorText, say } = window.CRQ;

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
    say(q('#ap-message'), 'ok', done ? `Done: ${task.task} ✓ Your risk is updated.` : `${task.task} is back on your list.`);
    document.dispatchEvent(new Event('crq:risk-changed'));
    loadPlan();
  }

  // one plain line; the ₹ is the server's own figure, so it never contradicts the Dashboard
  let hasSystems = false;
  function savingText(task) {
    if (task.saved_inr > 0) return `Fixing this lowers your yearly risk by about ${rupees(task.saved_inr)}.`;
    if (task.key.startsWith('habit:')) return 'Not counted in your ₹ figure, but it stops real attacks and counts for compliance.';
    if (!hasSystems) return 'Add your systems in My Business to see how much this lowers your ₹ risk.';
    return 'This does not change your ₹ figure right now, but it still blocks real attacks.';
  }

  function openCard(task, number, first) {
    const card = make('div', `card task${first ? ' is-open-first' : ''}`);
    card.dataset.key = task.key;
    const main = make('div', 'task-main');
    const chips = make('div', 'chips');
    chips.append(chip(costText(task)), chip(timeText(task)));
    main.append(make('span', 'task-name', task.task), make('span', 'task-saving', savingText(task)), chips);
    const button = make('button', 'btn btn-dark', 'Mark done');
    button.type = 'button';
    button.setAttribute('aria-label', `Mark done: ${task.task}`);
    button.addEventListener('click', () => mark(task, true, button));
    card.append(make('span', 'num-dot num-dot-lg', String(number)), main, button);
    const steps = stepsList(task);
    if (!first) {
      steps.hidden = true;
      const how = make('button', 'linkish', 'How to do it');
      how.type = 'button';
      how.setAttribute('aria-expanded', 'false');
      how.addEventListener('click', () => {
        steps.hidden = !steps.hidden;
        how.setAttribute('aria-expanded', String(!steps.hidden));
        how.textContent = steps.hidden ? 'How to do it' : 'Hide steps';
      });
      main.append(how);
    }
    if (task.why) card.append(make('p', 'task-why', task.why));
    card.append(steps);
    return card;
  }

  function doneCard(task, number) {
    const card = make('div', 'card task is-done');
    card.dataset.key = task.key;
    const main = make('div', 'task-main');
    main.append(make('span', 'task-name', task.task));
    if (task.done_on) main.append(make('span', 'note', `Done on ${task.done_on.slice(0, 10)}`));
    const button = make('button', 'btn btn-done', 'Done ✓');
    button.type = 'button';
    button.setAttribute('aria-label', `Undo done: ${task.task}`);
    button.addEventListener('click', () => mark(task, false, button));
    card.append(make('span', 'num-dot num-dot-lg num-dot-done', String(number)), main, button);
    return card;
  }

  let loading = 0;
  let showAll = false;
  async function loadPlan() {
    const mine = ++loading;
    const savedPlan = memo.read('/api/v2/actions');
    const savedSummary = memo.read('/api/v2/summary');
    if (savedPlan && savedSummary) draw(savedPlan, savedSummary);
    else q('#ap-progress').textContent = 'Working out your plan…';
    const [plan, summary] = await Promise.all([fresh('/api/v2/actions'), fresh('/api/v2/summary')]);
    if (mine !== loading || !plan.ok) return;
    draw(plan, summary);
    const open = plan.tasks || [];
    const after = q('#ap-after');
    if (open.length && summary.has_assets) {
      const result = await sendJson('/api/v2/whatif', 'POST', { keys: open.map(t => t.key) });
      if (mine === loading && result.ok) after.textContent = `→ ${rupees(result.after)} when all done`;
    }
  }

  // deep test: "Today: 3 things" first (the same 3 as the Dashboard's Top 3 fixes), the rest behind "Show more"
  function draw(plan, summary) {
    const open = plan.tasks || [];
    const done = plan.done || [];
    const total = open.length + done.length;
    q('#ap-risk').textContent = summary.ok && summary.has_assets ? rupees(summary.expected_loss) : '₹0';
    q('#ap-progress').textContent = total ? `${done.length} of ${total} task${total === 1 ? '' : 's'} done` : 'No tasks yet';
    q('#ap-bar').className = `track-fill w-${total ? Math.round((done.length / total) * 100) : 0}`;
    hasSystems = Boolean(plan.has_systems);
    const empty = q('#ap-empty');
    empty.hidden = hasSystems;
    empty.replaceChildren();
    if (!hasSystems) {   // merge-habits: the habits are listed even before any system is added
      empty.append('No systems yet. Add them in ');
      const link = make('a', '', 'My Business');
      link.href = '#business';
      empty.append(link, ' and CRQ puts their fixes at the top of this list.');
    }
    const today = open.slice(0, plan.today || 3);
    const rest = open.slice(today.length);
    let number = 0;
    const parts = [];
    if (today.length) parts.push(make('h2', 'card-title', `Today: ${today.length} thing${today.length === 1 ? '' : 's'}`));
    parts.push(...today.map((task, index) => openCard(task, ++number, index === 0)));
    if (rest.length) {
      const more = make('div', 'stack-12');
      more.hidden = !showAll;
      more.append(...rest.map(task => openCard(task, ++number, false)));
      const toggle = make('button', 'btn', showAll ? 'Show less' : `Show more (${rest.length})`);
      toggle.type = 'button';
      toggle.setAttribute('aria-expanded', String(showAll));
      toggle.addEventListener('click', () => {
        showAll = !showAll;
        more.hidden = !showAll;
        toggle.setAttribute('aria-expanded', String(showAll));
        toggle.textContent = showAll ? 'Show less' : `Show more (${rest.length})`;
      });
      const row = make('span');
      row.append(toggle);
      parts.push(row, more);
    }
    parts.push(...done.map(task => doneCard(task, ++number)));
    q('#ap-tasks').replaceChildren(...parts);
    q('#ap-after').textContent = '';
  }

  document.addEventListener('DOMContentLoaded', () => {
    q('#ap-print').addEventListener('click', () => window.print());
  });
  document.addEventListener('crq:page', event => {
    if (event.detail === 'actions') loadPlan();
  });
  document.addEventListener('crq:inventory-changed', () => { if (window.CRQ.page() === 'actions') loadPlan(); });
})();
