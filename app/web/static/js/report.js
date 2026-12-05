// Report page (S7-T4): the Print / Save as PDF button. No paid PDF service: the browser makes the PDF.
// WF-1: opened from Reports with #pdf ("Download PDF"), the Save as PDF window opens by itself.
'use strict';
document.addEventListener('DOMContentLoaded', () => {
  const button = document.querySelector('#print');
  if (button) button.addEventListener('click', () => window.print());
  if (location.hash === '#pdf') window.addEventListener('load', () => window.print());
});
