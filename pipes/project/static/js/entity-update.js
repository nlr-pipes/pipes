// Repeatable rows on the entity update form: Add row / Remove.
// Markup contract (partials/entity-form-field.html): a fieldset[data-rows]
// holds a div[data-rows-container][data-next-index] of div[data-row][data-row-index] rows, an
// [data-add-row] button, and a <template data-row-template> with a blank row
// whose names use "<post_name>.__INDEX__".
(function () {
  'use strict';

  var PLACEHOLDER = '__INDEX__';

  // Row indices are never reused within a page: the server renders the
  // container's data-next-index (one past the highest index in use) and each
  // added row consumes it, so a removed row's index is not handed to a new row
  // (rows are matched to stored rows by index on submit).
  function takeIndex(container) {
    var next = parseInt(container.getAttribute('data-next-index'), 10);
    if (isNaN(next)) {
      next = 0;
      Array.prototype.forEach.call(container.children, function (row) {
        if (!row.hasAttribute('data-row')) { return; }
        var index = parseInt(row.getAttribute('data-row-index'), 10);
        if (index >= next) { next = index + 1; }
      });
    }
    container.setAttribute('data-next-index', String(next + 1));
    return next;
  }

  function escapeRegExp(text) {
    return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  // Replace this field's own level placeholder: only at the start of an
  // attribute value (optionally after the "id_" prefix of ids and labels) and
  // only its first occurrence there. Deeper placeholders (a nested rows field,
  // even one with the same name or a name ending in this one) stay intact for
  // the nested Add button.
  function fillIndex(html, postName, index) {
    var own = new RegExp('="(id_)?' + escapeRegExp(postName + '.' + PLACEHOLDER), 'g');
    return html.replace(own, function (match, idPrefix) {
      return '="' + (idPrefix || '') + postName + '.' + index;
    });
  }

  function addRow(button) {
    var postName = button.getAttribute('data-add-row');
    var fieldset = button.closest('[data-rows]');
    if (!fieldset) { return; }
    var container = null;
    var template = null;
    Array.prototype.forEach.call(fieldset.children, function (child) {
      if (child.hasAttribute('data-rows-container')) { container = child; }
      if (child.hasAttribute('data-row-template')) { template = child; }
    });
    if (!container || !template) { return; }

    var index = takeIndex(container);
    var html = fillIndex(template.innerHTML, postName, index);
    container.insertAdjacentHTML('beforeend', html);
    var row = container.lastElementChild;
    if (row) { row.setAttribute('data-row-index', String(index)); }
  }

  document.addEventListener('click', function (event) {
    var target = event.target;
    if (!target || !target.closest) { return; }

    var add = target.closest('[data-add-row]');
    if (add) {
      event.preventDefault();
      addRow(add);
      return;
    }

    var remove = target.closest('[data-remove-row]');
    if (remove) {
      event.preventDefault();
      var row = remove.closest('[data-row]');
      if (row) { row.remove(); }
    }
  });
})();
