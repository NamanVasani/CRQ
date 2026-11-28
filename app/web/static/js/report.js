// Report page (S7-T4): the Print / Save as PDF button. No paid PDF service: the browser makes the PDF.
'use strict';
document.addEventListener('DOMContentLoaded', () => {
  const button = document.querySelector('#print');
  if (button) button.addEventListener('click', () => window.print());
});
