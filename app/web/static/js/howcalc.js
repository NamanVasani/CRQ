// How we calculate (wireframe "Web app · How we calculate"), reached from the Dashboard's "How we calculate this" link.
// The inputs table lists every number the model uses with its basis (sourced / adjusted / your estimate) and its
// source reports. merge-habits: moved here when the old chart page was removed.
'use strict';

(() => {
  const { q, make, getJson, fresh, memo, rupees, figureWords } = window.CRQ;
  const LABELS = { sourced: ['Published', 'pill-yellow'], adjusted: ['Adjusted', 'pill-peach'], estimate: ['Typical', 'pill-grey'],
                   own: ['Yours', 'pill-outline'], part: ['Partly yours', 'pill-outline'], default: ['Typical', 'pill-grey'] };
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
    if (summary && summary.ok) q('#hc-result').textContent = summary.has_assets ? `${figureWords(summary)} expected` : 'your expected loss';
  }

  async function loadHowCalc() {
    const saved = memo.read('/api/v2/summary');
    q('#hc-result').textContent = 'working it out…';
    drawResult(saved);
    const [payload, book, summary, reports] = await Promise.all([getJson('/api/dashboard'), getJson('/api/v2/calibration'),
      fresh('/api/v2/summary'), getJson('/api/v2/reports')]);
    drawResult(summary);
    if (!payload.ok || !book.ok) {
      const cell = make('td');
      cell.colSpan = 4;
      cell.append(window.CRQ.problem(payload.ok ? book : payload, loadHowCalc));
      const row = make('tr');
      row.append(cell);
      q('#hc-rows').replaceChildren(row);
      return;
    }
    const constants = Object.fromEntries((book.constants || []).map(c => [c.key, c]));
    const shortName = Object.fromEntries((book.sources || []).map(s => [s.id, s.short]));
    const sourceOf = key => ((constants[key] || {}).sources || []).map(id => shortName[id] || id).join(', ') || 'A careful guess by CRQ';
    const rows = [];
    for (const item of (payload.scenarios && payload.scenarios.items) || []) {
      const lambda = item.inputs.lambda;
      const chance = Math.round((1 - Math.exp(-lambda.value)) * 1000) / 10;
      const ownLambda = !lambda.is_default;
      const lambdaKind = ownLambda ? 'own' : (item.adjusted_for && item.adjusted_for.length ? 'adjusted' : (constants[`scenario.${item.key}.lambda`] || {}).basis);
      rows.push(inputRow(`${item.name}: chance in a year`, `${chance}%`, lambdaKind,
                         ownLambda ? 'You entered this' : sourceOf(`scenario.${item.key}.lambda`) + (item.adjusted_for && item.adjusted_for.length ? ` · ${item.adjusted_for.join(', ')}` : '')));
      const likely = item.inputs.loss_likely;
      rows.push(inputRow(`${item.name}: cost of one attack`, rupees(likely.value), likely.is_default ? (constants[`scenario.${item.key}.loss`] || {}).basis : 'own',
                         likely.is_default ? sourceOf(`scenario.${item.key}.loss`) : 'You entered this'));
    }
    const systems = (payload.assets || []).filter(a => a.loss_likely_inr);
    if (systems.length) {
      // deep test: say "Default (not entered)" when the owner typed no amount (the CSV / quick-add defaults)
      const typed = systems.filter(a => a.loss_source === 'own').length;
      rows.push(inputRow('Cost if a system is hit', `${systems.length} system${systems.length === 1 ? '' : 's'}`, !typed ? 'default' : typed < systems.length ? 'part' : 'own',
                         typed === systems.length ? 'You entered these'
                           : `${typed ? `You entered ${typed} of ${systems.length}. The rest use` : 'CRQ uses'} a typical cost that follows how important each system is`));
    }
    const cap = summary.ok ? summary.company_cap : null;   // one year's turnover, when the owner gave it
    rows.push(inputRow('The most a bad year can cost', cap ? rupees(cap) : 'Turnover not given', cap ? 'own' : 'default',
                       cap ? 'One year of your turnover, from Settings' : 'CRQ uses a typical small business (₹3 crore turnover) until you add yours in Settings'));
    // fix-8: the U.S. vulnerability database's scores: say honestly when some are not loaded yet
    const nvd = (payload.feeds || {}).nvd;
    if (nvd) {
      const day = nvd.last_success_at ? window.CRQ.day(nvd.last_success_at) : '';
      const words = nvd.status === 'partial' ? 'Partly loaded, the rest follows tonight'
        : nvd.status === 'ok' ? `Last updated ${day}` : nvd.status === 'failed' ? `Not updated since ${day || 'never'}` : 'Not checked yet';
      rows.push(inputRow('Known problems in each program', words, 'sourced',
        'The US government\'s public list of known problems. How likely each one is to be attacked comes from two more public sources: a daily score from the security group FIRST, and the US cyber agency\'s list of problems attackers really use'));
    }
    // CERT-In (Govt. of India): a source for warnings, alerts and priority only; it never changes a ₹ figure
    const certin = reports && reports.ok ? reports.certin : null;
    if (certin) {
      rows.push(inputRow('CERT-In warnings (Govt. of India)', certin.failed ? `Not updated since ${window.CRQ.day(certin.last_success) || 'the start'}`
        : (certin.last_success ? `Last updated ${window.CRQ.day(certin.last_success)}` : 'Not checked yet'), 'sourced',
      'Warnings of the Indian government\'s cyber security agency (cert-in.org.in). Used for alerts and order, not for ₹ figures'));
    }
    q('#hc-rows').replaceChildren(...rows);
  }

  document.addEventListener('crq:page', event => {
    if (event.detail === 'howcalc') loadHowCalc();
  });
})();
