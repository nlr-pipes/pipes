// Embedded update page: tell the hosting page (same origin) when the user cancels.
(function () {
  'use strict';

  document.addEventListener('click', function (event) {
    var target = event.target;
    if (!target || !target.closest || !target.closest('[data-embed-cancel]')) { return; }
    event.preventDefault();
    if (window.parent === window) { return; }
    window.parent.postMessage(
      { source: 'pipes-entity-update', type: 'cancel' },
      window.location.origin
    );
  });
})();
