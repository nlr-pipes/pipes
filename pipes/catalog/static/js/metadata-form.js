// Add Row / Remove Row behaviour for schema-driven repeatable-row fields on
// the master edit page (pipes/catalog/templates/catalog-master-edit.html) and
// the catalog item page's pending-copy form (catalog-item-detail.html), both
// rendered via partials/metadata-form-field.html. Vanilla JS, following the same
// event-delegation + <template>/cloneNode convention used by the catalog
// detail page's item-picker (catalog-detail.html).
//
// Two kinds of repeatable row share this same mechanism, keyed by a CSS
// class prefix:
//   - "metadata-list-group"  — a list of nested-model rows (e.g. teams),
//     each row's fields fixed by the schema
//   - "metadata-dict-group"  — a plain key/value dict (e.g. other, misc),
//     each row just a key input + a value input
//
// Each container (.metadata-{prefix}) holds:
//   - .metadata-{prefix}-rows     — the live rows, each a .metadata-{prefix}-row
//   - .metadata-{prefix}-template — a <template> with one blank row, its
//     field names containing the literal "__INDEX__" placeholder
//   - .metadata-{prefix}-add      — the "Add Row" button
//   - .metadata-{prefix}-empty    — optional "No items yet" placeholder, removed
//     on first add and never re-added (an empty rows list submits fine as-is)
//
// Row indices are renumbered after every add/remove so POST keys stay dense
// and in order (0, 1, 2, ...) — the server only reads whichever indices are
// actually present, but keeping them dense avoids confusing gaps if anyone
// inspects the submitted form data.
(function () {
  'use strict';

  const PREFIXES = ['metadata-list-group', 'metadata-dict-group'];

  function renumberRows(container, prefix) {
    const groupName = container.dataset.listGroup || container.dataset.dictGroup;
    const rows = container.querySelectorAll(':scope > .' + prefix + '-rows > .' + prefix + '-row');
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
    for (const prefix of PREFIXES) {
      const addBtn = e.target.closest('.' + prefix + '-add');
      if (addBtn) {
        const container = addBtn.closest('.' + prefix);
        const rowsList = container.querySelector(':scope > .' + prefix + '-rows');
        const templateEl = container.querySelector(':scope > .' + prefix + '-template');
        const emptyMsg = container.querySelector(':scope > .' + prefix + '-empty');
        const nextIndex = rowsList.querySelectorAll('.' + prefix + '-row').length;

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

      const removeBtn = e.target.closest('.' + prefix + '-remove');
      if (removeBtn) {
        const row = removeBtn.closest('.' + prefix + '-row');
        const container = removeBtn.closest('.' + prefix);
        row.remove();
        renumberRows(container, prefix);
        return;
      }
    }
  });
})();
