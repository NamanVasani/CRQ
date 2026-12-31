// Show / hide password: an eye button on every password box (login, sign-up, invite, Settings, 2-step off).
// Eye open = the password is shown as text; eye with a line through it = hidden (the default).
// A plain script file (the Content-Security-Policy allows no inline scripts or handlers).
(() => {
  const NS = document.documentElement.namespaceURI.replace('1999/xhtml', '2000/svg');   // the SVG namespace, no web address in the file
  const EYE = 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z';

  function icon(shown) {
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '20');
    svg.setAttribute('height', '20');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    const shape = document.createElementNS(NS, 'path');
    shape.setAttribute('d', EYE);
    const pupil = document.createElementNS(NS, 'circle');
    pupil.setAttribute('cx', '12');
    pupil.setAttribute('cy', '12');
    pupil.setAttribute('r', '3');
    svg.append(shape, pupil);
    if (!shown) {
      const slash = document.createElementNS(NS, 'path');
      slash.setAttribute('d', 'M3 3l18 18');
      svg.append(slash);
    }
    return svg;
  }

  function show(input, button, shown) {
    const start = input.selectionStart;
    const end = input.selectionEnd;
    input.type = shown ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(shown));
    button.setAttribute('aria-label', shown ? 'Hide password' : 'Show password');
    button.title = shown ? 'Hide password' : 'Show password';
    button.replaceChildren(icon(shown));
    if (document.activeElement === input && start !== null) {
      try { input.setSelectionRange(start, end); } catch { /* not a text box */ }
    }
  }

  function addEye(input) {
    if (input.dataset.eye) return;
    input.dataset.eye = '1';
    const wrap = document.createElement('span');
    wrap.className = 'pw-wrap';
    input.replaceWith(wrap);
    wrap.append(input);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'pw-eye';
    wrap.append(button);
    show(input, button, false);
    // a mouse / finger tap keeps the typing cursor in the box (and where it was)
    button.addEventListener('mousedown', event => { if (document.activeElement === input) event.preventDefault(); });
    button.addEventListener('click', () => {
      show(input, button, button.getAttribute('aria-pressed') !== 'true');
    });
    // a form that is reset or sent hides the password again
    const form = input.form;
    if (form && !form.dataset.eyeReset) {
      form.dataset.eyeReset = '1';
      form.addEventListener('reset', () => form.querySelectorAll('.pw-eye').forEach(b => {
        show(b.parentElement.querySelector('input'), b, false);
      }));
    }
  }

  function start() { document.querySelectorAll('input[type="password"]').forEach(addEye); }
  window.CRQ_passwordEye = { start, addEye };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
