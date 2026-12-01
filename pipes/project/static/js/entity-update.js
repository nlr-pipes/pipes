// Repeatable rows on the entity update form: Add row / Remove.
// Markup contract (partials/entity-form-field.html): a fieldset[data-rows]
// holds a div[data-rows-container] of div[data-row][data-row-index] rows, an
// [data-add-row] button, and a <template data-row-template> with a blank row
// whose names use "<post_name>.__INDEX__".
(function () {
  'use strict';

  var PLACEHOLDER = '__INDEX__';

  function nextIndex(container) {
    var max = -1;
    Array.prototype.forEach.call(container.children, function (row) {
      if (!row.hasAttribute('data-row')) { return; }
      var index = parseInt(row.getAttribute('data-row-index'), 10);
      if (index > max) { max = index; }
    });
    return max + 1;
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

    var index = nextIndex(container);
    // Only this field's own placeholder is replaced, so the placeholders of
    // rows nested inside the row stay intact for their own Add buttons.
    var html = template.innerHTML
      .split(postName + '.' + PLACEHOLDER)
      .join(postName + '.' + index);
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
