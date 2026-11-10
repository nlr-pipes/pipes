// Per-section "Send curators email notification" buttons on the catalog
// Manage page (pipes/catalog/templates/catalog-detail.html, one per
// CatalogGroup plus Ungrouped Items, ADR 0024 §6). Clicking a button
// previews the send (recipient emails for that section only) via a fetch
// to its own preview URL, then shows a shared confirm modal listing those
// recipients; confirming submits a plain POST form to that section's own
// send URL so the normal page redirect + messages banner flow applies (not
// another fetch).
(function () {
  'use strict';

  const CSRF = (document.querySelector('[name=csrfmiddlewaretoken]') || {}).value || '';

  function escapeHtml(value) {
    const div = document.createElement('div');
    div.textContent = value;
    return div.innerHTML;
  }

  document.addEventListener('DOMContentLoaded', function () {
    const modalEl = document.getElementById('notifyGroupCuratorsModal');
    if (!modalEl) {
      return;
    }

    const titleEl = document.getElementById('notifyGroupCuratorsModalTitle');
    const summaryEl = document.getElementById('notifyGroupCuratorsModalSummary');
    const confirmBtn = document.getElementById('notifyGroupCuratorsConfirmBtn');
    const modal = new bootstrap.Modal(modalEl);

    // The button whose preview is currently shown in the modal, reused by
    // Confirm so the send targets the same section the preview described.
    let pendingBtn = null;

    document.addEventListener('click', function (e) {
      const btn = e.target.closest('.notify-group-curators-btn');
      if (!btn) {
        return;
      }

      pendingBtn = btn;
      const groupName = btn.dataset.groupName;
      titleEl.textContent = `Send Curators Email Notification — ${groupName}`;

      fetch(btn.dataset.previewUrl, {
        method: 'POST',
        headers: {
          'X-CSRFToken': CSRF,
          'Content-Type': 'application/x-www-form-urlencoded',
        },
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error('Preview request failed with status ' + response.status);
          }
          return response.json();
        })
        .then(function (data) {
          const recipients = data.recipients;
          const emails = data.recipient_emails || [];
          const items = data.items || 0;

          if (recipients === 0) {
            summaryEl.innerHTML = `<p class="mb-0">Nothing pending in "${escapeHtml(groupName)}" — no curators to notify.</p>`;
            confirmBtn.disabled = true;
          } else {
            const emailItems = emails.map(function (email) {
              return `<li>${escapeHtml(email)}</li>`;
            }).join('');
            const itemLabel = `${items} item${items === 1 ? '' : 's'} pending curation`;
            summaryEl.innerHTML = `
              <p>This will send email to the following curators in group "${escapeHtml(groupName)}" about ${itemLabel}:</p>
              <ul class="mb-3">${emailItems}</ul>
              <p class="mb-0">Curators will be requested to perform catalog item curations in this group.</p>
            `;
            confirmBtn.disabled = false;
          }

          modal.show();
        })
        .catch(function () {
          alert('Could not load notification preview. Please try again.');
        });
    });

    confirmBtn.addEventListener('click', function () {
      if (!pendingBtn) {
        return;
      }
      confirmBtn.disabled = true;

      const form = document.createElement('form');
      form.method = 'post';
      form.action = pendingBtn.dataset.sendUrl;

      const csrfInput = document.createElement('input');
      csrfInput.type = 'hidden';
      csrfInput.name = 'csrfmiddlewaretoken';
      csrfInput.value = CSRF;
      form.appendChild(csrfInput);

      document.body.appendChild(form);
      form.submit();
    });
  });
})();
