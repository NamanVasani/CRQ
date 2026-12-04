// R1-C: when a save (any request that changes data) takes longer than 300 ms, show "Saving…" with a spinner and
// disable the button that was clicked, so the owner knows CRQ is working and does not click twice.
'use strict';

(() => {
  const DELAY_MS = 300;
  const original = window.fetch.bind(window);
  let running = 0;
  let timer = null;
  const disabled = new Set();

  function show() {
    const box = document.getElementById('busy');
    if (box) box.hidden = false;
    document.body.setAttribute('aria-busy', 'true');
    const button = document.activeElement;
    if (button && button.matches('button:not(:disabled)')) {
      button.disabled = true;
      disabled.add(button);
    }
  }

  function hide() {
    clearTimeout(timer);
    timer = null;
    const box = document.getElementById('busy');
    if (box) box.hidden = true;
    document.body.removeAttribute('aria-busy');
    for (const button of disabled) button.disabled = false;
    disabled.clear();
  }

  window.fetch = (input, init = {}) => {
    const method = (init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    if (method === 'GET' || method === 'HEAD') return original(input, init);
    running += 1;
    if (!timer) timer = setTimeout(show, DELAY_MS);
    return original(input, init).finally(() => {
      running -= 1;
      if (!running) hide();
    });
  };
})();
