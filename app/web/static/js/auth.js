// Session helpers for every CRQ page (S7-T1). Loaded first.
// 1. Every request that changes data gets the CSRF token (X-CSRF-Token header), read from the crq_csrf
//    cookie that only CRQ's own pages can read. Other websites can't, so they can't forge requests.
// 2. If the session has ended (401), go to the login page.
// 3. The top bar shows who is logged in, with a Log out button.
'use strict';

(() => {
  const csrf = () => (document.cookie.split('; ').find(part => part.startsWith('crq_csrf=')) || '').slice('crq_csrf='.length);
  const plainFetch = window.fetch.bind(window);
  // Go to the login page only once, even when several requests get 401 at the same moment
  // (two navigations at once abort each other: seen as a flaky browser test in S7-T3).
  let leaving = false;
  const toLogin = () => {
    if (leaving) return;
    leaving = true;
    location.assign('/login');
  };

  window.fetch = async (input, options = {}) => {
    const method = (options.method || 'GET').toUpperCase();
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
      const headers = new Headers(options.headers || {});
      headers.set('X-CSRF-Token', decodeURIComponent(csrf()));
      options = { ...options, headers };
    }
    const response = await plainFetch(input, options);
    if (response.status === 401) toLogin();
    return response;
  };

  window.crqLogout = async () => {
    leaving = true;   // the page's other requests now get 401; only this navigation happens
    try { sessionStorage.clear(); } catch { /* blocked */ }   // deep test: no saved screen outlives the log-in
    await plainFetch('/api/auth/logout', { method: 'POST', headers: { 'X-CSRF-Token': decodeURIComponent(csrf()) } });
    location.assign('/login');
  };

  document.addEventListener('DOMContentLoaded', async () => {
    const box = document.querySelector('#user-box');
    if (!box) return;
    try {
      const me = await (await window.fetch('/api/auth/me')).json();
      document.querySelector('#user-email').textContent = me.email || '';
      document.dispatchEvent(new CustomEvent('crq:me', { detail: me }));
    } catch (error) { /* the page still works */ }
    document.querySelector('#logout').addEventListener('click', () => window.crqLogout());
  });
})();
