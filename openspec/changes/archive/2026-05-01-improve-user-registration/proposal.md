## Why

The user registration flow has two broken UX issues: the "Register" button in the site navigation links to `#` (a dead link) instead of the actual registration page, and login error messages are rendered in dark styling that is hard to read — they should be small, red, and left-aligned. These issues block new users from self-registering and degrade feedback clarity on failed logins.

## What Changes

- Fix the "Register" nav link in `base.html` to point to `{% url 'account_register' %}` instead of `#`
- Update login error message styling: use small red text instead of a dark Bootstrap alert, and align errors to the left

## Capabilities

### New Capabilities
- None

### Modified Capabilities
- `user-registration`: The register nav entry point is now a functioning link (was a placeholder `#`). No spec-level requirement change — this is a broken implementation fix.
- `account-login`: Error message presentation changes from a dark Bootstrap alert to small red left-aligned text. This is a UI quality change within the existing login requirement.

## Impact

- `pipes/base/templates/base.html` — fix Register nav link href
- `pipes/account/templates/login.html` — update error message styling
