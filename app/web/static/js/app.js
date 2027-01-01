// WF-1: the app shell, styled like the owner's wireframe. One page at a time (#dashboard, #business, #actions,
// #alerts, #reports, #settings and #howcalc), the business card in the sidebar, the alerts
// badge, and the helpers every screen uses (window.CRQ). Every text from the server goes in with textContent.
'use strict';

(() => {
  const PAGES = ['dashboard', 'business', 'actions', 'alerts', 'reports', 'settings', 'howcalc'];
  // merge-habits: pages that were removed; an old link or bookmark lands on the page that took their place
  const MOVED = { simulation: 'dashboard', habits: 'actions' };
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };

  // every call gives up after 30 seconds with a clear message, so nothing hangs
  async function call(url, options = {}) {
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), 30000);
    try {
      const response = await fetch(url, { ...options, signal: stop.signal });
      let data = {};
      try { data = await response.json(); } catch { data = {}; }
      // M3: a refusal with its own reason (a wrong password) says that reason; only a role refusal has none
      if (response.status === 403) return { ok: false, errors: (data.errors && data.errors.length) ? data.errors : ['Your role can only look, not change things. Ask an owner.'] };
      if (!response.ok && data.ok === undefined) data = { ...data, ok: false, errors: data.errors || [data.detail || 'CRQ could not do that. Please try again.'] };
      if (response.ok && data.ok === undefined) data.ok = true;
      return data;
    } catch {
      return { ok: false, errors: ['Could not reach CRQ. Check your internet connection and try again.'] };
    } finally { clearTimeout(timer); }
  }
  const getJson = url => call(url);
  // deep test: the last good answer of a slow screen is kept for this tab, so a screen shows it at once while the
  // fresh one is worked out (never shared between tabs; cleared at log-in and log-out)
  const memo = {
    read(url) { try { return JSON.parse(sessionStorage.getItem(`crq:${url}`) || 'null'); } catch { return null; } },
    write(url, data) { try { if (data && data.ok) sessionStorage.setItem(`crq:${url}`, JSON.stringify(data)); } catch { /* full */ } },
    clear() { try { sessionStorage.clear(); } catch { /* blocked */ } },
  };
  async function fresh(url) {
    const data = await getJson(url);
    memo.write(url, data);
    return data;
  }
  const sendJson = (url, method, body) => call(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const errorText = result => {
    const first = (result.errors || [])[0];
    const text = typeof first === 'string' ? first : (first && (first.text || first.message)) || 'Could not save. Please try again.';
    return text.charAt(0).toUpperCase() + text.slice(1);
  };
  function say(box, kind, text) {
    if (!box) return;
    box.className = `msg ${kind ? `is-${kind}` : ''}`.trim();
    box.textContent = text || '';
  }

  // ₹ in the way Indian owners say it: ₹75,000 · ₹4.2 lakh · ₹1.3 crore
  function indian(value) {
    const whole = Math.round(Math.abs(value)).toString();
    const last = whole.slice(-3);
    const rest = whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',');
    return (value < 0 ? '-' : '') + (rest ? `${rest},${last}` : last);
  }
  function rupees(value) {
    const amount = Number(value) || 0;
    const size = Math.abs(amount);
    const short = (n, unit) => `₹${(Math.round(n * 10) / 10).toFixed(1).replace(/\.0$/, '')} ${unit}`;
    if (size >= 1e7) return short(amount / 1e7, 'crore');
    if (size >= 1e5) return short(amount / 1e5, 'lakh');
    if (size >= 1000) return `₹${indian(Math.round(amount / 100) * 100)}`;
    return `₹${indian(amount)}`;
  }
  // 2026-12-31 → 31 Dec 2026
  function day(iso) {
    const when = new Date(iso);
    return !iso || Number.isNaN(when.getTime()) ? iso || '' : when.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  }
  const plural = (n, word, many) => `${n} ${n === 1 ? word : (many || `${word}s`)}`;

  // what a screen shows when CRQ could not answer: the reason and a button, never a blank page
  function problem(result, retry) {
    const box = make('div', 'card load-error');
    const again = make('button', 'btn btn-dark', 'Try again');
    again.type = 'button';
    again.addEventListener('click', retry);
    box.append(make('p', 'msg is-error', errorText(result || {})), again);
    return box;
  }

  // arrow keys, Home and End move between tabs (the usual keyboard way); only the open tab is a Tab-key stop
  function tabKeys(list) {
    const tabs = [...list.querySelectorAll('[role=tab]')];
    const stops = () => tabs.forEach(tab => { tab.tabIndex = tab.getAttribute('aria-selected') === 'true' ? 0 : -1; });
    new MutationObserver(stops).observe(list, { subtree: true, attributes: true, attributeFilter: ['aria-selected'] });
    stops();
    list.addEventListener('keydown', event => {
      const at = tabs.indexOf(document.activeElement);
      const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: tabs.length - 1 }[event.key];
      if (at < 0 || to === undefined) return;
      event.preventDefault();
      const next = tabs[(to + tabs.length) % tabs.length];
      next.click();
      next.focus();
    });
  }

  // ---------- pages ----------
  const TITLES = { dashboard: 'Dashboard', business: 'My Business', actions: 'Action Plan', alerts: 'Alerts', reports: 'Reports',
                   settings: 'Settings', howcalc: 'How we calculate' };
  let current = null;
  // #reports-insurer, #settings-profile…: a card inside a page (a page calls this again once its data has loaded)
  function toAnchor() {
    const target = /^#(settings|reports)-/.test(location.hash) ? document.getElementById(location.hash.slice(1)) : null;
    if (target) target.scrollIntoView({ block: 'start' });
    return Boolean(target);
  }
  function pageFromHash() {
    const name = (location.hash || '').slice(1).split(/[?-]/)[0];
    return PAGES.includes(name) ? name : 'dashboard';
  }
  function show() {
    const old = (location.hash || '').slice(1).split(/[?-]/)[0];
    if (MOVED[old]) history.replaceState(null, '', `${location.pathname}${location.search}#${MOVED[old]}`);
    const name = pageFromHash();
    for (const page of document.querySelectorAll('[data-page]')) page.hidden = page.dataset.page !== name;
    for (const link of document.querySelectorAll('[data-page-link]')) {
      const on = link.dataset.pageLink === name;
      link.classList.toggle('is-on', on);
      if (on) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    }
    const side = q('#side');   // a phone's ☰ menu is folded again whenever a screen is shown
    if (side && side.classList.contains('is-open')) {
      side.classList.remove('is-open');
      const button = q('#menu-btn');
      if (button) button.setAttribute('aria-expanded', 'false');
    }
    document.title = `${TITLES[name]} · CRQ`;
    const changed = current !== name;
    current = name;
    if (!toAnchor() && changed) window.scrollTo(0, 0);
    document.dispatchEvent(new CustomEvent('crq:page', { detail: name }));
  }

  // ---------- sidebar: the business card, alerts badge and threat data note ----------
  async function sidebar() {
    const [prof, me] = await Promise.all([getJson('/api/v2/profile'), getJson('/api/auth/me')]);
    const name = (prof && prof.business_name) || (me && me.org && me.org.name) || 'Your business';
    q('#org-name').textContent = name;
    const facts = [];
    if (prof && prof.employees) facts.push(plural(prof.employees, 'person', 'people'));
    if (prof && prof.turnover_inr) facts.push(`${rupees(prof.turnover_inr)} turnover`);
    const sector = prof && prof.sector && (prof.sectors || []).find(s => s.key === prof.sector);
    if (facts.length || sector) q('#org-facts').textContent = facts.length ? facts.join(' · ') : sector.label;
    else {
      const link = make('a', '', 'Add your details');
      link.href = '#settings-profile';
      q('#org-facts').replaceChildren(link);
    }
    window.CRQ.profile = prof;
    document.dispatchEvent(new CustomEvent('crq:profile', { detail: prof }));
  }
  async function badge() {
    const data = await getJson('/api/v2/alerts');
    const box = q('#nav-alert-badge');
    const count = data && data.ok ? data.new || 0 : 0;
    box.hidden = !count;
    box.textContent = count ? String(count) : '';
    if (count) box.setAttribute('aria-label', `${count} new`);
  }
  async function feeds() {
    const data = await getJson('/health/feeds');
    if (!data || !data.feeds) return;
    const times = Object.values(data.feeds).map(f => f.last_success_at).filter(Boolean).sort();
    const newest = times[times.length - 1];
    if (!newest) return;
    const hours = (Date.now() - new Date(newest).getTime()) / 36e5;
    const when = hours < 24 ? 'in the last day' : hours < 48 ? 'yesterday' : `on ${new Date(newest).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}`;
    q('#feed-note').textContent = `CRQ last checked for new threats ${when}.`;
  }

  // C3: while CRQ is still downloading or calculating, the screen asks again by itself until the figure is complete
  let waiting = null;
  function again(working, redraw) {
    clearTimeout(waiting);
    if (!working) return;
    const page = current;
    waiting = setTimeout(() => { if (current === page && !document.hidden) redraw(); else again(working, redraw); }, 15000);
  }
  // the one way every screen words the yearly ₹ figure: complete, "at least", or not known yet
  function figureWords(summary, prefix = '≈ ') {
    const figure = summary.figure || { state: 'ready', partial: false };
    if (figure.state === 'working') return 'Still working this out…';
    return `${figure.partial ? 'at least ' : prefix}${rupees(summary.expected_loss)}`;
  }

  function busy(text) {
    const box = q('#busy');
    if (!box) return () => {};
    q('#busy-text').textContent = text || 'Working…';
    box.hidden = false;
    return () => { box.hidden = true; };
  }

  window.CRQ = { q, make, call, getJson, fresh, memo, sendJson, errorText, say, rupees, indian, plural, day, busy, problem, again, figureWords, profile: null,
                 refreshSidebar: sidebar, refreshBadge: badge, toAnchor, page: () => current };

  // deep test: the ☰ menu on phones (folds the sidebar away; closes after picking a screen)
  function menu(open) {
    const side = q('#side');
    const button = q('#menu-btn');
    if (!side || !button) return;
    side.classList.toggle('is-open', open);
    button.setAttribute('aria-expanded', String(open));
  }

  document.addEventListener('DOMContentLoaded', () => {
    const button = q('#menu-btn');
    if (button) button.addEventListener('click', () => menu(!q('#side').classList.contains('is-open')));
    window.addEventListener('hashchange', () => menu(false));
    for (const link of document.querySelectorAll('#side-menu a')) link.addEventListener('click', () => menu(false));
    window.addEventListener('hashchange', show);
    document.querySelectorAll('[role=tablist]').forEach(tabKeys);
    show();
    sidebar();
    badge();
    feeds();
  });
  // any change to the risk (systems, tasks, habits, profile) refreshes every screen that shows it
  for (const event of ['crq:inventory-changed', 'crq:risk-changed']) {
    document.addEventListener(event, () => { memo.clear(); sidebar(); badge(); });
  }
  document.addEventListener('crq:alerts-changed', badge);
})();
