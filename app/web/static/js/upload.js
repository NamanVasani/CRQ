// CSV-1: My Business → Upload Excel or CSV. The upload is a background job on the server: this file sends the file, asks
// for the job's state about twice a second and shows each step with a tick, then a preview the owner can fix before
// "Save N systems". It can never spin forever: a lost connection or a job that stops moving shows an error + Try again.
// Plain JavaScript; every text from the server goes in with textContent (never as HTML).
'use strict';

(() => {
  const POLL_MS = 400;
  const REQUEST_TIMEOUT_MS = 10000;   // one status request
  const STALL_MS = 90000;             // no change at all for this long → stop and say so
  const MAX_FAILED_POLLS = 5;
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const TIERS = [['critical', 'Critical'], ['high', 'High'], ['medium', 'Medium'], ['low', 'Low']];
  const ROLE = { app: '', server: 'server', database: 'database', os: 'operating system', framework: 'framework' };

  let job = null;          // the server's last answer
  let file = null;         // kept for "Try again"
  let timer = null;
  let failedPolls = 0;
  let lastChange = 0;
  let lastSeen = '';
  let edits = {};          // system key → {skip, name, criticality, internet_facing}
  let versionFor = null;
  let updateExisting = false;   // deep test: update systems whose name is already in the list

  async function call(url, options = {}) {
    const controller = new AbortController();
    const stop = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      const response = await fetch(url, { ...options, signal: controller.signal });
      let body = {};
      try { body = await response.json(); } catch { body = {}; }
      if (response.status === 403) body = { ok: false, error: (body.errors && body.errors[0]) || 'Your role can only look, not change things. Ask an owner.' };
      if (response.status === 401) body = { ok: false, error: 'You were logged out. Log in again, then upload the file again.' };
      if (!body.error && !response.ok) body.error = (body.errors && body.errors[0] && (body.errors[0].message || body.errors[0])) || 'CRQ could not do that.';
      return { status: response.status, body };
    } finally {
      clearTimeout(stop);
    }
  }

  // ---------- the parts of the card ----------
  function show(part) {
    q('#biz-upload').hidden = part !== 'pick';
    q('#biz-upload-progress').hidden = part !== 'progress';
    q('#biz-upload-preview').hidden = part !== 'preview';
  }

  function message(kind, text, retry) {
    const out = q('#biz-upload-result');
    out.replaceChildren();
    out.className = `import-result ${kind === 'error' ? 'is-error' : kind === 'ok' ? 'is-ok' : ''}`;
    if (!text) return out;
    out.append(make('p', 'upload-message', text));
    if (retry) {
      const row = make('div', 'form-actions');
      const again = make('button', 'button button-primary', 'Try again');
      again.type = 'button';
      again.id = 'biz-upload-retry';
      again.addEventListener('click', () => (file ? begin(file) : reset()));
      const other = make('button', 'button', 'Choose another file');
      other.type = 'button';
      other.addEventListener('click', reset);
      row.append(again, other);
      out.append(row);
    }
    return out;
  }

  function drawSteps(steps) {
    const list = q('#biz-upload-steps');
    list.replaceChildren();
    for (const step of steps) {
      const item = make('li', `upload-step is-${step.state}`);
      item.dataset.step = step.key;
      const mark = { done: '✓', doing: '', failed: '✕', todo: '•' }[step.state] || '•';
      item.append(make('span', step.state === 'doing' ? 'step-mark spinner' : 'step-mark', mark));
      item.append(make('span', 'step-label', step.state === 'doing' ? `${step.label}…` : step.label));
      if (step.detail && step.state === 'done') item.append(make('span', 'step-detail', step.detail));
      list.append(item);
    }
    const bar = q('#biz-upload-bar');
    const done = steps.filter(s => s.state === 'done').length;
    const counting = steps.find(s => s.key === 'check' && s.state === 'doing');
    const part = counting && job && job.progress.total ? job.progress.done / job.progress.total : 0;
    bar.value = Math.round(((done + part) / Math.max(steps.length, 1)) * 100);
  }

  function stopPolling() { clearTimeout(timer); timer = null; }

  function reset() {
    stopPolling();
    job = null;
    edits = {};
    versionFor = null;
    updateExisting = false;
    q('#biz-upload').reset();
    q('#biz-upload-name').textContent = 'No file chosen';
    q('#biz-upload-preview').replaceChildren();
    message('', '');
    show('pick');
  }

  // ---------- 1. send the file ----------
  async function begin(chosen) {
    file = chosen;
    stopPolling();
    edits = {};
    versionFor = null;
    updateExisting = false;
    message('', '');
    show('progress');
    q('#biz-upload-cancel').hidden = false;
    job = { progress: { done: 0, total: 0 } };
    drawSteps([{ key: 'upload', label: 'Uploading file', state: 'doing' }, { key: 'read', label: 'Reading rows', state: 'todo' },
      { key: 'check', label: 'Checking rows', state: 'todo' }, { key: 'match', label: 'Matching software', state: 'todo' }]);
    let answer;
    try {
      answer = await call(`/api/inventory/uploads?filename=${encodeURIComponent(chosen.name)}`,
        { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: chosen });
    } catch {
      return fail('The file could not be sent. Check your connection and try again.');
    }
    if (!answer.body.ok) return fail(answer.body.error);
    track(answer.body);
  }

  // ---------- 2. follow the job ----------
  function track(next) {
    job = next;
    failedPolls = 0;
    lastChange = Date.now();
    lastSeen = '';
    update();
  }

  function update() {
    const seen = JSON.stringify([job.state, job.steps, job.progress]);
    if (seen !== lastSeen) { lastSeen = seen; lastChange = Date.now(); }
    drawSteps(job.steps);
    if (job.state === 'running' || job.state === 'saving') {
      q('#biz-upload-cancel').hidden = job.steps.some(s => s.key === 'save' && s.state === 'done');   // saved: too late to cancel
      if (Date.now() - lastChange > STALL_MS) {   // C4: say exactly what is saved and what is not
        if (job.steps.some(s => s.key === 'save' && s.state === 'done')) return finished();
        return fail('This is taking much longer than it should, so we stopped waiting. Nothing was saved.');
      }
      timer = setTimeout(poll, POLL_MS);
      return;
    }
    stopPolling();
    if (job.state === 'preview') return drawPreview();
    if (job.state === 'done') return finished();
    if (job.state === 'cancelled') { reset(); message('', 'Cancelled. Nothing was saved.'); return undefined; }
    return fail(job.error || 'Something went wrong. Nothing was saved.');
  }

  async function poll() {
    timer = null;
    if (!job || !job.id) return;
    let answer;
    try {
      answer = await call(`/api/inventory/uploads/${encodeURIComponent(job.id)}`);
    } catch {
      failedPolls += 1;
      if (failedPolls >= MAX_FAILED_POLLS) return fail('Lost contact with CRQ. Check your connection and try again.');
      timer = setTimeout(poll, POLL_MS * 2);
      return undefined;
    }
    if (!answer.body.ok) return fail(answer.body.error);
    failedPolls = 0;
    job = answer.body;
    return update();
  }

  function fail(text) {
    stopPolling();
    show('progress');
    q('#biz-upload-cancel').hidden = true;
    if (job && job.steps) drawSteps(job.steps.map(s => (s.state === 'doing' ? { ...s, state: 'failed' } : s)));
    message('error', text, true);
  }

  async function cancel() {
    if (!job || !job.id) { reset(); return; }
    stopPolling();
    const answer = await call(`/api/inventory/uploads/${encodeURIComponent(job.id)}/cancel`, { method: 'POST' }).catch(() => null);
    if (answer && !answer.body.ok && answer.status === 409) {   // already saved: just follow it to the end
      message('', answer.body.error);
      job = answer.body.id ? answer.body : job;
      timer = setTimeout(poll, POLL_MS);
      return;
    }
    reset();
    message('', 'Cancelled. Nothing was saved.');
  }

  // ---------- 3. the preview ----------
  const nameOf = system => {
    const edit = edits[system.key] || {};
    return (edit.name !== undefined ? edit.name : system.name).trim();
  };

  function nameCounts() {
    const counts = new Map();
    for (const s of job.preview.systems) counts.set(nameOf(s).toLowerCase(), (counts.get(nameOf(s).toLowerCase()) || 0) + 1);
    return counts;
  }

  function blocking(system, counts = nameCounts()) {
    const edit = edits[system.key] || {};
    const name = nameOf(system);
    return system.problems.filter(problem => {
      if (problem.includes('How important')) return !edit.criticality;
      if (problem.includes("'Internet'")) return edit.internet_facing === undefined;
      if (problem.includes('already in your list') && updateExisting && system.existing && edit.name === undefined) return false;
      if (problem.includes('no name') || problem.includes('already in your list') || problem.includes('is also on row')) {
        return edit.name === undefined || !name || counts.get(name.toLowerCase()) > 1;
      }
      return true;
    }).concat(edit.name !== undefined && !name ? ['Type a name or skip this row.'] : []);
  }


  function programsText(system) {
    return system.programs.map((p, index) => {
      let version = p.version;
      const choice = system.version_choice;
      if (choice && (index === choice.app || index === choice.server)) {
        const target = (versionFor || job.preview.version_question.default) === 'server' ? choice.server : choice.app;
        version = index === target ? choice.value : null;
      }
      const role = ROLE[p.role] ? ` (${ROLE[p.role]})` : '';
      const odd = version && !/\d/.test(version) ? ' (not a version number: CRQ will ask for it)' : '';   // M7
      return `${p.product}${role} ${version || '– version not known'}${odd}`;
    }).join(' + ') || 'no software';
  }

  function select(options, value, label, onChange) {
    const box = make('select');
    box.setAttribute('aria-label', label);
    if (value === null || value === undefined) {
      const pick = make('option', '', '— pick —');
      pick.value = '';
      box.append(pick);
    }
    for (const [key, text] of options) {
      const option = make('option', '', text);
      option.value = key;
      if (String(value) === key) option.selected = true;
      box.append(option);
    }
    box.addEventListener('change', () => onChange(box.value));
    return box;
  }

  function drawPreview() {
    show('preview');
    message('', '');
    const { preview } = job;
    const box = q('#biz-upload-preview');
    box.replaceChildren();
    const steps = make('ol', 'upload-steps is-compact');
    for (const step of job.steps) {
      const item = make('li', 'upload-step is-done');
      item.append(make('span', 'step-mark', '✓'), make('span', 'step-label', step.label));
      if (step.detail) item.append(make('span', 'step-detail', step.detail));
      steps.append(item);
    }
    box.append(steps);
    box.append(make('h3', 'sub-head', 'Check your list, then save'));
    const summary = make('p', 'upload-summary');
    summary.id = 'biz-preview-summary';
    box.append(summary);

    const question = preview.version_question;
    if (question) {
      const set = make('fieldset', 'version-question');
      set.id = 'biz-version-question';
      set.append(make('legend', '', question.text));
      for (const key of ['server', 'app']) {
        const label = make('label', 'choice');
        const radio = make('input');
        radio.type = 'radio';
        radio.name = 'version_for';
        radio.value = key;
        radio.checked = (versionFor || question.default) === key;
        radio.addEventListener('change', () => { versionFor = key; refreshRows(); });
        label.append(radio, make('span', '', question.options[key]));
        set.append(label);
      }
      set.append(make('p', 'hint', question.why));
      box.append(set);
    }

    if (preview.totals.existing) {   // deep test: the same names again → offer to update them instead of "0 ready"
      const label = make('label', 'check');
      const box2 = make('input');
      box2.type = 'checkbox';
      box2.id = 'biz-update-existing';
      box2.checked = updateExisting;
      box2.addEventListener('change', () => { updateExisting = box2.checked; refreshRows(); });
      label.append(box2, `Update existing systems (${preview.totals.existing} already in your list): use this file's software, versions and answers`);
      box.append(label);
    }

    const wrap = make('div', 'table-wrap');
    const table = make('table', 'biz-table preview-table');
    const head = make('tr');
    for (const title of ['Save', 'System', 'Programs + versions', 'How important', 'Internet', 'Row check']) head.append(make('th', '', title));
    const thead = make('thead');
    thead.append(head);
    const body = make('tbody');
    body.id = 'biz-preview-rows';
    for (const system of preview.systems) body.append(previewRow(system));
    table.append(thead, body);
    wrap.append(table);
    box.append(wrap);

    if (preview.notes.length) {
      const notes = make('details', 'upload-notes');
      notes.append(make('summary', '', `Notes about your file (${preview.notes.length})`));
      const list = make('ul');
      for (const note of preview.notes) list.append(make('li', '', note));
      notes.append(list);
      box.append(notes);
    }
    const actions = make('div', 'form-actions');
    const saveButton = make('button', 'button button-primary');
    saveButton.type = 'button';
    saveButton.id = 'biz-preview-save';
    saveButton.addEventListener('click', save);
    const cancelButton = make('button', 'button', 'Cancel');
    cancelButton.type = 'button';
    cancelButton.id = 'biz-preview-cancel';
    cancelButton.addEventListener('click', cancel);
    actions.append(saveButton, cancelButton);
    box.append(actions);
    refreshRows();
  }

  function previewRow(system) {
    const row = make('tr');
    row.dataset.key = system.key;
    const edit = () => (edits[system.key] = edits[system.key] || {});
    const keep = make('input');
    keep.type = 'checkbox';
    keep.className = 'preview-keep';
    keep.setAttribute('aria-label', `Save ${system.name || `row ${system.rows[0]}`}`);
    keep.addEventListener('change', () => { edit().skip = !keep.checked; refreshRows(); });
    const name = make('input');
    name.value = system.name;
    name.maxLength = 200;
    name.className = 'preview-name';
    name.title = system.name;   // a long name is cut by the box
    name.setAttribute('aria-label', `Name of the system on row ${system.rows[0]}`);
    name.addEventListener('input', () => { edit().name = name.value; refreshRows(); });
    const nameCell = make('td');
    nameCell.append(name, make('span', 'hint preview-row', `row ${system.rows.join(', ')}`));
    const tier = select(TIERS, system.criticality, 'How important', value => { edit().criticality = value; refreshRows(); });
    const internet = select([['true', 'Yes'], ['false', 'No']], system.internet_facing, 'Reachable from the internet',
      value => { edit().internet_facing = value === 'true'; refreshRows(); });
    const cells = [make('td'), nameCell, make('td', 'preview-programs'), make('td'), make('td'), make('td', 'preview-problems')];
    cells[0].append(keep);
    cells[3].append(tier);
    cells[4].append(internet);
    row.append(...cells);
    return row;
  }

  function refreshRows() {
    let ready = 0;
    let needFix = 0;
    let skipped = 0;
    let updating = 0;
    let already = 0;   // M6: in the list already is not a mistake
    const counts = nameCounts();
    for (const system of job.preview.systems) {
      const row = q(`#biz-preview-rows tr[data-key="${CSS.escape(system.key)}"]`);
      const problems = blocking(system, counts);
      const chosen = (edits[system.key] || {}).skip;
      const skip = chosen === undefined ? !!system.skip : chosen;   // a row hidden in Excel starts unticked
      row.querySelector('.preview-programs').textContent = programsText(system);
      row.querySelector('.preview-keep').checked = !skip && !problems.length;
      row.querySelector('.preview-keep').disabled = !!problems.length && !skip;
      const out = row.querySelector('.preview-problems');
      out.replaceChildren();
      for (const text of problems) out.append(make('p', '', text));
      for (const text of system.warnings || []) out.append(make('p', 'preview-warning', text));   // does not stop saving
      if (!problems.length) out.append(make('span', 'hint', skip ? 'skipped' : 'ready to save'));
      row.classList.toggle('has-problem', !!problems.length && !skip);
      row.classList.toggle('is-skipped', skip);
      if (skip) skipped += 1; else if (problems.length && system.existing && problems.every(p => p.includes('already in your list'))) already += 1; else if (problems.length) needFix += 1; else if (updateExisting && system.existing) updating += 1; else ready += 1;
    }
    const totals = job.preview.totals;
    const unsure = job.preview.systems.filter(s => s.programs.some(p => p.unsure)).length;   // on a phone the last column is off screen
    q('#biz-preview-summary').textContent = `${totals.rows} rows read · ${ready} systems ready · `
      + (updating ? `${updating} to update · ` : '') + (already ? `${already} already in your list · ` : '') + `${needFix} need a fix · ${skipped} skipped · `
      + `${totals.recognised} of ${totals.programs} programs recognised (CRQ can check these for problems).`
      + (needFix ? ' Rows that need a fix are not saved: change the name, importance or internet answer in the row. Other mistakes (for example an amount): correct them in your file and upload it again.' : '')
      + (unsure ? ` ${unsure} version${unsure === 1 ? ' was' : 's were'} left empty, because Excel may have changed ${unsure === 1 ? 'it' : 'them'}: see "Row check".` : '');
    const button = q('#biz-preview-save');
    button.textContent = updating && !ready ? `Update ${updating} system${updating === 1 ? '' : 's'}`
      : `Save ${ready} system${ready === 1 ? '' : 's'}${updating ? ` and update ${updating}` : ''}`;
    button.disabled = ready + updating === 0;
  }

  // ---------- 4. save ----------
  async function save() {
    const sent = {};
    for (const system of job.preview.systems) {   // the server says why a row was not saved (L6)
      const edit = { ...(edits[system.key] || {}) };
      if (Object.keys(edit).length) sent[system.key] = edit;
    }
    const preview = job.preview;
    show('progress');
    let answer;
    try {
      answer = await call(`/api/inventory/uploads/${encodeURIComponent(job.id)}/save`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ edits: sent, version_for: versionFor || (preview.version_question || {}).default || null,
                               update_existing: updateExisting }),
      });
    } catch {
      return fail('Saving could not start. Check your connection and try again.');
    }
    if (!answer.body.ok) return fail(answer.body.error);
    track(answer.body);
    return undefined;
  }

  function finished() {
    show('progress');
    q('#biz-upload-cancel').hidden = true;
    const result = job.result;
    const updatedWords = result.updated_systems ? `, ${result.updated_systems} updated` : '';
    const out = message('ok', `Done: ${result.saved_systems} system${result.saved_systems === 1 ? '' : 's'} saved${updatedWords} with ${result.saved_programs} program${result.saved_programs === 1 ? '' : 's'}. ${result.note || (job.state === 'done' ? 'Your risk is up to date.' : 'CRQ is still updating your risk; you can carry on.')}`);
    if (result.skipped.length) {
      out.append(make('p', '', `${result.skipped.length} not saved:`));
      const list = make('ul', 'import-messages');
      for (const item of result.skipped) list.append(make('li', '', `Row ${item.rows.join(', ')} (${item.name}): ${item.reason}`));
      out.append(list);
    }
    const again = make('button', 'button', 'Upload another file');
    again.type = 'button';
    again.id = 'biz-upload-another';
    again.addEventListener('click', () => { reset(); });
    out.append(again);
    document.dispatchEvent(new CustomEvent('crq:upload-saved', { detail: result.names || [] }));
    document.dispatchEvent(new Event('crq:inventory-changed'));
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!q('#biz-upload')) return;   // BLANK-5: this screen is emptied for a redesign
    const input = q('#biz-upload-file');
    const drop = q('#biz-drop');
    const showName = () => { q('#biz-upload-name').textContent = input.files[0] ? input.files[0].name : 'No file chosen'; };
    input.addEventListener('change', showName);
    drop.addEventListener('dragover', event => { event.preventDefault(); drop.classList.add('is-over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('is-over'));
    drop.addEventListener('drop', event => {
      event.preventDefault();
      drop.classList.remove('is-over');
      if (event.dataTransfer.files.length) { input.files = event.dataTransfer.files; showName(); }
    });
    q('#biz-upload').addEventListener('submit', event => {
      event.preventDefault();
      if (!input.files[0]) { message('error', 'Choose an Excel (.xlsx) or CSV file first (or drag it onto the box).'); return; }
      begin(input.files[0]);
    });
    q('#biz-upload-cancel').addEventListener('click', cancel);
    // deep test: opening "Upload CSV list" again starts fresh (Import visible) unless an upload is still running
    window.CRQ.uploadFresh = () => {
      if (job && ['running', 'saving'].includes(job.state)) return;
      reset();
    };
  });
})();
