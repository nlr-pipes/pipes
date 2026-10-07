// Add Row / Remove Row behaviour for schema-driven "list_group" fields on
// the catalog Edit & Curate form (pipes/catalog/templates/catalog-item-edit.html,
// partials/metadata-form-field.html). Vanilla JS, following the same
// event-delegation + <template>/cloneNode convention used by the catalog
// detail page's item-picker (catalog-detail.html).
//
// Each .metadata-list-group container holds:
//   - .metadata-list-group-rows   — the live rows, each a .metadata-list-group-row
//   - .metadata-list-group-template — a <template> with one blank row, its
//     field names containing the literal "__INDEX__" placeholder
//   - .metadata-list-group-add    — the "Add Row" button
//   - .metadata-list-group-empty  — optional "No items yet" placeholder, removed
//     on first add and never re-added (an empty rows list submits fine as-is)
//
// Row indices are renumbered after every add/remove so POST keys stay dense
// and in order (0, 1, 2, ...) — the server only reads whichever indices are
// actually present, but keeping them dense avoids confusing gaps if anyone
// inspects the submitted form data.
(function () {
  'use strict';

  function renumberRows(container) {
    const groupName = container.dataset.listGroup;
    const rows = container.querySelectorAll(':scope > .metadata-list-group-rows > .metadata-list-group-row');
    rows.forEach(function (row, index) {
      row.querySelectorAll('[name]').forEach(function (el) {
        el.name = el.name.replace(
          new RegExp('^' + groupName.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\.\\d+\\.'),
          groupName + '.' + index + '.'
        );
        if (el.id) {
          el.id = 'id_' + el.name;
        }
      });
      row.querySelectorAll('label[for]').forEach(function (label) {
        const input = label.parentElement.querySelector('[name]');
        if (input) label.setAttribute('for', input.id);
      });
    });
  }

  document.addEventListener('click', function (e) {
    const addBtn = e.target.closest('.metadata-list-group-add');
    if (addBtn) {
      const container = addBtn.closest('.metadata-list-group');
      const rowsList = container.querySelector(':scope > .metadata-list-group-rows');
      const templateEl = container.querySelector(':scope > .metadata-list-group-template');
      const emptyMsg = container.querySelector(':scope > .metadata-list-group-empty');
      const nextIndex = rowsList.querySelectorAll('.metadata-list-group-row').length;

      const clone = templateEl.content.cloneNode(true);
      clone.querySelectorAll('[name]').forEach(function (el) {
        el.name = el.name.replace('__INDEX__', nextIndex);
        if (el.id) el.id = 'id_' + el.name;
      });
      clone.querySelectorAll('label[for]').forEach(function (label) {
        label.setAttribute('for', label.getAttribute('for').replace('__INDEX__', nextIndex));
      });
      rowsList.appendChild(clone);
      if (emptyMsg) emptyMsg.remove();
      return;
    }

    const removeBtn = e.target.closest('.metadata-list-group-remove');
    if (removeBtn) {
      const row = removeBtn.closest('.metadata-list-group-row');
      const container = removeBtn.closest('.metadata-list-group');
      row.remove();
      renumberRows(container);
    }
  });
})();
