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
    if (step === 1) {
      // Ticks belong to the preview they were made in; leaving it drops them, so a later
      // submit can never post recipients the user did not see for the current form values.
      const body = form.querySelector('.ep-body');
      if (body) body.innerHTML = '';
    }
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
      if (response.status === 400) { throw new Error(await response.text()); }
      if (!response.ok) throw new Error('HTTP ' + response.status);
      form.querySelector('.ep-body').innerHTML = await response.text();
      show(form, 2);
    } catch (e) {
      if (error) { error.textContent = (e && e.message && !/^HTTP /.test(e.message)) ? e.message : 'The email preview could not be loaded. Try again.'; error.classList.remove('d-none'); }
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

  // An in-form preview submits only from step 2: Enter in a step-1 field must not skip the review.
  // The Confirm button disables itself after the first submit so a double-click sends once.
  document.addEventListener('submit', function (event) {
    const form = event.target;
    if (!form.matches || !form.matches('form[data-email-preview]')) return;
    const step2 = form.querySelector('.ep-step2');
    if (step2 && step2.classList.contains('d-none')) { event.preventDefault(); return; }
    setTimeout(function () {
      form.querySelectorAll('button[type=submit]').forEach(function (b) { b.disabled = true; });
    }, 0);
  }, true);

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

  // Reopening the modal or panel always starts at step 1.
  function reset(event) {
    event.target.querySelectorAll('form[data-email-preview]').forEach(function (form) { show(form, 1); });
  }
  document.addEventListener('hidden.bs.modal', reset);
  document.addEventListener('hidden.bs.offcanvas', reset);
})();
