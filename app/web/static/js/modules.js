// Modules (UX-T1): the dashboard is split into modules (Start here, My assets, Weaknesses found, …), one shown at a time.
// The address keeps the module (#assets), so refresh and the Back button work. An address that names a card or a
// glossary word (#security, #term-cve) opens the module that holds it and scrolls to it.
// Also fills the Start here page: the ₹ summary, the top 3 risks and the Getting started checklist, which ticks
// itself from real data. Plain JavaScript; server text goes in with textContent (never as HTML).
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
  const inr = (value, error) => (window.crqInrWithError ? window.crqInrWithError(value, error) : money.format(value));
  const explain = (node, key) => (window.crqExplain ? window.crqExplain(node, key) : node);

  // ---------- which module is shown ----------
  function route(moveFocus) {
    const wanted = decodeURIComponent(location.hash.slice(1)) || 'home';
    let module = document.getElementById(`mod-${wanted}`);
    let target = null;
    if (!module) {
      target = document.getElementById(wanted);
      module = target?.closest('.module') || q('#mod-home');
    }
    for (const each of document.querySelectorAll('.module')) each.hidden = each !== module;
    for (const link of document.querySelectorAll('[data-module-link]')) {
      if (link.dataset.moduleLink === module.dataset.module) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    document.title = `${module.querySelector('.module-title').textContent} · CRQ`;
    if (target) {
      target.scrollIntoView({ block: 'start' });
      if (target.tabIndex >= 0 || target.hasAttribute('tabindex')) target.focus({ preventScroll: true });
    } else {
      window.scrollTo(0, 0);
      if (moveFocus) module.querySelector('.module-title').focus({ preventScroll: true });
    }
    if (module.dataset.module === 'home') refreshChecklist();
  }

  // ---------- Start here: ₹ summary and top 3 risks ----------
  function renderHome(data) {
    q('#home-ale').textContent = inr(data.aggregate_ale || 0, data.aggregate_ale_error);
    q('#home-p95').textContent = money.format(data.aggregate_p95 || 0);
    const list = q('#home-top');
    list.replaceChildren();
    const top = (data.assets || []).filter(asset => asset.ale > 0).slice(0, 3);
    if (!top.length) {
      const item = make('li', 'empty');
      item.append(document.createTextNode('No risks to show yet → '), Object.assign(make('a', '', 'add your assets and software'), { href: '#assets' }),
                  document.createTextNode(' first.'));
      list.append(item);
    }
    for (const asset of top) {
      const item = make('li');
      const weak = asset.cves.length ? `${asset.cves.length} known weakness(es)` : 'no known weaknesses listed';
      item.append(make('strong', '', asset.name), document.createTextNode(' · '),
                  explain(make('span', 'home-top-ale', `${inr(asset.ale, asset.ale_error)} per year`), `asset|${asset.id}|ale`),
                  make('span', 'hint', ` · ${weak}`));
      list.append(item);
    }
  }

  // ---------- Getting started checklist: each step ticks itself from real data ----------
  const state = { assets: null };
  const getJson = async url => (await fetch(url)).json();

  function tick(step, done) {
    const item = q(`#checklist li[data-step="${step}"]`);
    if (!item || done === null) return;
    item.dataset.done = done ? 'true' : 'false';
    item.querySelector('.step-state').textContent = done ? 'Done ✓' : 'To do';
  }

  function showProgress() {
    const steps = [...document.querySelectorAll('#checklist li')];
    const done = steps.filter(step => step.dataset.done === 'true').length;
    if (steps.some(step => !step.dataset.done)) return;   // still checking
    q('#checklist-progress').textContent = done === steps.length ? `All ${steps.length} steps done ✓` : `${done} of ${steps.length} steps done`;
  }

  function refreshChecklist() {
    const checks = [
      ['controls', () => getJson('/api/risk/controls').then(data => data.controls.some(control => control.answer))],
      ['snapshot', () => getJson('/api/assessments').then(data => data.assessments.length > 0)],
      ['2fa', () => getJson('/api/auth/2fa').then(data => Boolean(data.enabled))],
      ['alerts', () => getJson('/api/alerts/channels').then(data => Boolean(data.channels.email || data.channels.telegram))],
    ];
    tick('assets', state.assets);
    return Promise.all(checks.map(([step, work]) => work().then(done => { tick(step, done); showProgress(); }).catch(() => {})));
  }

  document.addEventListener('crq:dashboard', event => {
    renderHome(event.detail);
    state.assets = (event.detail.assets || []).length > 0;
    tick('assets', state.assets);
    showProgress();
  });
  for (const name of ['crq:inventory-changed', 'crq:assessment-saved']) document.addEventListener(name, () => refreshChecklist());
  // "Tornado" on a snapshot row: the chart lives in Money at risk, so go there.
  document.addEventListener('crq:show-tornado', () => { location.hash = 'sensitivity'; });

  window.addEventListener('hashchange', () => route(true));
  document.addEventListener('DOMContentLoaded', () => {
    route(false);
    // 2FA and alert channels change inside their own cards; re-check when the person comes back to Start here.
    document.addEventListener('click', event => {
      if (event.target.closest('#security, #kev-alerts')) setTimeout(refreshChecklist, 1500);
    });
  });
})();
