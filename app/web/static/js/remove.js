// "I don't use this": take a system out of CRQ, from My Business or the Dashboard's list. One pop-up that names the system,
// then a bar with Undo (on screen for a minute; the server keeps the system for 10 minutes). A viewer gets no button, and
// the server refuses a viewer anyway. Every text from the server goes in with textContent.
'use strict';

(() => {
  const { q, make, call, sendJson, errorText, say, plural } = window.CRQ;
  const UNDO_MS = 60000;
  const NOTE_MS = 8000;
  let asking = null;    // the system the pop-up is about
  let working = false;
  let timer = null;

  // may this person change things? (asked once; a screen waits for it before it draws its rows)
  let role = null;
  window.CRQ.canChange = () => {
    role = role || call('/api/auth/me').then(me => {
      if (!me.ok) role = null;   // no answer: no button now, ask again next time
      return Boolean(me.org && ['owner', 'analyst'].includes(me.org.role));
    });
    return role;
  };

  const programName = s => [s.vendor && !(s.product || '').toLowerCase().startsWith(s.vendor.toLowerCase()) ? s.vendor : '', s.product, s.version].filter(Boolean).join(' ');

  function ask(asset) {
    if (working) return;
    asking = asset;
    q('#sys-remove-title').textContent = `Remove "${asset.name}" from CRQ?`;
    const programs = (asset.software || []).map(programName);
    const list = q('#sys-remove-programs');
    list.hidden = programs.length < 2;
    list.textContent = `The whole system goes, with its ${plural(programs.length, 'program')}: ${programs.join(', ')}.`;
    say(q('#sys-remove-result'), '', '');
    q('#sys-remove').showModal();
    q('#sys-remove-no').focus();
  }

  window.CRQ.removeButton = asset => {
    const button = make('button', 'linkish sys-remove-open', "I don't use this");
    button.type = 'button';
    button.setAttribute('aria-label', `I don't use this: remove ${asset.name}`);
    button.addEventListener('click', () => ask(asset));
    return button;
  };

  // the bar at the bottom: what happened, and Undo while there is something to undo
  function bar(text, token = '') {
    clearTimeout(timer);
    q('#sys-undo-text').textContent = text;
    const undo = q('#sys-undo-go');
    undo.hidden = !token;
    undo.disabled = false;
    undo.dataset.token = token;
    q('#sys-undo').hidden = false;
    timer = setTimeout(() => { q('#sys-undo').hidden = true; }, token ? UNDO_MS : NOTE_MS);
  }

  const changed = () => document.dispatchEvent(new Event('crq:inventory-changed'));

  async function remove() {
    if (working || !asking) return;
    working = true;
    const { id, name } = asking;
    const buttons = [q('#sys-remove-yes'), q('#sys-remove-no')];
    buttons.forEach(button => { button.disabled = true; });
    buttons[0].textContent = 'Removing…';
    const result = await call(`/api/inventory/assets/${encodeURIComponent(id)}`, { method: 'DELETE' });
    working = false;
    buttons.forEach(button => { button.disabled = false; });
    buttons[0].textContent = 'Yes, remove it';
    if (!result.ok && result.code !== 'not_found') { say(q('#sys-remove-result'), 'error', errorText(result)); return; }
    q('#sys-remove').close();
    if (result.ok) {
      bar(`Removed ${name}. CRQ is updating your ₹ figure, tasks and alerts.`, result.undo);
      q('#sys-undo-go').focus({ preventScroll: true });
    } else bar(`${name} was already removed.`);
    changed();
  }

  async function undo() {
    const button = q('#sys-undo-go');
    if (button.disabled) return;
    button.disabled = true;
    clearTimeout(timer);
    const result = await sendJson('/api/inventory/assets/undo', 'POST', { undo: button.dataset.token });
    if (!result.ok) { bar(errorText(result)); return; }
    bar(`${result.name} is back in your list, as it was.`);
    changed();
  }

  document.addEventListener('DOMContentLoaded', () => {
    q('#sys-remove-yes').addEventListener('click', remove);
    q('#sys-remove-no').addEventListener('click', () => q('#sys-remove').close());
    q('#sys-remove').addEventListener('cancel', event => { if (working) event.preventDefault(); });
    q('#sys-remove').addEventListener('close', () => { asking = null; });
    q('#sys-undo-go').addEventListener('click', undo);
    q('#sys-undo-close').addEventListener('click', () => { clearTimeout(timer); q('#sys-undo').hidden = true; });
  });
})();
