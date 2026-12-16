// WF-1 Action Plan (wireframe "Web app · Action Plan") and Security Habits (not in the wireframe; same style).
// Action Plan: risk now → risk when all tasks are done (POST /api/v2/whatif), tasks done so far, each task with
// cost, time and ₹ saved, steps, and Mark done (PUT /api/v2/actions/done). Security Habits: the staff habits from
// GET /api/v2/habits, each Done / Not yet (PUT /api/v2/habits). Habit tasks and habit answers are one answer.
'use strict';

(() => {
  const { q, make, getJson, fresh, memo, sendJson, rupees, errorText, say } = window.CRQ;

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

  function openCard(task, number, first) {
    const card = make('div', `card task${first ? ' is-open-first' : ''}`);
    card.dataset.key = task.key;
    const main = make('div', 'task-main');
    const chips = make('div', 'chips');
    chips.append(chip(costText(task)), chip(timeText(task)), chip(`Saves about ${rupees(task.saved_inr)}/yr`, 'chip-yellow'));
    main.append(make('span', 'task-name', task.task), chips);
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
    } else if (task.why) {
      card.append(make('p', 'task-why', task.why));
    }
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
    const empty = q('#ap-empty');
    empty.hidden = Boolean(total);
    empty.replaceChildren();
    if (!total) {
      empty.append('No tasks yet. Add your systems in ');
      const link = make('a', '', 'My Business');
      link.href = '#business';
      empty.append(link, ' and answer the Security Habits; CRQ then lists what to fix first.');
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

  // ---------- Security Habits ----------
  const SHORT = {
    mfa: '2-step login for email and remote access', offline_backups: 'A backup kept offline, and tested',
    patching: 'Updates installed within 30 days', edr: 'Antivirus that watches for attacks',
    training: 'Spot fake emails (yearly lesson)', pay_verify: 'Phone to confirm bank-detail changes',
    pay_dual: 'A second person approves big payments', own_accounts: 'Everyone has their own login',
    leavers: 'Leavers lose access the same day', admin_rights: 'No admin rights for everyday work',
    wifi: 'Strong Wi-Fi password and a guest network', incident_plan: 'A written plan if you are hacked',
    customer_data: 'Know where customer data is kept', privacy_notice: 'Tell customers what data you collect',
    logs: 'Keep activity logs for 6 months', report_6h: 'Report attacks to CERT-In within 6 hours',
  };

  async function answer(habit, yes, group) {
    for (const input of group.querySelectorAll('input')) input.disabled = true;
    const result = await sendJson('/api/v2/habits', 'PUT', { answers: { [habit.key]: yes } });
    if (!result.ok) {
      say(q('#hb-message'), 'error', errorText(result));
      for (const input of group.querySelectorAll('input')) input.disabled = false;
      return;
    }
    say(q('#hb-message'), 'ok', `Saved: ${SHORT[habit.key] || habit.question} — ${yes ? 'done' : 'not yet'} ✓`);
    document.dispatchEvent(new Event('crq:risk-changed'));
    loadHabits();
  }

  function habitCard(habit) {
    const card = make('div', 'card habit');
    card.dataset.key = habit.key;
    const text = make('div', 'habit-q');
    text.append(make('span', 'habit-name', SHORT[habit.key] || habit.question), make('span', 'habit-text', habit.question));
    if (habit.saved_inr) {
      const chips = make('div', 'chips');
      chips.append(chip(`Saves about ${rupees(habit.saved_inr)}/yr`, 'chip-yellow'));
      text.append(chips);
    }
    const group = make('div', 'choice-row');
    group.setAttribute('role', 'radiogroup');
    group.setAttribute('aria-label', SHORT[habit.key] || habit.question);
    for (const [value, label] of [['yes', 'Done'], ['no', 'Not yet']]) {
      const choice = make('label', 'choice');
      const input = make('input');
      Object.assign(input, { type: 'radio', name: `habit-${habit.key}`, value,
                             checked: value === 'yes' ? habit.state === 'yes' : habit.state === 'no' || habit.state === 'unsure' });
      input.addEventListener('change', () => answer(habit, value === 'yes', group));
      choice.append(input, make('span', '', label));
      group.append(choice);
    }
    card.append(text, group);
    return card;
  }

  async function loadHabits() {
    const data = await getJson('/api/v2/habits');
    if (!data.ok) return;
    q('#hb-score').textContent = `${data.score} / ${data.out_of}`;
    q('#hb-progress').textContent = `${data.yes} of ${data.total} habits done`;
    q('#hb-bar').className = `track-fill w-${data.total ? Math.round((data.yes / data.total) * 100) : 0}`;
    q('#hb-list').replaceChildren(...data.questions.map(habitCard));
  }

  document.addEventListener('DOMContentLoaded', () => {
    q('#ap-print').addEventListener('click', () => window.print());
  });
  document.addEventListener('crq:page', event => {
    if (event.detail === 'actions') loadPlan();
    if (event.detail === 'habits') loadHabits();
  });
  document.addEventListener('crq:inventory-changed', () => { if (window.CRQ.page() === 'actions') loadPlan(); });
})();
