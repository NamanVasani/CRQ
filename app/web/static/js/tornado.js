// Sensitivity analysis, the tornado chart (S4-T6): which input moves the total expected loss most?
// Shows the newest snapshot's analysis, or the one picked in the history. Chart.js is served locally.
'use strict';

(() => {
  const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
  const short = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', notation: 'compact', maximumFractionDigits: 1 });
  const q = selector => document.querySelector(selector);
  let chart = null;

  function colors() {
    const css = getComputedStyle(document.documentElement);
    return { low: css.getPropertyValue('--good').trim(), high: css.getPropertyValue('--bad').trim(),
             text: css.getPropertyValue('--muted').trim(), grid: css.getPropertyValue('--chart-grid').trim() };
  }

  function show(id, analysis) {
    const box = q('#tornado-box');
    const note = q('#tornado-note');
    if (!analysis) {
      box.hidden = true;
      note.textContent = 'Save a snapshot (Assessment history) to see which input matters most.';
      return;
    }
    box.hidden = false;
    const top = analysis.bars[0];
    q('#tornado-title').textContent = `Snapshot #${id}: total expected loss ${inr.format(analysis.base)} per year`;
    if (window.crqExplain) window.crqExplain(q('#tornado-title'), `snapshot|${id}|tornado`);
    note.textContent = `${analysis.nudge}. Top: "${top.name}" moves the total from ${inr.format(top.low)} to ${inr.format(top.high)}. `
      + `Bars within the ± ${inr.format(analysis.base_error)} wobble are marked "(noise)".`;
    const bars = analysis.bars.slice(0, 12);
    const labels = bars.map(bar => bar.name + (bar.within_noise ? ' (noise)' : ''));
    const c = colors();
    const data = {
      labels,
      datasets: [
        { label: 'input lower (× 0.5 / control in place)', data: bars.map(bar => [bar.low, analysis.base]), backgroundColor: c.low },
        { label: 'input higher (× 1.5 / control missing)', data: bars.map(bar => [analysis.base, bar.high]), backgroundColor: c.high },
      ],
    };
    if (typeof Chart === 'undefined') return;   // the note above still explains the top bar
    if (chart) chart.destroy();
    q('#tornado').parentElement.style.height = `${Math.max(220, bars.length * 30 + 60)}px`;
    chart = new Chart(q('#tornado'), {
      type: 'bar',
      data,
      options: {
        indexAxis: 'y', responsive: true, maintainAspectRatio: false, animation: false,
        datasets: { bar: { grouped: false, barPercentage: 0.8 } },
        plugins: {
          legend: { labels: { color: c.text } },
          tooltip: { callbacks: { label: item => {
            const bar = bars[item.dataIndex];
            return item.datasetIndex === 0 ? `${bar.low_label}: ${inr.format(bar.low)}` : `${bar.high_label}: ${inr.format(bar.high)}`;
          } } },
        },
        scales: {
          x: { grid: { color: c.grid }, ticks: { color: c.text, callback: value => short.format(value) } },
          y: { grid: { display: false }, ticks: { color: c.text } },
        },
      },
    });
  }

  async function loadLatest() {
    try {
      const list = (await (await fetch('/api/assessments')).json()).assessments;
      show(list[0]?.id, list[0]?.sensitivity);
    } catch (error) { /* the rest of the page still works */ }
  }

  document.addEventListener('DOMContentLoaded', loadLatest);
  document.addEventListener('crq:assessment-saved', loadLatest);
  document.addEventListener('crq:show-tornado', event => {
    show(event.detail.id, event.detail.sensitivity);
    q('#sensitivity').scrollIntoView({ block: 'nearest' });
  });
})();
