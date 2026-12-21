/* Two-step modal for every email-sending form (ADR 0044).
 *
 * A form with `data-email-preview` holds `.ep-step1` (the form's own fields) and `.ep-step2`
 * (hidden; `.ep-body` receives the server-built preview). `[data-ep-review]` posts the form with
 * `preview=1` and shows step 2; `[data-ep-back]` returns to step 1 with the values kept; the
 * form's own submit (Confirm) posts the real action with the ticked `recipients`.
 * The CSRF token is read from the form, never from a cookie. */
(function () {
  function show(form, step) {
    form.querySelector('.ep-step1').classList.toggle('d-none', step !== 1);
    form.querySelector('.ep-step2').classList.toggle('d-none', step !== 2);
  }

  async function review(form, button) {
    const error = form.querySelector('.ep-error');
    if (error) error.classList.add('d-none');
    button.disabled = true;
    try {
      const data = new FormData(form);
      data.set('preview', '1');
      const response = await fetch(form.getAttribute('action') || window.location.href, {
        method: 'POST', body: data, credentials: 'same-origin',
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      });
      if (response.status === 204) { form.dataset.epSkip = '1'; form.submit(); return; }
      if (!response.ok) throw new Error('HTTP ' + response.status);
      form.querySelector('.ep-body').innerHTML = await response.text();
      show(form, 2);
    } catch (e) {
      if (error) { error.textContent = 'The email preview could not be loaded. Try again.'; error.classList.remove('d-none'); }
    } finally {
      button.disabled = false;
    }
  }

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
    if (button.type === 'submit') { form.requestSubmit(button); return; }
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
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const noEmail = response.status === 204;
      if (noEmail && !button.dataset.epAlwaysConfirm) { submitAs(form, button); return; }
      modalEl.querySelector('.ep-modal-title').textContent = button.dataset.epTitle || 'Review the email';
      modalEl.querySelector('.ep-modal-note').textContent = button.dataset.epNote || '';
      modalEl.querySelector('.ep-body').innerHTML = noEmail ? '' : await response.text();
      const confirm = modalEl.querySelector('[data-ep-confirm]');
      confirm.textContent = button.dataset.epConfirm || 'Confirm';
      confirm.onclick = function () { bootstrap.Modal.getOrCreateInstance(modalEl).hide(); submitAs(form, button); };
      modalEl.querySelector('.ep-error').classList.add('d-none');
      bootstrap.Modal.getOrCreateInstance(modalEl).show();
    } catch (e) {
      const error = document.querySelector('#email-preview-modal .ep-error');
      if (error) { error.textContent = 'The email preview could not be loaded. Try again.'; error.classList.remove('d-none'); }
    } finally {
      button.disabled = false;
    }
  }

  document.addEventListener('click', function (event) {
    const external = event.target.closest('[data-ep-form], [data-ep-self]');
    if (external) { event.preventDefault(); reviewExternal(external); return; }
    const reviewBtn = event.target.closest('[data-ep-review]');
    if (reviewBtn) {
      const form = reviewBtn.closest('form[data-email-preview]');
      if (form) { event.preventDefault(); review(form, reviewBtn); }
      return;
    }
    const backBtn = event.target.closest('[data-ep-back]');
    if (backBtn) {
      const form = backBtn.closest('form[data-email-preview]');
      if (form) show(form, 1);
    }
  });

  // Reopening the modal or panel always starts at step 1.
  function reset(event) {
    event.target.querySelectorAll('form[data-email-preview]').forEach(function (form) { show(form, 1); });
  }
  document.addEventListener('hidden.bs.modal', reset);
  document.addEventListener('hidden.bs.offcanvas', reset);
})();
