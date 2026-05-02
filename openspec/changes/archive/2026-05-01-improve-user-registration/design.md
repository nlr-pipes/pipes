## Context

Two small but impactful UX defects exist in the registration and login flows:

1. The "Register" navigation link in `base.html` uses `href="#"` — a placeholder that was never updated. The registration view and URL (`account_register`) already exist and are functional; only the nav link is broken.
2. The login page renders authentication errors as a full Bootstrap `alert` component. The default `alert` styling is dark/prominent. The desired style is small red inline text, left-aligned below the form header, matching the visual tone of the design system.

Both fixes are template-only changes with no backend impact.

## Goals / Non-Goals

**Goals:**
- Fix the Register nav link to point to the existing registration page
- Restyle login errors to small, red, left-aligned text

**Non-Goals:**
- Changes to authentication logic, backends, or views
- Adding new error types or validation messages
- Modifying any other nav items or form pages

## Decisions

**Decision: Fix the nav href with `{% url 'account_register' %}`**
Using the named URL `account_register` (already defined) is the correct Django approach — it avoids hardcoded paths and stays correct if the URL prefix ever changes. Alternative: hardcode `/account/register/` — rejected, fragile.

**Decision: Replace Bootstrap alert with inline `<small class="text-danger">`**
The design system uses `#0079C2` blue and `#9ECE42` green as primary UI colors with dark backgrounds. A full Bootstrap `alert-danger` block is heavy for a simple auth failure message. Small red text (`text-danger`, font-size ~0.85em) is lighter, reads as an inline validation signal, and aligns visually with the left-aligned form fields. Alternative: use `alert-danger` with custom CSS — rejected, over-engineered for this case.

**Decision: Left-align the error block within the card body**
The form fields are left-aligned. Centering the error would create visual inconsistency. The error container uses `text-start` (Bootstrap default) rather than `text-center`.

## Risks / Trade-offs

- [Risk] `alert-{{ message.tags }}` was used to map Django message levels to Bootstrap classes. Replacing it with `text-danger` hard-codes the assumption that all login messages are errors. → Mitigation: Login view only sends failure messages via `messages.error()`; no info/success messages are sent on this page, so the assumption holds. If future messages are added, the template should be revisited.

## Migration Plan

No migration required. Both changes are template-only. A server restart or static file refresh is not needed — Django templates are rendered at request time.
