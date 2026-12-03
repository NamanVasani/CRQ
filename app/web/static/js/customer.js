// Customer UI v2 (V2-P1): the Dashboard "Am I safe?" and My Business (list, simple-questions wizard, upload a list).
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
  const errorsOf = result => (result.errors || []).map(e => (typeof e === 'string' ? e : `${e.row ? `row ${e.row}: ` : ''}${e.message}`));

  // ---------- Dashboard ----------
  let summaryRun = 0;   // only the newest answer is drawn (quick changes can answer out of order)
  async function loadSummary() {
    const run = ++summaryRun;
    let data;
    try { data = await getJson('/api/v2/summary'); } catch { return; }
    if (run !== summaryRun) return;
    if (!data || !data.level) return;
    const level = q('#dash-level');
    level.textContent = `${data.level} risk`;
    level.dataset.level = data.level;
    q('#dash-loss').textContent = data.expected_loss_words;
    q('#dash-rule').textContent = data.rule;
    q('#dash-range').textContent = data.likely_range ? `${data.likely_range.words} · ${data.bad_year.words}` : '';
    const cap = q('#dash-cap');   // RISK-T3: the cap note, or a nudge to add the turnover
    cap.replaceChildren();
    if (data.cap_note) {
      cap.append(data.cap_note);
      if (data.set_turnover) cap.append(' ', Object.assign(make('a', '', 'Add your turnover →'), { href: '#business' }));
    }
    cap.hidden = !data.cap_note;
    const biggest = q('#dash-biggest');
    biggest.replaceChildren();
    if (data.biggest_risk) biggest.textContent = data.biggest_risk.text;
    else biggest.append('Nothing yet → ', Object.assign(make('a', '', 'tell CRQ about your business'), { href: '#business' }), '.');
    const quick = q('#dash-quick');
    quick.replaceChildren();
    if (data.quickest_fix) {
      quick.append(data.quickest_fix.text);
      if (q('#mod-actions')) quick.append(' ', Object.assign(make('a', '', 'See the Action Plan →'), { href: '#actions' }));
    } else quick.textContent = 'No fixes needed right now.';
    const recent = q('#dash-recent');
    recent.replaceChildren();
    for (const item of data.recent) {
      const line = make('li', '', item.text);
      if (item.date) line.append(' ', make('span', 'when', `(${item.date})`));
      recent.append(line);
    }
  }

  // ---------- My Business: the list ----------
  const SIZE_WORDS = { small: 'Small', medium: 'Medium', large: 'Large' };
  let sizes = [];
  function sizeOf(asset) {
    if (asset.loss_likely_inr === null || asset.loss_likely_inr === undefined) return null;
    const preset = sizes.find(size => Math.abs(size.likely_inr - asset.loss_likely_inr) < 1 && Math.abs(asset.loss_low_inr - size.likely_inr * 0.25) < 1);
    return preset ? preset.key : 'custom';
  }

  let businessRun = 0;
  async function loadBusiness() {
    const run = ++businessRun;
    const rows = q('#biz-rows');
    let data;
    try {
      // RISK-T2: the sizes follow the turnover band, which may have just changed, so read them again.
      [data, sizes] = await Promise.all([getJson('/api/inventory'), getJson('/api/v2/business/questions').then(r => r.sizes).catch(() => sizes)]);
    } catch { return; }
    if (run !== businessRun) return;
    rows.replaceChildren();
    q('#biz-count').textContent = data.assets.length ? `${data.assets.length} thing(s)` : '';
    if (!data.assets.length) {
      const row = make('tr');
      const cell = make('td', 'empty', 'Nothing here yet → click "Answer simple questions" below, or upload a list.');
      cell.colSpan = 4;
      row.append(cell);
      rows.append(row);
      return;
    }
    for (const asset of data.assets) {
      const row = make('tr');
      const software = asset.software.map(s => s.product).join(', ') || '–';
      const size = sizeOf(asset);
      const sizeCell = make('td');
      if (size === null) sizeCell.append(make('span', 'hint', 'Not sure yet'));
      else if (size === 'custom') sizeCell.append(make('span', 'biz-size', `about ${rupees(asset.loss_likely_inr)}`));
      else sizeCell.append(make('span', 'biz-size', SIZE_WORDS[size]), make('span', 'hint', ` · about ${rupees(asset.loss_likely_inr)}`));
      if (asset.loss_note) sizeCell.append(make('div', 'hint loss-note', asset.loss_note));   // RISK-T2: capped / please check
      const remove = make('button', 'button button-small', 'Remove');
      remove.type = 'button';
      remove.setAttribute('aria-label', `Remove ${asset.name}`);
      remove.addEventListener('click', async () => {
        if (!window.confirm(`Remove ${asset.name} from your business list?`)) return;
        const response = await fetch(`/api/inventory/assets/${encodeURIComponent(asset.id)}`, { method: 'DELETE' });
        q('#biz-list-message').textContent = response.ok ? `${asset.name} removed.` : 'Could not remove it (your role may only look).';
        changed();
      });
      const actions = make('td');
      actions.append(remove);
      row.append(make('td', '', asset.name), make('td', '', software), sizeCell, actions);
      rows.append(row);
    }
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

  function lossBlock(questionId) {
    const box = make('fieldset', 'biz-loss');
    box.hidden = true;
    box.append(make('legend', '', wizard.loss_question));
    const list = make('div', 'biz-choices');
    for (const size of wizard.sizes) {
      const choice = radio(`loss-${questionId}`, size.key, `${size.label}: ${size.words}`, size.key === 'medium');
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
    const turnover = make('fieldset', 'biz-step');
    turnover.dataset.step = 'turnover';
    turnover.append(make('legend', '', 'About how much does your business earn in a year (turnover)?'),
                    make('p', 'hint', 'Used to judge whether your risk is Low, Medium or High for a business of your size, and to keep loss sizes realistic. Optional.'));
    const bandList = make('div', 'biz-choices');
    for (const band of prof.bands) bandList.append(radio('turnover', band.key, band.label, prof.turnover_band === band.key));
    bandList.append(radio('turnover', '', 'Prefer not to say', !prof.turnover_band));
    turnover.append(bandList);
    holder.append(turnover);
    // RISK-T2: the loss sizes follow the turnover answer (Small 0.5%, Medium 2%, Large 5% of turnover).
    bandList.addEventListener('change', () => {
      const band = bandList.querySelector('[name="turnover"]:checked')?.value || '';
      const choices = wizard.sizes_by_band?.[band] || wizard.sizes;
      for (const span of holder.querySelectorAll('span[data-size]')) {
        const size = choices.find(item => item.key === span.dataset.size);
        if (size) span.textContent = `${size.label}: ${size.words}`;
      }
    });
    for (const question of questions.questions) {
      const step = make('fieldset', 'biz-step');
      step.dataset.step = question.id;
      step.append(make('legend', '', question.question));
      const list = make('div', 'biz-choices');
      for (const choice of question.choices) list.append(radio(`q-${question.id}`, choice.value, choice.label, choice.value === 'no'));
      step.append(list);
      const loss = lossBlock(question.id);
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
    const band = form.querySelector('[name="turnover"]:checked')?.value || null;
    return { answers, losses, band };
  }

  async function finish(event) {
    event.preventDefault();
    const out = q('#biz-result');
    const { answers, losses, band } = collect();
    const profileResult = await sendJson('/api/v2/profile', 'PUT', { turnover_band: band || null });
    const result = await sendJson('/api/v2/business/wizard', 'POST', { answers, losses });
    out.replaceChildren();
    if (!result.ok || profileResult.ok === false) {
      out.className = 'import-result is-error';
      for (const text of [...errorsOf(profileResult.ok === false ? profileResult : {}), ...errorsOf(result)]) out.append(make('p', '', text));
      return;
    }
    out.className = 'import-result is-ok';
    out.append(make('p', '', result.created.length ? `Added: ${result.created.join(', ')}.` : 'Nothing new to add.'));
    for (const text of result.warnings || []) out.append(make('p', 'hint', text));
    q('#biz-wizard').hidden = true;
    q('#biz-start').hidden = false;
    changed();
  }

  // ---------- My Business: upload a list ----------
  async function upload(event) {
    event.preventDefault();
    const file = q('#biz-upload-file').files[0];
    const out = q('#biz-upload-result');
    if (!file) return;
    const response = await fetch(`/api/inventory/import?filename=${encodeURIComponent(file.name)}`, { method: 'POST', body: file });
    let result = {};
    try { result = await response.json(); } catch { result = { ok: false, errors: ['Upload failed.'] }; }
    if (response.status === 403) result = { ok: false, errors: ['Your role can only look, not change things. Ask an owner.'] };
    out.replaceChildren();
    out.className = `import-result ${result.ok ? 'is-ok' : 'is-error'}`;
    if (result.ok) {
      out.append(make('p', '', `Added ${result.imported_assets} thing(s) with ${result.imported_software} program(s).`));
      changed();
    }
    for (const text of errorsOf(result)) out.append(make('p', '', text));
  }

  document.addEventListener('DOMContentLoaded', async () => {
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
    q('#biz-upload').addEventListener('submit', upload);
    try { sizes = (await getJson('/api/v2/business/questions')).sizes; } catch { sizes = []; }
    loadSummary();
    loadBusiness();
  });
  for (const name of ['crq:inventory-changed', 'crq:assessment-saved']) {
    document.addEventListener(name, () => { loadSummary(); loadBusiness(); });
  }
})();
