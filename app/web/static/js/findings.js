// Findings with evidence (S3-T6): which CVEs affect which software, with the label and why.
// Plain JavaScript. All text from the server is inserted with textContent (never as HTML).
'use strict';

(() => {
  const LABEL_TEXT = { affected: 'Affected', possibly_affected: 'Possibly affected', unknown: 'Unknown (not assessed)', not_affected: 'Not affected' };
  const MAX_ROWS = 200;
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  let lastLoad = 0;

  function showEvidence(finding) {
    const box = q('#finding-evidence');
    const e = finding.evidence;
    box.replaceChildren();
    const head = make('div', 'evidence-head');
    head.append(make('strong', '', `${finding.cve_id} on ${finding.asset_name}`), make('span', `label is-${finding.label}`, LABEL_TEXT[finding.label]));
    const close = make('button', 'link', 'Close');
    close.type = 'button';
    close.addEventListener('click', () => { box.hidden = true; });
    head.append(close);
    const list = make('dl', 'evidence-list');
    const add = (term, value) => { list.append(make('dt', '', term), make('dd', '', value || '–')); };
    add('Why this label', e.reason);
    add('Software', `${finding.software} · version ${e.version ?? 'not known'}`);
    add('Name match', e.name_match);
    add('NVD product', e.product);
    add('Affected versions', e.ranges.join(' · '));
    add('Source', `${e.source}, data last changed ${e.data_date ? e.data_date.slice(0, 10) : 'unknown'}`);
    if (e.crq_model) add('Second opinion (CRQ model, S6)', `${e.crq_model.text}. ${e.crq_model.source}`);
    if (e.lambda) add(`Yearly rate λ${e.lambda.version ? ` (rule ${e.lambda.version})` : ''}`, e.lambda.text);
    add('Checked', e.checked_at ? new Date(e.checked_at).toLocaleString() : '');
    const plain = make('button', 'button button-small plain-words', 'Explain in plain words');   // S8-T3
    plain.type = 'button';
    plain.dataset.plainWords = `${finding.asset_id}|${finding.cve_id}`;
    box.append(head, list, plain);
    box.hidden = false;
    box.scrollIntoView({ block: 'nearest' });
  }

  async function loadFindings() {
    lastLoad = Date.now();
    let data;
    try {
      data = await (await fetch('/api/findings')).json();
    } catch (error) {
      return;
    }
    const c = data.counts;
    q('#finding-counts').textContent = `${c.affected} affected · ${c.possibly_affected} possibly · ${c.unknown} unknown · ${c.not_affected} not affected`;
    const body = q('#finding-rows');
    body.replaceChildren();
    if (!data.findings.length) {
      const row = make('tr');
      const cell = make('td', 'empty', 'No affected, possible or unknown findings yet. If this is empty, add your software and versions in My assets; software CRQ could not check is listed below.');
      cell.colSpan = 4;
      row.append(cell);
      body.append(row);
    }
    for (const finding of data.findings.slice(0, MAX_ROWS)) {
      const row = make('tr', 'finding-row');
      row.tabIndex = 0;
      row.title = 'Show the evidence';
      const label = make('td');
      label.append(make('span', `label is-${finding.label}`, LABEL_TEXT[finding.label]));
      row.append(make('td', '', finding.asset_name), make('td', '', `${finding.software} ${finding.evidence.version ?? '(no version)'}`),
                 make('td', '', finding.cve_id), label);
      row.addEventListener('click', () => showEvidence(finding));
      row.addEventListener('keydown', event => { if (event.key === 'Enter') showEvidence(finding); });
      body.append(row);
    }
    const unchecked = data.software.filter(item => item.status !== 'checked');
    q('#not-checked-box').hidden = !unchecked.length;
    q('#not-checked-title').textContent = `${unchecked.length} software item(s) CRQ can't check automatically yet`;
    const list = q('#not-checked');
    list.replaceChildren(...unchecked.map(item => make('li', '', `${item.software} ${item.version ?? ''}: ${item.status}`
      + (item.suggestion ? ` Did you mean "${item.suggestion.product}"? (similar spelling, confidence ${item.suggestion.confidence.toFixed(2)}; `
         + 'edit the name in the inventory to use it)' : ''))));
  }

  document.addEventListener('DOMContentLoaded', () => {
    loadFindings();
    document.addEventListener('crq:inventory-changed', loadFindings);
    // A live dashboard update may follow a refresh: reload at most every 15 s.
    document.addEventListener('crq:dashboard', () => { if (Date.now() - lastLoad > 15000) loadFindings(); });
  });
})();
