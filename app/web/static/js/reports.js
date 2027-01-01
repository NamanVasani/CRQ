// WF-1 Reports (wireframe "Web app · Reports", with the wireframe's Readiness screen as a section).
// The one-line owner summary is built from GET /api/v2/summary, /api/v2/actions and POST /api/v2/whatif; the three
// reports open as print-ready pages ("Save as PDF" opens the browser's print window); Readiness comes from
// GET /api/v2/reports; "Reports you opened" from GET /api/v2/reports/sent.
'use strict';

(() => {
  const { q, make, getJson, fresh, memo, rupees, sendJson, errorText, say } = window.CRQ;
  const FIRST_OPENED = 5;

  // deep test: the one line uses the summary's own Top 3 (no extra round trips); the last one of this tab shows at once
  function drawQuote(summary) {
    const box = q('#rp-quote');
    if (!summary || !summary.ok) {
      if (!memo.read('/api/v2/summary')) box.textContent = 'CRQ could not load your summary. Check your internet connection and reload the page.';
      return;
    }
    if (!summary.has_assets) {
      const link = make('a', '', 'Add your systems');
      link.href = '#business';
      box.replaceChildren(link, ' and CRQ writes your one-line summary here.');
      return;
    }
    const top = summary.top_fixes || [];
    // fix-8: the same honest words as the Dashboard (how often, how much, and the average)
    const words = summary.likely_range && summary.likely_range.words;
    const figure = summary.figure || { state: 'ready', partial: false, notes: [] };
    if (figure.state === 'working') {
      box.textContent = figure.words;
      window.CRQ.again(true, quote);
      return;
    }
    let text = figure.partial ? `“You could lose at least ${rupees(summary.expected_loss)} this year. ${figure.left_out ? 'Phishing, ransomware and payment fraud are not counted yet.' : 'Some programs could not be checked yet.'}`
      : words ? `“${words}` : `“You could lose about ${rupees(summary.expected_loss)} this year.`;
    if (top.length) {
      const cost = top.reduce((sum, t) => sum + (t.cost_inr || 0), 0);
      const things = top.length === 1 ? 'this 1 thing' : `these ${top.length} things`;
      text += ` Do ${things}, which cost ${cost ? `about ${rupees(cost)}` : 'nothing'}, ${summary.top_saved > 0 ? `and your risk drops to about ${rupees(summary.top_after)}` : 'to block real attacks'}.`;
    }
    box.textContent = `${text}”`;
  }

  async function quote() {
    const saved = memo.read('/api/v2/summary');
    if (saved) drawQuote(saved);
    else q('#rp-quote').textContent = 'Working out your summary…';
    drawQuote(await fresh('/api/v2/summary'));
  }

  function readiness(data) {
    const frameworks = (data.compliance && data.compliance.frameworks) || [];
    q('#rp-ready').replaceChildren(...frameworks.map(framework => {
      const col = make('div', 'col c-240');
      const card = make('div', 'card card-fill ready-card');
      const stack = make('div', 'stack-10');
      const head = make('div', 'ready-head');
      head.append(make('strong', '', framework.name.replace(/ \(.*\)$/, '')), make('span', 'muted', `${framework.percent}% ready`));
      const track = make('div', 'track track-light');
      track.append(make('div', `track-fill w-${Math.max(0, Math.min(100, Math.round(framework.percent)))}`));
      stack.append(head, track, make('span', 'text', framework.what));
      if (framework.missing.length) {
        stack.append(make('span', 'eyebrow', 'Gaps to close'));
        const list = make('ul', 'gaps');
        for (const gap of framework.missing.slice(0, 3)) list.append(make('li', '', gap));
        if (framework.missing.length > 3) {
          const more = make('li');
          const link = make('a', '', `and ${framework.missing.length - 3} more in your Action Plan`);
          link.href = '#actions';
          more.append(link);
          list.append(more);
        }
        stack.append(list);
      } else stack.append(make('span', 'eyebrow', 'No gaps found in your answers'));
      card.append(stack);
      col.append(card);
      return col;
    }));
  }

  async function sent() {
    const data = await getJson('/api/v2/reports/sent');
    if (!data.ok) return;
    const rows = data.sent || [];
    q('#rp-sent-empty').hidden = rows.length > 0;
    const lines = rows.map(row => {
      const line = make('tr');
      const at = new Date(row.at);
      const date = Number.isNaN(at.getTime()) ? row.at : at.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
      line.append(make('td', 'strong', row.report), make('td', 'muted', row.by), make('td', 'muted', date));
      return line;
    });
    const older = lines.slice(FIRST_OPENED);
    if (older.length) {
      older.forEach(line => { line.hidden = true; });
      const cell = make('td');
      cell.colSpan = 3;
      const more = make('button', 'linkish', `Show ${older.length} older`);
      more.type = 'button';
      const last = make('tr');
      more.addEventListener('click', () => { older.forEach(line => { line.hidden = false; }); last.remove(); });
      cell.append(more);
      last.append(cell);
      lines.push(last);
    }
    q('#rp-sent').replaceChildren(...lines);
  }

  // the questions insurers ask that no other screen asks (GET/PUT /api/v2/insurer, and how many customer records are
  // kept, from the business profile). The report's "Answer now" links open this card.
  function choiceField(name, label, options, value) {
    const field = make('label', 'field', label);
    const box = make('select');
    box.name = name;
    for (const [key, words] of [['', 'Not answered'], ...options]) {
      const option = make('option', '', words);
      option.value = key;
      box.append(option);
    }
    box.value = value;
    field.append(box);
    return field;
  }
  async function insurer() {
    const [data, prof] = await Promise.all([getJson('/api/v2/insurer'), getJson('/api/v2/profile')]);
    const box = q('#rp-insurer-questions');
    if (!data.ok || !prof.ok) { box.replaceChildren(window.CRQ.problem(data.ok ? prof : data, insurer)); return; }
    const answers = data.answers;
    const words = value => (value === true ? 'yes' : value === false ? 'no' : '');
    const fields = Object.entries(data.questions).map(([key, text]) => choiceField(key, text, [['yes', 'Yes'], ['no', 'No']], words(answers[key])));
    const note = make('label', 'field', 'What happened? (a short note for the insurer)');
    const text = make('textarea', 'input');
    Object.assign(text, { name: 'incidents_note', maxLength: 500, rows: 3, value: answers.incidents_note || '' });
    note.append(text);
    const incidents = fields[fields.length - 1].querySelector('select');
    const sync = () => { note.hidden = incidents.value !== 'yes'; };
    incidents.addEventListener('change', sync);
    sync();
    box.replaceChildren(choiceField('records_band', 'About how many customer or patient records do you keep?',
      (prof.records || []).map(item => [item.key, item.label]), prof.records_band || ''), ...fields, note);
    window.CRQ.toAnchor();   // the card grew: keep it in view when a link opened it
  }
  async function saveInsurer(event) {
    event.preventDefault();
    const form = event.target;
    const out = q('#rp-insurer-result');
    if (!form.elements.records_band) return;
    const value = name => ({ yes: true, no: false }[form.elements[name].value] ?? null);
    say(out, '', 'Saving…');
    q('#rp-insurer-save').disabled = true;
    const saved = await sendJson('/api/v2/insurer', 'PUT', { remote_access: value('remote_access'), payment_checks: value('payment_checks'),
      incidents: value('incidents'), incidents_note: value('incidents') ? form.elements.incidents_note.value : '' });
    const records = saved.ok ? await sendJson('/api/v2/profile', 'PUT', { records_band: form.elements.records_band.value || null }) : saved;
    q('#rp-insurer-save').disabled = false;
    if (!records.ok) { say(out, 'error', errorText(records)); return; }
    say(out, 'ok', 'Saved ✓ The insurer / bank report uses these answers now.');
  }

  async function load() {
    const [data] = await Promise.all([getJson('/api/v2/reports'), quote(), sent(), insurer()]);
    if (data.ok) readiness(data);
    else q('#rp-ready').replaceChildren(window.CRQ.problem(data, load));
    if (data.ok && data.certin) q('#rp-certin').textContent = data.certin.line;
    window.CRQ.toAnchor();   // every card has their full height only now
  }

  document.addEventListener('crq:page', event => { if (event.detail === 'reports') load(); });
  // after a report was opened in a new tab, coming back shows it under "Reports you opened"
  window.addEventListener('focus', () => { if (window.CRQ.page() === 'reports') sent(); });
  document.addEventListener('DOMContentLoaded', () => {
    q('#rp-insurer').addEventListener('submit', saveInsurer);
    for (const link of document.querySelectorAll('#page-reports a[target="_blank"]')) {
      link.addEventListener('click', () => setTimeout(sent, 1500));
    }
  });
})();
