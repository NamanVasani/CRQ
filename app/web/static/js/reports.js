// WF-1 Reports (wireframe "Web app · Reports", with the wireframe's Readiness screen as a section).
// The one-line owner summary is built from GET /api/v2/summary, /api/v2/actions and POST /api/v2/whatif; the three
// reports open as print-ready pages (Download PDF opens the browser's Save as PDF); Readiness comes from
// GET /api/v2/reports; "Sent before" from GET /api/v2/reports/sent.
'use strict';

(() => {
  const { q, make, getJson, fresh, memo, rupees } = window.CRQ;

  // deep test: the one line uses the summary's own Top 3 (no extra round trips); the last one of this tab shows at once
  function drawQuote(summary) {
    const box = q('#rp-quote');
    if (!summary || !summary.ok) return;
    if (!summary.has_assets) {
      box.textContent = 'Add your systems in My Business and CRQ writes your one-line summary here.';
      return;
    }
    const top = summary.top_fixes || [];
    // fix-8: the same honest words as the Dashboard (how often, how much, and the average)
    const words = summary.likely_range && summary.likely_range.words;
    let text = words ? `“${words}` : `“You could lose about ${rupees(summary.expected_loss)} this year.`;
    if (top.length) {
      const cost = top.reduce((sum, t) => sum + (t.cost_inr || 0), 0);
      const things = top.length === 1 ? 'this 1 thing' : `these ${top.length} things`;
      text += ` Do ${things}, which cost ${cost ? `about ${rupees(cost)}` : 'nothing'}, and your risk drops to about ${rupees(summary.top_after)}.`;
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
    q('#rp-sent').replaceChildren(...rows.map(row => {
      const line = make('tr');
      const at = new Date(row.at);
      const date = Number.isNaN(at.getTime()) ? row.at : at.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
      line.append(make('td', 'strong', row.report), make('td', 'muted', row.by), make('td', 'muted', date));
      return line;
    }));
  }

  async function load() {
    const [data] = await Promise.all([getJson('/api/v2/reports'), quote(), sent()]);
    if (data.ok) readiness(data);
    if (data.ok && data.certin) q('#rp-certin').textContent = data.certin.line;
  }

  document.addEventListener('crq:page', event => { if (event.detail === 'reports') load(); });
  // after a report was opened in a new tab, coming back shows it under "Sent before"
  window.addEventListener('focus', () => { if (window.CRQ.page() === 'reports') sent(); });
  document.addEventListener('DOMContentLoaded', () => {
    for (const link of document.querySelectorAll('#page-reports a[target="_blank"]')) {
      link.addEventListener('click', () => setTimeout(sent, 1500));
    }
  });
})();
