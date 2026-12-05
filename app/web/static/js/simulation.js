// WF-1 Loss simulation (wireframe "Web app · Loss simulation") and How we calculate (wireframe "Web app · How we
// calculate", reached by links). The chart counts CRQ's simulated years (GET /api/v2/simulation); "What if I fix…"
// asks POST /api/v2/whatif to simulate the ticked Action Plan tasks together; the inputs table lists every number
// the model uses with its basis (sourced / adjusted / your estimate) and its source reports.
'use strict';

(() => {
  const { q, make, getJson, sendJson, rupees } = window.CRQ;
  const WHATIF_MAX = 6;

  function heightClass(count, most) {
    if (!count) return 'h-0';
    return `h-${Math.max(1, Math.round((count / most) * 100))}`;
  }

  function drawChart(chart, summary) {
    const bars = q('#sim-bars');
    const most = Math.max(1, ...chart.bins.map(b => b.count));
    bars.replaceChildren(...chart.bins.map(bin => {
      const bar = make('div', `bar band-${bin.band} ${heightClass(bin.count, most)}`);
      bar.title = `${rupees(bin.from)} – ${rupees(bin.to)}: ${bin.count.toLocaleString('en-IN')} of ${chart.years.toLocaleString('en-IN')} years`;
      return bar;
    }));
    const first = chart.bins.length ? chart.bins[0].from : 0;
    q('#sim-axis').replaceChildren(make('span', '', rupees(first)), make('span', '', rupees(summary.likely_range.high)),
                                   make('span', '', rupees(summary.bad_year.amount)),
                                   make('span', '', chart.cap ? `Turnover cap ${rupees(chart.cap)}` : `${rupees(chart.top)}+`));
  }

  let picked = new Set();
  let asking = 0;
  async function recalc() {
    const mine = ++asking;
    const out = q('#sim-new');
    out.textContent = 'Working it out…';
    const result = await sendJson('/api/v2/whatif', 'POST', { keys: [...picked] });
    if (mine !== asking) return;
    out.textContent = result.ok ? rupees(result.after) : 'Could not work it out. Try again.';
  }

  function drawWhatIf(tasks) {
    const list = q('#sim-whatif-list');
    const top = tasks.slice(0, WHATIF_MAX);
    picked = new Set([...picked].filter(key => top.some(t => t.key === key)));
    q('#sim-whatif-empty').hidden = top.length > 0;
    list.replaceChildren(...top.map(task => {
      const label = make('label', 'check');
      const box = make('input');
      box.type = 'checkbox';
      box.value = task.key;
      box.checked = picked.has(task.key);
      box.addEventListener('change', () => {
        if (box.checked) picked.add(task.key); else picked.delete(task.key);
        recalc();
      });
      label.append(box, task.task);
      return label;
    }));
    recalc();
  }

  let loading = 0;
  async function loadSimulation() {
    const mine = ++loading;
    const summary = await getJson('/api/v2/summary');
    if (mine !== loading || !summary.ok) return;
    q('#sim-empty').hidden = Boolean(summary.has_assets);
    q('#sim-full').hidden = !summary.has_assets;
    if (!summary.has_assets) return;
    q('#sim-expected').textContent = rupees(summary.expected_loss);
    q('#sim-most').textContent = `${rupees(summary.likely_range.low)} – ${rupees(summary.likely_range.high)}`;
    q('#sim-bad').textContent = rupees(summary.bad_year.amount);
    q('#sim-limit-cap').textContent = summary.company_cap
      ? `You can't lose more than your turnover in a year (${rupees(summary.company_cap)})`
      : "You can't lose more than your turnover in a year (add it in Settings so CRQ can apply this)";
    const [chart, plan] = await Promise.all([getJson('/api/v2/simulation'), getJson('/api/v2/actions')]);
    if (mine !== loading) return;
    if (chart.ok && chart.years) {
      q('#sim-sub').textContent = `We played out ${chart.years.toLocaleString('en-IN')} imaginary years for your business`;
      q('#sim-expected-note').textContent = `Average over ${chart.years.toLocaleString('en-IN')} years`;
      drawChart(chart, summary);
    }
    drawWhatIf((plan && plan.tasks) || []);
  }

  // ---------- How we calculate ----------
  const LABELS = { sourced: ['Sourced', 'pill-yellow'], adjusted: ['Adjusted', 'pill-peach'], estimate: ['Estimate', 'pill-grey'],
                   own: ['Your estimate', 'pill-grey'] };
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

  async function loadHowCalc() {
    const [payload, book, summary] = await Promise.all([getJson('/api/dashboard'), getJson('/api/v2/calibration'), getJson('/api/v2/summary')]);
    if (!payload.ok || !book.ok) return;
    q('#hc-result').textContent = summary.has_assets ? `≈ ${rupees(summary.expected_loss)} expected` : 'your expected loss';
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
    if (systems.length) rows.push(inputRow('Cost if a system is hit', `${systems.length} system${systems.length === 1 ? '' : 's'}`, 'own', 'Your estimates in My Business (or a default from importance)'));
    const turnover = summary.turnover_inr;
    rows.push(inputRow('Turnover cap', turnover ? rupees(turnover) : 'Not given', 'own', turnover ? 'Your business profile in Settings' : 'Add it in Settings'));
    q('#hc-rows').replaceChildren(...rows);
  }

  document.addEventListener('crq:page', event => {
    if (event.detail === 'simulation') loadSimulation();
    if (event.detail === 'howcalc') loadHowCalc();
  });
  for (const name of ['crq:inventory-changed', 'crq:risk-changed']) {
    document.addEventListener(name, () => { if (window.CRQ.page() === 'simulation') loadSimulation(); });
  }
})();
