// "Explain this number" (S4-T7): click (or Enter on) any ₹ figure marked data-explain="kind|ref|field"
// → a panel with inputs → formula → result, data dates and assumptions. Text goes in with textContent.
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

  function dates(value) {
    const list = make('dl', 'evidence-list');
    const add = (term, text) => list.append(make('dt', '', term), make('dd', '', text));
    for (const [name, inner] of Object.entries(value || {})) {
      if (inner && typeof inner === 'object') {
        const entries = Object.entries(inner);
        add(name, entries.length ? entries.map(([k, v]) => `${k}: ${v ? String(v).slice(0, 19).replace('T', ' ') : '–'}`).join(' · ') : '–');
      } else {
        add(name, inner ? String(inner) : '–');
      }
    }
    if (!list.children.length) add('Data dates', 'not applicable (your own inputs, no downloaded data)');
    return list;
  }

  function show(data) {
    const panel = q('#explain-panel');
    const body = q('#explain-body');
    body.replaceChildren();
    q('#explain-title').textContent = data.title;
    const result = make('p', 'explain-result', data.result_text);
    const inputs = make('dl', 'evidence-list');
    for (const input of data.inputs) {
      const term = make('dt', '', input.name);
      const value = make('dd');
      value.append(make('span', '', input.value), make('span', 'explain-source', ` (${input.source})`));
      inputs.append(term, value);
    }
    const steps = make('ol', 'explain-steps');
    data.steps.forEach(step => steps.append(make('li', '', step)));
    const assumptions = make('ul', 'explain-steps');
    data.assumptions.forEach(text => assumptions.append(make('li', '', text)));
    body.append(section('Result', result), section('Inputs', inputs), section('Formula', make('p', '', data.formula)),
                section('Calculation', steps), section('Data dates', dates(data.data_dates)), section('Assumptions', assumptions));
    panel.hidden = false;
    q('#explain-close').focus();
  }

  async function open(key) {
    const [kind, ref, field] = [key.split('|')[0], key.split('|').slice(1, -1).join('|'), key.split('|').at(-1)];
    const params = new URLSearchParams({ kind, ref, field });
    try {
      const response = await fetch(`/api/risk/explain?${params}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      show(data);
    } catch (error) {
      show({ title: 'Could not explain this number', result_text: String(error.message || error), inputs: [], formula: '–',
             steps: [], data_dates: {}, assumptions: [] });
    }
  }

  document.addEventListener('click', event => {
    const target = event.target.closest('[data-explain]');
    if (target) open(target.dataset.explain);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') q('#explain-panel').hidden = true;
    const target = event.target.closest?.('[data-explain]');
    if (target && event.key === 'Enter') open(target.dataset.explain);
  });
  document.addEventListener('DOMContentLoaded', () => {
    q('#explain-close').addEventListener('click', () => { q('#explain-panel').hidden = true; });
  });

  // Used by the other scripts: mark a node as an explainable ₹ figure.
  window.crqExplain = (node, key) => {
    node.dataset.explain = key;
    node.tabIndex = 0;
    node.title = 'Click to see how this number is calculated';
    return node;
  };
})();
