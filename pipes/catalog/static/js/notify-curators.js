// Per-section "Send curation reminder email" buttons on the catalog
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
      titleEl.textContent = `Send curation reminder email — ${groupName}`;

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
          const waiting = data.section_items || 0;
          const name = escapeHtml(groupName);
          const plural = function (n, word) { return `${n} ${word}${n === 1 ? '' : 's'}`; };

          if (recipients === 0 && waiting === 0) {
            summaryEl.innerHTML = `<p class="mb-0">Nothing in "${name}" needs curation right now, so there is no one to remind.</p>`;
            confirmBtn.disabled = true;
          } else if (recipients === 0) {
            summaryEl.innerHTML = `
              <p>${plural(waiting, 'item')} in "${name}" ${waiting === 1 ? 'needs' : 'need'} curation, but no member of this section's access groups has the Curator role, so there is no one to email.</p>
              <p class="mb-0">Give someone the Curator role under this section's access, then send the reminder.</p>
            `;
            confirmBtn.disabled = true;
          } else {
            const emailItems = emails.map(function (email) {
              return `<li>${escapeHtml(email)}</li>`;
            }).join('');
            summaryEl.innerHTML = `
              <p>This emails a reminder to the curators of "${name}" about ${plural(items, 'item')} waiting for curation:</p>
              <ul class="mb-3">${emailItems}</ul>
              <p class="mb-0">Each email lists the items and links straight to them.${data.bcc_email ? ` The PIPES team (${escapeHtml(data.bcc_email)}) gets a blind copy of each.` : ''}</p>
            `;
            confirmBtn.disabled = false;
          }

          modal.show();
        })
        .catch(function () {
          // Shown in the modal itself, never in a browser alert().
          summaryEl.innerHTML = '<div class="alert alert-danger small mb-0" role="alert">Could not load the reminder preview. Close this and try again.</div>';
          confirmBtn.disabled = true;
          modal.show();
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
