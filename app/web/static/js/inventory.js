// CRQ inventory (S2). Plain JavaScript; all server text is inserted with textContent (never as HTML).
'use strict';

function invEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function showImportResult(result) {
  const box = document.querySelector('#import-result');
  box.replaceChildren();
  const summary = result.ok
    ? `Imported ${result.imported_assets} asset(s) and ${result.imported_software} software item(s).`
    : `Nothing was saved: ${result.errors.length} error(s). Fix them and upload again.`;
  box.append(invEl('p', result.ok ? 'import-ok' : 'import-bad', summary));
  const list = invEl('ul', 'import-messages');
  for (const [kind, items] of [['ERROR', result.errors], ['WARNING', result.warnings]]) {
    for (const item of items || []) {
      const where = item.row ? `row ${item.row}: ` : '';
      list.append(invEl('li', kind === 'ERROR' ? 'is-error' : 'is-warning', `${kind}  ${where}${item.message}`));
    }
  }
  if (list.childElementCount) box.append(list);
}

async function uploadCsv(event) {
  event.preventDefault();
  const file = document.querySelector('#import-file').files[0];
  if (!file) return;
  const response = await fetch(`/api/inventory/import?filename=${encodeURIComponent(file.name)}`, {
    method: 'POST', headers: { 'Content-Type': 'text/csv' }, body: file,
  });
  showImportResult(await response.json());
  if (response.ok) document.dispatchEvent(new Event('crq:inventory-changed'));
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelector('#import-form').addEventListener('submit', uploadCsv);
});
