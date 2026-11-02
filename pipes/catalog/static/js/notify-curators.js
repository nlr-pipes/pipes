// "Notify Curators" card on the catalog Curation page
// (pipes/catalog/templates/catalog-curation.html). Clicking the button
// previews the send (recipient/item/group counts) via a fetch to
// catalog_notify_curators_preview, then shows a confirm modal; confirming
// submits a plain POST form to catalog_notify_curators_send so the normal
// page redirect + messages banner flow applies (not another fetch).
(function () {
  'use strict';

  function getCsrfToken() {
    return document.cookie.match(/csrftoken=([^;]+)/)[1];
  }

  document.addEventListener('DOMContentLoaded', function () {
    const notifyBtn = document.getElementById('notifyCuratorsBtn');
    if (!notifyBtn) {
      return;
    }

    const checkbox = document.getElementById('notifyRequirePublicApproval');
    const modalEl = document.getElementById('notifyCuratorsModal');
    const summaryEl = document.getElementById('notifyCuratorsModalSummary');
    const confirmBtn = document.getElementById('notifyCuratorsConfirmBtn');
    const modal = new bootstrap.Modal(modalEl);

    // Snapshot of the checkbox state at preview time, reused by Confirm so
    // the send matches exactly what the modal's counts described.
    let requirePublicApproval = false;

    notifyBtn.addEventListener('click', function () {
      requirePublicApproval = checkbox.checked;

      fetch(notifyBtn.dataset.previewUrl, {
        method: 'POST',
        headers: {
          'X-CSRFToken': getCsrfToken(),
          'Content-Type': 'application/x-www-form-urlencoded',
        },
        body: 'require_public_approval=' + (requirePublicApproval ? '1' : '0'),
      })
        .then(function (response) {
          return response.json();
        })
        .then(function (data) {
          const recipients = data.recipients;
          const items = data.items;
          const groups = data.groups;

          if (recipients === 0) {
            summaryEl.textContent = 'Nothing pending — no curators to notify.';
            confirmBtn.disabled = true;
          } else {
            let summary = `This will email ${recipients} curator${recipients === 1 ? '' : 's'} about ${items} item${items === 1 ? '' : 's'} across ${groups} group${groups === 1 ? '' : 's'}.`;
            if (requirePublicApproval) {
              summary += ' Curators will be instructed to mark items as Approved for Public.';
            }
            summaryEl.textContent = summary;
            confirmBtn.disabled = false;
          }

          modal.show();
        });
    });

    confirmBtn.addEventListener('click', function () {
      const form = document.createElement('form');
      form.method = 'post';
      form.action = notifyBtn.dataset.sendUrl;

      const csrfInput = document.createElement('input');
      csrfInput.type = 'hidden';
      csrfInput.name = 'csrfmiddlewaretoken';
      csrfInput.value = getCsrfToken();
      form.appendChild(csrfInput);

      const requireInput = document.createElement('input');
      requireInput.type = 'hidden';
      requireInput.name = 'require_public_approval';
      requireInput.value = requirePublicApproval ? '1' : '0';
      form.appendChild(requireInput);

      document.body.appendChild(form);
      form.submit();
    });
  });
})();
