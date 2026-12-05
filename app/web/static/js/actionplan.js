// Customer UI v2 (V2-P2; FIX-M2: tasks from the business's own systems, steps, urgent tag, per-answer feedback): the Action Plan (ranked to-do list, budget, Mark done, Details with CVE IDs) and
// Security Habits (yes/no questions, score /100, ₹ per yes). UI-W2: task cards and Yes / No / Not sure buttons. Plain JavaScript; server text via textContent only.
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  // BLANK-5: the Action Plan and Security Habits screens are emptied for a redesign; nothing to render into.
  if (!q('#action-card')) return;
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const rupees = value => (window.crqRupees ? window.crqRupees(value) : `₹${Math.round(value)}`);
  const send = async (url, method, body) => {
    let response;
    try { response = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); }
    catch { return { ok: false, errors: ['Could not save. Check your connection and try again.'] }; }
    if (response.status === 403) return { ok: false, errors: ['Your role can only look, not change things. Ask an owner.'] };
    try { return await response.json(); } catch { return { ok: false, errors: ['Something went wrong. Try again.'] }; }
  };
  const changed = () => document.dispatchEvent(new Event('crq:customer-changed'));
  const controlsChanged = () => document.dispatchEvent(new Event('crq:controls-changed'));

  // ---------- Action Plan ----------
  let budget = '';

  // UI-W2: each task is a card: number, what and why, "Details for your IT person", cost / time / saves, Mark done.
  function figure(label, value) {
    const box = make('div', 'task-figure');
    box.append(make('span', 'kpi-label', label), make('strong', '', value));
    return box;
  }

  // FIX-M2: plain title, why, "How to do it" (3-6 steps), the CVE IDs only as a small line for an IT person.
  function taskRow(task, number) {
    const row = make('li', `task-card${task.in_budget ? ' in-budget' : ''}${task.urgent ? ' is-urgent' : ''}`);
    row.dataset.key = task.key;
    const what = make('div', 'task-what');
    what.append(make('strong', 'task-title', task.task));
    if (task.urgent) what.append(make('span', 'action-tag tag-urgent', 'Urgent'));
    if (task.in_budget) what.append(make('span', 'action-tag', 'In your budget'));
    what.append(make('p', 'hint', task.why));
    const toggle = make('button', 'link-button', 'How to do it');
    toggle.type = 'button';
    toggle.setAttribute('aria-expanded', 'false');
    const box = make('div', 'action-details');
    box.hidden = true;
    box.id = `task-details-${number}`;
    toggle.setAttribute('aria-controls', box.id);
    const steps = make('ol', 'task-steps');
    (task.steps || []).forEach(step => steps.append(make('li', '', step)));
    box.append(steps);
    if (task.cves && task.cves.length) {
      const ids = make('p', 'hint', 'For your IT person, the problem IDs: ');
      task.cves.slice(0, 12).forEach((cve, index) => { ids.append(index ? ', ' : '', make('code', '', cve)); });
      if (task.cves.length > 12) ids.append(` and ${task.cves.length - 12} more`);
      box.append(ids);
    } else if (task.kind === 'habit') box.append(make('p', 'hint', 'Same question as in Security Habits: marking it done here answers "Yes" there.'));
    toggle.addEventListener('click', () => {
      box.hidden = !box.hidden;
      toggle.setAttribute('aria-expanded', String(!box.hidden));
    });
    what.append(toggle, box);
    const figures = make('div', 'task-figures');
    figures.append(figure('Cost', task.cost_inr ? rupees(task.cost_inr) : 'Free'), figure('Time', task.time),
                   figure('Saves / yr', task.saved_inr > 0 ? rupees(task.saved_inr) : '–'));
    const done = make('button', 'button button-primary', 'Mark done');
    done.type = 'button';
    done.setAttribute('aria-label', `Mark done: ${task.task}`);
    done.addEventListener('click', () => mark(task, true, done));
    row.append(make('span', 'task-number', String(number)), what, figures, done);
    return row;
  }

  async function riskNow() {
    try {
      const data = await (await fetch('/api/v2/summary')).json();
      if (data && data.expected_loss !== undefined) q('#action-risk-now').textContent = `${rupees(data.expected_loss)}/yr`;
    } catch { /* keep the old figure */ }
  }

  async function mark(task, done, button) {
    const message = q('#action-message');
    if (button) { button.disabled = true; button.textContent = 'Saving…'; }
    let result;
    try { result = await send('/api/v2/actions/done', 'PUT', { key: task.key, done }); }
    catch { result = { ok: false, errors: ['Could not save. Check your connection and try again.'] }; }
    if (!result.ok) {
      message.textContent = (result.errors || []).join(' · ');
      if (button) { button.disabled = false; button.textContent = 'Mark done'; }
      return;
    }
    message.textContent = done
      ? (task.kind === 'habit' ? `✓ Done: ${task.task}. Security Habits now says "Yes" and your risk was updated.`
        : `✓ Done: ${task.task}. When you change the version in My Business, CRQ checks it again.`)
      : `Put back on the list: ${task.task}.`;
    changed();
  }

  let actionsRun = 0;   // only the newest answer is drawn (quick changes can answer out of order)
  async function loadActions() {
    const run = ++actionsRun;
    const rows = q('#action-rows');
    const url = budget ? `/api/v2/actions?budget=${encodeURIComponent(budget)}` : '/api/v2/actions';
    let data;
    try { data = await (await fetch(url)).json(); } catch { return; }
    if (run !== actionsRun) return;
    const result = q('#action-budget-result');
    if (!data.ok) { result.textContent = (data.errors || []).join(' · '); return; }
    rows.replaceChildren();
    q('#action-count').textContent = data.tasks.length ? `${data.tasks.length} to do` : '';
    q('#action-no-systems').hidden = data.has_systems !== false;
    if (!data.tasks.length) rows.append(make('li', 'empty', 'Nothing to do right now. Well done! CRQ will add tasks when it finds something new.'));
    data.tasks.forEach((task, index) => rows.append(taskRow(task, index + 1)));
    q('#action-done-stat').textContent = `${data.done.length} / ${data.done.length + data.tasks.length}`;
    riskNow();
    result.textContent = data.budget === null ? ''
      : data.within_budget ? `With ${rupees(data.budget)}: do the ${data.within_budget} task(s) marked "In your budget" (cost ${data.spent_inr ? rupees(data.spent_inr) : '₹0'}), saving about ${rupees(data.saved_inr)} a year together.`
        : `Nothing fits in ${rupees(data.budget)}. Try a bigger amount.`;
    q('#action-budget-clear').hidden = data.budget === null;
    const doneList = q('#action-done');
    doneList.replaceChildren();
    q('#action-done-count').textContent = data.done.length ? `${data.done.length} done` : '';
    if (!data.done.length) doneList.append(make('li', 'hint', 'Nothing marked done yet.'));
    for (const task of data.done) {
      const item = make('li');
      const undo = make('button', 'button button-small', 'Undo');
      undo.type = 'button';
      undo.setAttribute('aria-label', `Undo: ${task.task}`);
      undo.addEventListener('click', () => mark(task, false));
      item.append(make('span', 'task-done', '✓ '), task.task, make('span', 'hint', task.done_on ? ` (${task.done_on}) ` : ' (you answered Yes in Security Habits) '), undo);
      doneList.append(item);
    }
  }

  // ---------- Security Habits ----------
  // UI-W2: Yes / No / Not sure buttons ("Not sure" counts as no until checked; the server remembers it).
  const ANSWERS = [['yes', 'Yes', true], ['no', 'No', false], ['unsure', 'Not sure', 'unsure']];
  function habitRow(question) {
    const item = make('li', 'habit-row');
    item.dataset.key = question.key;
    const text = make('div', 'habit-text');
    const id = `habit-q-${question.key}`;
    const words = make('p', 'habit-question', question.question);
    words.id = id;
    let note;
    if (question.state === 'unanswered') note = 'Not answered yet.';
    else if (question.saved_inr === null) note = 'Good practice: it counts for your score.';
    else if (question.answer) note = `This saves you about ${rupees(question.saved_inr)} a year.`;
    else note = `Doing this would save about ${rupees(question.saved_inr)} a year.`;
    if (question.saved_inr !== null && question.state === 'unanswered') note += ` Doing it saves about ${rupees(question.saved_inr)} a year.`;
    const saved = make('span', 'habit-saved');
    saved.setAttribute('aria-live', 'polite');
    text.append(words, make('p', 'hint', note), saved);
    const answers = make('div', 'habit-answers');
    answers.setAttribute('role', 'group');
    answers.setAttribute('aria-labelledby', id);
    const state = question.state || (question.answer ? 'yes' : 'no');
    for (const [value, label, sent] of ANSWERS) {
      const button = make('button', `answer answer-${value}`, label);
      button.type = 'button';
      button.dataset.answer = value;
      button.setAttribute('aria-pressed', String(state === value));
      button.addEventListener('click', () => {
        answers.querySelectorAll('button').forEach(other => { other.setAttribute('aria-pressed', String(other === button)); });
        saved.textContent = 'Saving…';
        saveHabit(question.key, sent, value);
      });
      answers.append(button);
    }
    item.append(text, answers);
    return item;
  }

  function renderHabits(data) {
    q('#habits-score').textContent = `${data.score} / ${data.out_of}`;
    q('#habits-score-bar').style.width = `${data.score}%`;   // CSSOM: allowed by the strict CSP
    q('#habits-score').dataset.level = data.score >= 70 ? 'Low' : data.score >= 40 ? 'Medium' : 'High';
    q('#habits-saved').textContent = `${data.yes} of ${data.total} habits in place`
      + (data.saved_by_yes_inr > 0 ? `; they save you about ${rupees(data.saved_by_yes_inr)} a year.` : '.')
      + (data.unanswered ? ` ${data.unanswered} question(s) not answered yet.` : '');
    q('#habits-rule').textContent = data.rule;
    const list = q('#habits-list');
    list.replaceChildren(...data.questions.map(habitRow));
  }

  let habitsRun = 0;
  async function loadHabits() {
    const run = ++habitsRun;
    let data;
    try { data = await (await fetch('/api/v2/habits')).json(); } catch { return; }
    if (run === habitsRun) renderHabits(data);
  }

  // Answers are sent one after the other, so quick clicks are saved and drawn in the order they were made.
  let saving = Promise.resolve();
  function saveHabit(key, answer, value) {
    saving = saving.then(() => sendHabit(key, answer, value)).catch(() => {});
  }

  async function sendHabit(key, answer, value) {
    const result = await send('/api/v2/habits', 'PUT', { answers: { [key]: answer } });
    const message = q('#habits-message');
    if (!result.ok) {
      message.textContent = (result.errors || []).join(' · ');
      const row = q(`#habits-list li[data-key="${key}"] .habit-saved`);
      if (row) row.textContent = 'Not saved: ' + (result.errors || ['try again']).join(' · ');
      loadHabits();
      return;
    }
    message.textContent = 'Saved.';
    habitsRun += 1;   // this answer is newer than any load still on its way
    renderHabits(result);
    const row = q(`#habits-list li[data-key="${key}"] .habit-saved`);
    if (row) row.textContent = `✓ Saved. Your score is now ${result.score} / 100.`;
    q(`#habits-list li[data-key="${key}"] button[data-answer="${value}"]`)?.focus();
    controlsChanged();
    document.dispatchEvent(new Event('crq:inventory-changed'));   // every ₹ figure may change
  }

  document.addEventListener('DOMContentLoaded', () => {
    q('#action-budget-form').addEventListener('submit', event => {
      event.preventDefault();
      budget = event.target.elements.budget.value.replace(/[₹\s]/g, '');
      loadActions();
    });
    q('#action-budget-clear').addEventListener('click', () => {
      budget = '';
      q('#action-budget-form').elements.budget.value = '';
      loadActions();
    });
    loadActions();
    loadHabits();
  });
  // A task marked done may answer a habit and changes the ₹ figures: everything reloads (inventory-changed).
  document.addEventListener('crq:customer-changed', () => { loadHabits(); controlsChanged(); document.dispatchEvent(new Event('crq:inventory-changed')); });
  document.addEventListener('crq:inventory-changed', () => loadActions());
  // FIX-M2: opening the page always shows fresh figures (changes made elsewhere, in another tab or by a colleague)
  window.addEventListener('hashchange', () => {
    if (location.hash === '#actions') loadActions();
    if (location.hash === '#habits') loadHabits();
  });
})();
