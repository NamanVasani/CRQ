// How we calculate (wireframe "Web app · How we calculate"), reached from the Dashboard's "How we calculate this" link.
// The inputs table lists every number the model uses with its basis (sourced / adjusted / your estimate) and its
// source reports. merge-habits: moved here when the old chart page was removed.
'use strict';

(() => {
  const { q, make, getJson, fresh, memo, rupees } = window.CRQ;
  const LABELS = { sourced: ['Sourced', 'pill-yellow'], adjusted: ['Adjusted', 'pill-peach'], estimate: ['Estimate', 'pill-grey'],
                   own: ['Your estimate', 'pill-grey'], default: ['Default (not entered)', 'pill-grey'] };
  function labelPill(kind) {
    const [text, colour] = LABELS[kind] || LABELS.estimate;
    return make('span', `pill ${colour}`, text);
  }
  function inputRow(name, value, kind, source) {
    const row = make('tr');
    const label = make('td');
    label.append(labelPill(kind));
    row.append(make('td', 'strong', name), make('td', '', value), label, make('td', 'muted', source));
    return row;
  }

  function drawResult(summary) {
    if (summary && summary.ok) q('#hc-result').textContent = summary.has_assets ? `≈ ${rupees(summary.expected_loss)} expected` : 'your expected loss';
  }

  async function loadHowCalc() {
    const saved = memo.read('/api/v2/summary');
    q('#hc-result').textContent = 'working it out…';
    drawResult(saved);
    const [payload, book, summary, reports] = await Promise.all([getJson('/api/dashboard'), getJson('/api/v2/calibration'),
      fresh('/api/v2/summary'), getJson('/api/v2/reports')]);
    drawResult(summary);
    if (!payload.ok || !book.ok) return;
    const constants = Object.fromEntries((book.constants || []).map(c => [c.key, c]));
    const shortName = Object.fromEntries((book.sources || []).map(s => [s.id, s.short]));
    const sourceOf = key => ((constants[key] || {}).sources || []).map(id => shortName[id] || id).join(', ') || 'CRQ rule of thumb';
    const rows = [];
    for (const item of (payload.scenarios && payload.scenarios.items) || []) {
      const lambda = item.inputs.lambda;
      const chance = Math.round((1 - Math.exp(-lambda.value)) * 1000) / 10;
      const ownLambda = !lambda.is_default;
      const lambdaKind = ownLambda ? 'own' : (item.adjusted_for && item.adjusted_for.length ? 'adjusted' : (constants[`scenario.${item.key}.lambda`] || {}).basis);
      rows.push(inputRow(`${item.name} likelihood`, `${chance}% a year`, lambdaKind,
                         ownLambda ? 'You entered this' : sourceOf(`scenario.${item.key}.lambda`) + (item.adjusted_for && item.adjusted_for.length ? ` · ${item.adjusted_for.join(', ')}` : '')));
      const likely = item.inputs.loss_likely;
      rows.push(inputRow(`${item.name}: cost of one attack`, rupees(likely.value), likely.is_default ? (constants[`scenario.${item.key}.loss`] || {}).basis : 'own',
                         likely.is_default ? sourceOf(`scenario.${item.key}.loss`) : 'You entered this'));
    }
    const systems = (payload.assets || []).filter(a => a.loss_likely_inr);
    if (systems.length) {
      // deep test: say "Default (not entered)" when the owner typed no amount (the CSV / quick-add defaults)
      const typed = systems.filter(a => a.loss_source === 'own').length;
      rows.push(inputRow('Cost if a system is hit', `${systems.length} system${systems.length === 1 ? '' : 's'}`, typed ? 'own' : 'default',
                         typed ? `You entered ${typed} of ${systems.length}; the rest use a default from importance`
                               : 'A default from each system\'s importance (add your own figure in My Business)'));
    }
    const turnover = summary.turnover_inr;
    rows.push(inputRow('Turnover cap', turnover ? rupees(turnover) : 'Not given', turnover ? 'own' : 'default',
                       turnover ? 'Your business profile in Settings' : 'A typical small business (₹3 crore) until you add yours in Settings'));
    // fix-8: NVD scores (how bad each weakness is): say honestly when some are not loaded yet
    const nvd = (payload.feeds || {}).nvd;
    if (nvd) {
      const day = nvd.last_success_at ? nvd.last_success_at.slice(0, 10) : '';
      const words = nvd.status === 'partial' ? 'partial — some weaknesses not loaded yet'
        : nvd.status === 'ok' ? `Last updated ${day}` : nvd.status === 'failed' ? `Not updated since ${day || 'never'}` : 'Not checked yet';
      rows.push(inputRow('Weakness scores (NVD)', words, 'sourced',
        'U.S. National Vulnerability Database (CVSS); missing ones are loaded at the next nightly refresh'));
    }
    // CERT-In (Govt. of India): a source for warnings, alerts and priority only; it never changes a ₹ figure
    const certin = reports && reports.ok ? reports.certin : null;
    if (certin) {
      rows.push(inputRow('CERT-In warnings (Govt. of India)', certin.failed ? `CERT-In check not updated since ${certin.last_success || "never"}`
        : (certin.last_success ? `Last updated ${certin.last_success}` : 'Not checked yet'), 'sourced',
      'CERT-In vulnerability notes (cert-in.org.in): used for alerts and priority, not for ₹ figures'));
    }
    q('#hc-rows').replaceChildren(...rows);
  }

  document.addEventListener('crq:page', event => {
    if (event.detail === 'howcalc') loadHowCalc();
  });
})();
