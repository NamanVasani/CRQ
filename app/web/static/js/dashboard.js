// CRQ dashboard (S1-T12). Plain JavaScript; Chart.js is served locally from /static/vendor.
// All text from the server is inserted with textContent (never as HTML).
'use strict';

const FEED_NAMES = { epss: 'EPSS', kev: 'KEV', nvd: 'NVD' };
const STALE_AFTER_HOURS = 48;
const TREND_POINTS = 90;

const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
const moneyShort = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', notation: 'compact', maximumFractionDigits: 1 });
const percent = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 1 });

// "₹12.4 lakh ± 0.2 lakh" (S4-T5): rounded to what the ± (randomness, 95%) allows; same rule as app/risk/convergence.py.
function inrWithError(value, error) {
  for (const [size, name] of [[1e7, 'crore'], [1e5, 'lakh']]) {
    if (value >= size) {
      if (!error) return `₹${(value / size).toFixed(1)} ${name}`;
      const decimals = Math.min(3, Math.max(1, -Math.floor(Math.log10(error / size))));
      return `₹${(value / size).toFixed(decimals)} ${name} ± ${(error / size).toFixed(decimals)} ${name}`;
    }
  }
  const step = error && error >= 1 ? 10 ** Math.floor(Math.log10(error)) : 1;
  const plain = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  const text = `₹${plain.format(Math.round(value / step) * step)}`;
  return error ? `${text} ± ${plain.format(Math.round(error / step) * step)}` : text;
}
window.crqInrWithError = inrWithError;

const $ = selector => document.querySelector(selector);
let latest = null;
let connection = 'connecting';
let lastChartSequence = null;
let trendChart = null;
let curveChart = null;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// How old the threat data really is (its last successful download), not when this page was updated.
function ago(iso) {
  const seconds = Math.max(0, Math.floor((Date.now() - new Date(iso)) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return `${Math.floor(seconds / 86400)} d ago`;
}

function feedState(feed) {
  if (feed.status === 'ok' && feed.last_success_at
      && (Date.now() - new Date(feed.last_success_at)) / 3600000 > STALE_AFTER_HOURS) return 'stale';
  return feed.status;
}

function renderFeeds() {
  const list = $('#feeds');
  list.replaceChildren();
  for (const [source, feed] of Object.entries(latest?.feeds || {})) {
    const state = feedState(feed);
    const item = el('li', `chip feed is-${state}`);
    item.title = feed.error || '';
    item.append(el('span', 'dot'), el('strong', '', FEED_NAMES[source] || source));
    const age = feed.last_success_at ? `data from ${ago(feed.last_success_at)}` : 'no complete refresh yet';
    const note = { failed: ' · last refresh failed', partial: ' · last refresh partly failed', stale: ' · out of date' }[state] || '';
    const saved = feed.cache?.source_date ? ` · saved copy dated ${feed.cache.source_date.slice(0, 10)}` : '';
    item.append(document.createTextNode(` ${age}${note}${saved}`));
    list.append(item);
  }
}

function renderLastRefresh() {
  const job = latest?.last_refresh;
  const box = $('#last-refresh');
  if (!job) { box.textContent = 'Last refresh: not yet'; return; }
  const when = job.finished_at || job.started_at;
  const reason = job.status === 'ok' ? '' : job.status === 'running' ? ' (running now)' : `: ${job.error || 'no reason recorded'}`;
  box.textContent = `Last refresh: ${ago(when)} · ${job.status}${reason}`;
  box.className = `last-refresh is-${job.status}`;
}

// R1-C: owners see one calm, true sentence about the threat data; "Degraded…" and the details stay in the Advanced view.
// The daily lists (KEV, EPSS) decide it; the big NVD list is a saved copy that is allowed to be older (it rarely changes
// for old programs, and without an API key NVD often answers "too many requests", which is not the owner's problem).
const OWNER_STALE_DAYS = 3;
function ownerFreshness() {
  const feeds = latest?.feeds || {};
  const daily = ['kev', 'epss'].map(name => feeds[name]).filter(Boolean);
  const times = (daily.length ? daily : Object.values(feeds)).map(feed => feed.last_success_at);
  if (!times.length || times.some(time => !time)) return { text: 'Threat data: first download not finished yet', stale: true };
  const oldest = Math.min(...times.map(time => new Date(time).getTime()));
  const days = Math.floor((Date.now() - oldest) / 86400000);
  if (days < 1) return { text: 'Threat data up to date', stale: false };
  const words = days === 1 ? '1 day' : `${days} days`;
  return { text: `Threat data last updated ${words} ago`, stale: days >= OWNER_STALE_DAYS };
}

function renderStatus() {
  const chip = $('#status-chip');
  const state = connection === 'open' ? (latest?.poll_status?.state || 'starting') : connection;
  const expert = document.body.classList.contains('advanced');
  if (!expert && connection === 'open' && latest && (state === 'live' || state === 'degraded')) {
    const fresh = ownerFreshness();
    chip.className = `chip ${fresh.stale ? 'is-stale' : 'is-live'}`;
    chip.title = state === 'degraded' ? 'Some threat data could not be refreshed this time. Details: Settings → Show advanced details.' : '';
    $('#status-text').textContent = fresh.text;
    return;
  }
  chip.title = '';
  const label = { live: 'Live', degraded: 'Degraded: some data failed to refresh', refreshing: 'Refreshing data…',
                  starting: 'Starting…', connecting: 'Connecting…', reconnecting: 'Reconnecting…' }[state] || state;
  chip.className = `chip ${state === 'live' ? 'is-live' : state === 'degraded' ? 'is-degraded' : state === 'reconnecting' ? 'is-offline' : ''}`;
  $('#status-text').textContent = label;
}

function renderKpis(data) {
  $('#kpi-ale').textContent = inrWithError(data.aggregate_ale || 0, data.aggregate_ale_error);
  $('#kpi-ale-hint').textContent = `Average over ${(data.iterations || 10000).toLocaleString('en-IN')} simulated years (ALE); ± is the wobble from randomness (95%)`;
  $('#kpi-p95').textContent = money.format(data.aggregate_p95 || 0);
  $('#kpi-p50').textContent = money.format(data.aggregate_p50 || 0);
  const top = data.assets[0];
  $('#kpi-top').textContent = top ? top.name : '–';
  $('#kpi-top-ale').textContent = top ? `${inrWithError(top.ale, top.ale_error)} expected per year` : '–';
  if (top && window.crqExplain) window.crqExplain($('#kpi-top-ale'), `asset|${top.id}|ale`);
}

function explainable(node, key) {   // S4-T7: click → "explain this number"
  return window.crqExplain ? window.crqExplain(node, key) : node;
}

function plainWordsButton(assetId, cveId) {   // S8-T3: "In plain words" (local AI or template text)
  const button = el('button', 'link plain-words', 'In plain words');
  button.type = 'button';
  button.dataset.plainWords = `${assetId}|${cveId}`;
  return button;
}

function cveChip(cve, assetId) {
  const chip = el('span', 'cve');
  chip.append(el('code', '', cve.cve_id));
  if (cve.kev) chip.append(el('span', 'kev', 'KEV'));
  const epss = cve.epss === null || cve.epss === undefined ? 'EPSS ?' : `EPSS ${percent.format(cve.epss)}`;
  const cvss = cve.cvss === null || cve.cvss === undefined ? 'CVSS unknown'
    : `CVSS ${cve.cvss.toFixed(1)}${cve.cvss_version ? ` (v${cve.cvss_version})` : ''}`;
  chip.append(el('span', 'meta', `${epss} · ${cvss}`));
  if (cve.crq_model) {   // S6-T7: our own model as a second opinion next to EPSS
    const model = el('span', 'meta crq-model', cve.crq_model.text);
    model.title = cve.crq_model.source;
    chip.append(model);
  }
  if (assetId) chip.append(plainWordsButton(assetId, cve.cve_id));
  return chip;
}

function renderAssets(data) {
  const body = $('#assets');
  body.replaceChildren();
  for (const asset of data.assets) {
    const row = el('tr', asset.newly_flagged ? 'is-new' : '');
    const name = el('td');
    const exposure = `${asset.criticality_tier} tier · ${asset.internet_facing ? 'internet-facing' : 'internal'}`;
    name.append(el('div', 'asset-name', asset.name), el('div', 'asset-type', asset.asset_type), el('div', 'asset-meta', exposure));
    const cves = el('td');
    const list = el('div', 'cves');
    if (asset.cves.length) asset.cves.forEach(cve => list.append(cveChip(cve, asset.id)));
    else list.append(el('span', 'none', 'None listed'));
    cves.append(list);
    const alerts = asset.flags.length;
    row.append(
      name,
      cves,
      explainable(el('td', 'num', inrWithError(asset.ale, asset.ale_error)), `asset|${asset.id}|ale`),
      explainable(el('td', 'num', money.format(asset.p95)), `asset|${asset.id}|p95`),
      el('td', `flag ${alerts ? 'is-active' : 'is-normal'}`, alerts ? `${alerts} active` : 'None'),
    );
    body.append(row);
  }
  $('#asset-count').textContent = `${data.assets.length} assets`;
}

function renderAlerts(data) {
  const box = $('#alerts');
  if (!box) return;   // BLANK-5: the live events card lived on the emptied Alerts & Reports screen
  box.replaceChildren();
  $('#alert-count').textContent = data.threats.length ? `${data.threats.length} active` : '';
  if (!data.threats.length) {
    box.append(el('p', 'empty', data.data_mode === 'demo'
      ? 'No alerts yet in this demo session.'
      : 'No alerts. Real mode never shows simulated events.'));
    return;
  }
  for (const threat of data.threats) {
    const card = el('article', `alert${threat.newly_flagged ? ' is-new' : ''}`);
    const head = el('div', 'alert-head');
    const time = el('time', '', new Date(threat.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    time.dateTime = threat.timestamp;
    head.append(el('span', '', threat.asset_name), time);
    card.append(head, el('p', '', threat.reason));
    box.append(card);
  }
}

// ---------- charts ----------
function themeColors() {
  const css = getComputedStyle(document.documentElement);
  const value = name => css.getPropertyValue(name).trim();
  return { line: value('--chart-line'), fill: value('--chart-fill'), grid: value('--chart-grid'), text: value('--muted') };
}

function axis(colors, extra) {
  return { grid: { color: colors.grid }, border: { display: false }, ticks: { color: colors.text, maxTicksLimit: 6 }, ...extra };
}

function makeCharts() {
  if (typeof Chart === 'undefined') return;   // the page still works without charts
  const colors = themeColors();
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  const common = { responsive: true, maintainAspectRatio: false, animation: false,
                   plugins: { legend: { display: false } }, interaction: { intersect: false, mode: 'index' } };
  trendChart = new Chart($('#trend'), {
    type: 'line',
    data: { labels: [], datasets: [{ data: [], borderColor: colors.line, backgroundColor: colors.fill, fill: true,
                                     borderWidth: 2, tension: 0.25,
                                     // dots only while there are few points (real mode often has just one)
                                     pointRadius: context => (context.chart.data.labels.length < 3 ? 4 : 0) }] },
    options: { ...common,
      plugins: { ...common.plugins, tooltip: { callbacks: { label: item => money.format(item.parsed.y) } } },
      scales: { x: axis(colors), y: axis(colors, { ticks: { color: colors.text, maxTicksLimit: 5, callback: v => moneyShort.format(v) } }) } },
  });
  curveChart = new Chart($('#curve'), {
    type: 'line',
    data: { datasets: [{ data: [], borderColor: colors.line, backgroundColor: colors.fill, fill: true,
                         borderWidth: 2, pointRadius: 2, tension: 0 }] },
    options: { ...common,
      plugins: { ...common.plugins, tooltip: { callbacks: {
        title: items => `Yearly loss above ${money.format(items[0].parsed.x)}`,
        label: item => `Chance: ${percent.format(item.parsed.y)}` } } },
      scales: {
        x: axis(colors, { type: 'linear', min: 0, ticks: { color: colors.text, maxTicksLimit: 6, callback: v => moneyShort.format(v) } }),
        y: axis(colors, { min: 0, max: 1, ticks: { color: colors.text, maxTicksLimit: 5, callback: v => percent.format(v) } }),
      } },
  });
}

function recolorCharts() {
  const colors = themeColors();
  for (const chart of [trendChart, curveChart]) {
    if (!chart) continue;
    const dataset = chart.data.datasets[0];
    dataset.borderColor = colors.line;
    dataset.backgroundColor = colors.fill;
    for (const scale of Object.values(chart.options.scales)) {
      scale.grid.color = colors.grid;
      scale.ticks.color = colors.text;
    }
    chart.update();
  }
}

function renderCharts(data) {
  if (trendChart && data.sequence !== lastChartSequence) {
    lastChartSequence = data.sequence;
    trendChart.data.labels.push(new Date(data.generated_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    trendChart.data.datasets[0].data.push(data.aggregate_ale);
    if (trendChart.data.labels.length > TREND_POINTS) {
      trendChart.data.labels.shift();
      trendChart.data.datasets[0].data.shift();
    }
    trendChart.update();
  }
  if (curveChart && data.portfolio_curve) {
    curveChart.data.datasets[0].data = data.portfolio_curve.map(point => ({ x: point.loss_inr, y: point.probability }));
    curveChart.update();
  }
}

// ---------- updates ----------
function render(data) {
  latest = data;
  $('#company').textContent = data.company;
  $('#demo-badge').hidden = data.data_mode !== 'demo';
  renderStatus();
  renderFeeds();
  renderLastRefresh();
  renderKpis(data);
  renderCharts(data);
  renderAssets(data);
  renderAlerts(data);
  document.dispatchEvent(new CustomEvent('crq:dashboard', { detail: data }));   // findings (S3-T6) and scenarios (S4-T2) cards refresh
}

function connect() {
  const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  socket.onopen = () => { connection = 'open'; renderStatus(); };
  socket.onmessage = event => render(JSON.parse(event.data));
  socket.onclose = () => {
    connection = 'reconnecting';
    renderStatus();
    setTimeout(connect, 2000);
  };
}

document.addEventListener('DOMContentLoaded', () => {
  makeCharts();
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', recolorCharts);
  fetch('/api/dashboard').then(response => response.json()).then(render).catch(() => {});
  // inventory.js: after an import or edit, show the new numbers at once.
  document.addEventListener('crq:inventory-changed', () => {
    fetch('/api/dashboard').then(response => response.json()).then(render).catch(() => {});
  });
  connect();
  setInterval(renderFeeds, 30000);   // keep "data from … ago" current
  document.addEventListener('crq:advanced', renderStatus);   // R1-C: owner words or expert detail
});
