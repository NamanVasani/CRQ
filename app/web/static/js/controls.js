// Controls questionnaire (S4-T3): yes/no questions; each "yes" applies a documented reduction factor,
// shown next to the question and editable. Plain JavaScript; server text goes in with textContent.
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  async function send(body) {
    const message = q('#controls-message');
    const response = await fetch('/api/risk/controls', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const result = await response.json();
    if (!result.ok) { message.textContent = result.errors.join(' · '); return; }
    message.textContent = '';
    render(result);
    document.dispatchEvent(new Event('crq:inventory-changed'));   // reload the dashboard numbers
  }

  function render(data) {
    const list = q('#controls-list');
    list.replaceChildren();
    for (const control of data.controls) {
      const item = make('li', `control${control.answer ? ' is-on' : ''}`);
      item.dataset.key = control.key;
      const label = make('label', 'check');
      const box = make('input');
      box.type = 'checkbox';
      box.checked = control.answer;
      box.addEventListener('change', () => send({ answers: { [control.key]: box.checked } }));
      label.append(box, document.createTextNode(` ${control.question}`));
      const effects = make('ul', 'control-effects');
      for (const effect of control.effects) {
        const line = make('li');
        const what = effect.kind === 'lambda' ? 'how often' : 'cost per incident';
        line.append(document.createTextNode(`${effect.target_name}: ${what} × `));
        const input = make('input', 'factor');
        input.inputMode = 'decimal';
        input.value = effect.factor;
        input.setAttribute('aria-label', `Reduction factor for ${effect.target_name}`);
        input.addEventListener('change', () => {
          const value = input.value.trim() === '' ? null : Number(input.value);
          send({ factors: { [effect.key]: value } });
        });
        line.append(input, document.createTextNode(` (${effect.why}) `));
        const badge = make('span', `label ${effect.is_default ? 'is-default' : 'is-mine'}`, effect.is_default ? 'Default' : 'Your value');
        badge.title = effect.source;
        line.append(badge);
        line.append(make('span', 'hint', control.answer ? ' · applied' : ' · not applied (answer is "no")'));
        effects.append(line);
      }
      item.append(label, effects);
      list.append(item);
    }
    q('#controls-not-covered').textContent = `Not lowered by any control yet: ${Object.entries(data.not_covered)
      .map(([target, why]) => `${target.replace('_', ' ')} (${why})`).join('; ')}.`;
  }

  const load = () => fetch('/api/risk/controls').then(response => response.json()).then(render).catch(() => {});
  document.addEventListener('DOMContentLoaded', load);
  document.addEventListener('crq:controls-changed', load);   // V2-P2: Security Habits and the Action Plan answer them too
})();
