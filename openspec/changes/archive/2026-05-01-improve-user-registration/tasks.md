## 1. Fix Register Navigation Link

- [x] 1.1 In `pipes/base/templates/base.html`, replace `href="#"` on the Register nav link with `href="{% url 'account_register' %}"`

## 2. Restyle Login Error Messages

- [x] 2.1 In `pipes/account/templates/login.html`, replace the Bootstrap `alert alert-{{ message.tags }}` block with a `<small class="text-danger d-block text-start">` element for each message
- [x] 2.2 Verify the error renders as small red left-aligned text on a failed login attempt (wrong password and wrong email)

## 3. Tests

- [x] 3.1 Add or update a test in `pipes/account/tests/` that asserts the login error response contains `text-danger` (not `alert-danger`) when invalid credentials are submitted
- [x] 3.2 Add or update a test that the Register nav link in `base.html` resolves to the correct URL (or verify manually via browser)
