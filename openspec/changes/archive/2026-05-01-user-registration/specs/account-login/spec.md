## MODIFIED Requirements

### Requirement: Login accepts email as credential
The system SHALL authenticate users by email address and password. The login form label SHALL display "Email" and the input SHALL accept an email address as the username credential.

#### Scenario: Successful login with email
- **WHEN** a user submits a valid email address and matching password for an active account
- **THEN** the system SHALL authenticate the user and redirect to the configured `LOGIN_REDIRECT_URL`

#### Scenario: Login fails with unknown email
- **WHEN** a user submits an email address that does not match any `User.email`
- **THEN** the system SHALL display an error and NOT authenticate the user

#### Scenario: Login fails for inactive account
- **WHEN** a user with `is_active=False` submits valid credentials
- **THEN** the system SHALL reject the login with an appropriate error message

#### Scenario: Email authentication backend registered
- **WHEN** the application starts
- **THEN** `AUTHENTICATION_BACKENDS` SHALL include `pipes.account.backends.EmailBackend` so that email-based lookup is available to `authenticate()`
