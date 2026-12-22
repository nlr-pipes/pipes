// Per-section "Send curation reminder email" buttons on the catalog Manage page
// (pipes/catalog/templates/catalog-detail.html, one per CatalogGroup plus Ungrouped
// Items, ADR 0024 §6). Clicking a button asks the section's preview URL for the
// email preview (ADR 0044: the reminder as each curator gets it, a box per curator,
// a "Preview as" dropdown) and shows it in the shared modal. The modal's form posts
// to that section's own send URL with the ticked `recipients`, so the normal page
// redirect and messages banner apply. The CSRF token comes from the modal's own form.
(function () {
  'use strict';

  document.addEventListener('DOMContentLoaded', function () {
    const modalEl = document.getElementById('notifyGroupCuratorsModal');
    if (!modalEl) {
      return;
    }
    const form = document.getElementById('notify-curators-form');
    const titleEl = document.getElementById('notifyGroupCuratorsModalTitle');
    const summaryEl = document.getElementById('notifyGroupCuratorsModalSummary');
    const confirmBtn = document.getElementById('notifyGroupCuratorsConfirmBtn');
    const modal = new bootstrap.Modal(modalEl);

    // One send per open: a double-click must not email every curator twice.
    form.addEventListener('submit', function () {
      setTimeout(function () { confirmBtn.disabled = true; }, 0);
    });

    document.addEventListener('click', function (e) {
      const btn = e.target.closest('.notify-group-curators-btn');
      if (!btn) {
        return;
      }
      titleEl.textContent = 'Send curation reminder';
      form.action = btn.dataset.sendUrl;
      confirmBtn.disabled = true;
      summaryEl.innerHTML = '';

      fetch(btn.dataset.previewUrl, {
        method: 'POST',
        body: new FormData(form),
        credentials: 'same-origin',
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error('Preview request failed with status ' + response.status);
          }
          return response.text();
        })
        .then(function (html) {
          summaryEl.innerHTML = html;
          // Alpine drives the "Preview as" dropdown inside the fragment.
          if (window.Alpine && Alpine.initTree) { Alpine.initTree(summaryEl); }
          // Send needs at least one ticked curator (none when nobody can be emailed).
          confirmBtn.disabled = !summaryEl.querySelector('input[name="recipients"]:checked');
          modal.show();
        })
        .catch(function () {
          // Shown in the modal itself, never in a browser alert().
          summaryEl.innerHTML = '<div class="alert alert-danger small mb-0" role="alert">Could not load the reminder preview. Close this and try again.</div>';
          confirmBtn.disabled = true;
          modal.show();
        });
    });
  });
})();
