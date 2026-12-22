/* Email preview for every email-sending button (ADR 0044).
 *
 * A button with `data-ep-form` (or `data-ep-self`) opens the shared #email-preview-modal: the
 * server-built preview is fetched with `preview=1`, and Confirm submits the form as that button.
 * The CSRF token is read from the form, never from a cookie. */
(function () {
  /* Buttons that open the shared #email-preview-modal instead of a step 2 in their own form
   * (ADR 0044). `data-ep-form` names the form when the button sits outside it (the item page's
   * Approve and Publish buttons); without it the button's own form is used (the invitation Send
   * buttons). `data-ep-action` is the `action` the real POST carries. The preview opens in the
   * modal; Confirm submits the form as the original button. 204 means there is no email to review
   * (a private result, or a problem the real action will report), so the form is submitted straight
   * away unless `data-ep-always-confirm` asks for the modal anyway. */
  let formCounter = 0;

  function submitAs(form, button) {
    // requestSubmit needs a submit button; a plain button posts its action through a hidden input.
    // A disabled submit button is left out of the POST, so its `action` would be lost ("Unknown
    // action"): the preview request disables it, and it must be enabled again before it submits.
    if (button.type === 'submit') { button.disabled = false; form.requestSubmit(button); return; }
    let hidden = null;
    if (button.dataset.epAction) {
      hidden = document.createElement('input');
      hidden.type = 'hidden'; hidden.name = 'action'; hidden.value = button.dataset.epAction;
      form.appendChild(hidden);
    }
    form.requestSubmit();
    if (hidden) setTimeout(function () { hidden.remove(); }, 0);
  }

  async function reviewExternal(button) {
    const form = button.dataset.epForm ? document.getElementById(button.dataset.epForm) : button.closest('form');
    const modalEl = document.getElementById('email-preview-modal');
    if (!form || !modalEl) return;
    if (!form.reportValidity()) return;
    if (!form.id) form.id = 'ep-form-' + (++formCounter);  // the preview's checkboxes join the form by id
    button.disabled = true;
    try {
      const data = new FormData(form);
      if (button.dataset.epAction) data.set('action', button.dataset.epAction);
      data.set('preview', '1');
      data.set('_ep_form', form.id);
      const response = await fetch(form.getAttribute('action') || form.getAttribute('hx-post'), {
        method: 'POST', body: data, credentials: 'same-origin',
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      });
      if (response.status === 400) { throw new Error(await response.text()); }
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const noEmail = response.status === 204;
      if (noEmail && !button.dataset.epAlwaysConfirm) { submitAs(form, button); return; }
      modalEl.querySelector('.ep-modal-title').textContent = button.dataset.epTitle || 'Review the email';
      const dialog = modalEl.querySelector('.modal-dialog');
      dialog.classList.toggle('modal-xl', button.dataset.epSize === 'xl');
      dialog.classList.toggle('modal-lg', button.dataset.epSize !== 'xl');
      modalEl.querySelector('.ep-modal-note').textContent = button.dataset.epNote || '';
      modalEl.querySelector('.ep-body').innerHTML = noEmail ? '' : await response.text();
      const confirm = modalEl.querySelector('[data-ep-confirm]');
      confirm.textContent = button.dataset.epConfirm || 'Confirm';
      confirm.disabled = false;
      confirm.onclick = function () { confirm.disabled = true; bootstrap.Modal.getOrCreateInstance(modalEl).hide(); submitAs(form, button); };
      modalEl.querySelector('.ep-error').classList.add('d-none');
      bootstrap.Modal.getOrCreateInstance(modalEl).show();
    } catch (e) {
      const error = document.querySelector('#email-preview-modal .ep-error');
      if (error) { error.textContent = (e && e.message && !/^HTTP /.test(e.message)) ? e.message : 'The email preview could not be loaded. Try again.'; error.classList.remove('d-none'); }
    } finally {
      button.disabled = false;
    }
  }

  document.addEventListener('click', function (event) {
    const external = event.target.closest('[data-ep-form], [data-ep-self]');
    if (external) { event.preventDefault(); reviewExternal(external); return; }
  });

  // The same address can appear in more than one box (for example a curator who is also a contact).
  // The server treats a ticked address as ticked everywhere, so the boxes are kept in step.
  document.addEventListener('change', function (event) {
    const box = event.target;
    if (!box.matches || !box.matches('input[name=recipients]') || box.disabled) return;
    const scope = box.closest('.ep-body') || document;
    scope.querySelectorAll('input[name=recipients]').forEach(function (other) {
      if (other !== box && !other.disabled && other.value.toLowerCase() === box.value.toLowerCase()) {
        other.checked = box.checked;
      }
    });
  });
})();
