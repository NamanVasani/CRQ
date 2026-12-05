// Modules (UX-T1, V2): the dashboard is split into modules (Dashboard, My Business, … and the expert modules of the
// Advanced view), one shown at a time.
// The address keeps the module (#assets), so refresh and the Back button work. An address that names a card or a
// glossary word (#security, #term-cve) opens the module that holds it and scrolls to it.
// Also ticks the Dashboard's Getting started checklist from real data (V2-P1: the Dashboard itself is customer.js). Plain JavaScript; server text goes in with textContent (never as HTML).
'use strict';

(() => {
  const q = selector => document.querySelector(selector);

  // ---------- which module is shown ----------
  function route(moveFocus) {
    const wanted = decodeURIComponent(location.hash.slice(1)) || 'home';
    let module = document.getElementById(`mod-${wanted}`);
    let target = null;
    if (!module) {
      target = document.getElementById(wanted);
      module = target?.closest('.module') || q('#mod-home');
    }
    // V2-P4: expert modules are part of the Advanced view; while it is off, say so in Settings instead.
    const note = q('#advanced-note');
    if (note) note.hidden = true;
    if (module.classList.contains('advanced-only') && !document.body.classList.contains('advanced')) {
      if (note) {
        note.textContent = `"${module.querySelector('.module-title').textContent}" is part of the Advanced view. Turn it on below to see it.`;
        note.hidden = false;
      }
      module = q('#mod-settings');
      target = null;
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
    const steps = [...document.querySelectorAll('#checklist li')].filter(step => !step.hidden);
    const done = steps.filter(step => step.dataset.done === 'true').length;
    if (steps.some(step => !step.dataset.done)) return;   // still checking
    q('#checklist-progress').textContent = done === steps.length ? `All ${steps.length} steps done ✓` : `${done} of ${steps.length} steps done`;
  }

  function refreshChecklist() {
    const checks = [
      ['controls', () => getJson('/api/risk/controls').then(data => data.controls.some(control => control.answer))],
      ['snapshot', () => getJson('/api/assessments').then(data => data.assessments.length > 0)],
      ['2fa', () => getJson('/api/auth/2fa').then(data => Boolean(data.enabled))],
      // FIX-M3: the alerts step is shown only when this CRQ can send e-mail or Telegram (alerts always show in the app)
      ['alerts', () => getJson('/api/alerts/channels').then(data => {
        const ready = Boolean(data.ready.email || data.ready.telegram);
        const step = q('#checklist li[data-step="alerts"]');
        if (step) step.hidden = !ready;
        return ready ? Boolean(data.channels.email || data.channels.telegram) : true;
      })],
    ];
    tick('assets', state.assets);
    return Promise.all(checks.map(([step, work]) => work().then(done => { tick(step, done); showProgress(); }).catch(() => {})));
  }

  document.addEventListener('crq:dashboard', event => {
    state.assets = (event.detail.assets || []).length > 0;
    tick('assets', state.assets);
    showProgress();
  });
  for (const name of ['crq:inventory-changed', 'crq:assessment-saved']) document.addEventListener(name, () => refreshChecklist());
  // "Tornado" on a snapshot row: the chart lives in Money at risk, so go there.
  document.addEventListener('crq:show-tornado', () => { location.hash = 'sensitivity'; });

  window.addEventListener('hashchange', () => route(true));
  document.addEventListener('crq:advanced', event => { if (!event.detail) route(false); });   // switched off: leave expert pages
  document.addEventListener('DOMContentLoaded', () => {
    route(false);
    // 2FA and alert channels change inside their own cards; re-check when the person comes back to Start here.
    document.addEventListener('click', event => {
      if (event.target.closest('#security, #alert-channels-card')) setTimeout(refreshChecklist, 1500);
    });
  });
})();
