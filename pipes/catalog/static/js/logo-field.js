// Logo field (Image URL / Upload file tabs, drop area); see partials/manage-logo-fields.html.
(function () {
  'use strict';
  document.addEventListener('change', function (e) {
    if (!e.target.matches('.manage-logo-field .manage-logo-file')) return;
    if (e.target.files && e.target.files.length && e.target.form) e.target.form.requestSubmit();
  });
  document.addEventListener('click', function (e) {
    const tab = e.target.closest('.manage-logo-tab');
    if (!tab) return;
    const field = tab.closest('.manage-logo-field');
    const which = tab.dataset.logoTab;
    field.querySelectorAll('.manage-logo-tab').forEach(function (t) {
      const on = t === tab;
      t.classList.toggle('active', on);
      t.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    field.querySelectorAll('[data-logo-panel]').forEach(function (panel) {
      const on = panel.dataset.logoPanel === which;
      panel.classList.toggle('d-none', !on);
      panel.querySelectorAll('input').forEach(function (i) { i.disabled = !on; });
    });
  });
  document.addEventListener('dragover', function (e) {
    if (e.target.closest && e.target.closest('.manage-logo-drop')) e.preventDefault();
  });
  document.addEventListener('drop', function (e) {
    const drop = e.target.closest && e.target.closest('.manage-logo-drop');
    if (!drop) return;
    e.preventDefault();
    const input = drop.closest('.manage-logo-field').querySelector('.manage-logo-file');
    if (e.dataTransfer.files.length) {
      input.files = e.dataTransfer.files;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }
  });
})();
