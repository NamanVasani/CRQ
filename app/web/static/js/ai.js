// "In plain words" (S8-T3): 2–3 sentences about one weakness on one asset, written by the LOCAL AI
// (Ollama, on this computer) with every number checked, or by CRQ's fixed template when the AI is off.
// The facts used are listed with their sources. S8-T5: each user picks English, Hindi or Gujarati.
// The facts used are listed with their sources. Shown in the explain panel; text goes in with textContent.
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  function section(title, node) {
    const box = make('section', 'explain-section');
    box.append(make('h3', '', title), node);
    return box;
  }

  function show(title, nodes) {
    q('#explain-title').textContent = title;
    q('#explain-body').replaceChildren(...nodes);
    q('#explain-panel').hidden = false;
  }

  let languages = null;
  let current = 'en';

  async function languagePicker(key) {
    if (!languages) {
      try {
        const status = await (await fetch('/api/ai/status')).json();
        languages = status.languages;
        current = status.language;
      } catch (error) {
        languages = { en: 'English' };
      }
    }
    const label = make('label', 'hint', 'Language ');
    const select = make('select');
    select.id = 'plain-language';
    for (const [code, name] of Object.entries(languages)) {
      const option = make('option', '', name);
      option.value = code;
      option.selected = code === current;
      select.append(option);
    }
    select.addEventListener('change', async () => {
      await fetch('/api/ai/language', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
                                        body: JSON.stringify({ language: select.value }) });
      current = select.value;
      open(key);
    });
    label.append(select);
    return label;
  }

  async function open(key) {
    const [assetId, cveId] = key.split('|');
    const title = `In plain words: ${cveId}`;
    show(title, [make('p', 'hint', 'Writing… the local AI can take up to a minute the first time.')]);
    try {
      const response = await fetch('/api/ai/explain', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ asset_id: assetId, cve_id: cveId }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `failed (${response.status})`);
      const facts = make('dl', 'evidence-list');
      for (const fact of data.facts) {
        const value = make('dd');
        value.append(make('span', '', fact.text), make('span', 'explain-source', ` (${fact.source})`));
        facts.append(make('dt', '', fact.name), value);
      }
      const by = make('p', 'hint', data.source_text + (data.cached ? ' · saved earlier' : ''));
      const nodes = [await languagePicker(key), make('p', 'explain-result plain-text', data.text), by];
      if (data.note) nodes.push(make('p', 'hint', `Note: ${data.note}`));
      nodes.push(section('Facts used, and where they come from', facts));
      show(title, nodes);
    } catch (error) {
      show(title, [make('p', '', `Could not explain this: ${error.message || error}`)]);
    }
  }

  document.addEventListener('click', event => {
    const target = event.target.closest('[data-plain-words]');
    if (target) {
      event.stopPropagation();
      open(target.dataset.plainWords);
    }
  });
})();
