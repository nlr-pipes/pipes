## ADDED Requirements

### Requirement: Registration form accepts email and password
The system SHALL provide a registration page at `/account/register/` where a visitor can submit an email address and password to create a new account.

#### Scenario: Successful registration submission
- **WHEN** a visitor submits a valid email and matching passwords
- **THEN** the system creates a `User` with `is_active=False`, sends an activation email, and displays a confirmation message asking the user to check their inbox

#### Scenario: Duplicate email rejected
- **WHEN** a visitor submits an email address already associated with an existing `User`
- **THEN** the system SHALL return the form with a validation error and NOT create a duplicate account

#### Scenario: Password mismatch rejected
- **WHEN** a visitor submits a registration form where `password1` and `password2` do not match
- **THEN** the system SHALL return the form with a validation error

#### Scenario: Password fails Django validators
- **WHEN** a visitor submits a password that fails Django's built-in `AUTH_PASSWORD_VALIDATORS`
- **THEN** the system SHALL return the form with the corresponding validation error messages

#### Scenario: Invalid email format rejected
- **WHEN** a visitor submits a string that is not a valid email address
- **THEN** the system SHALL return the form with a validation error

### Requirement: New account is inactive by default
The system SHALL create all new accounts with `User.is_active = False` until the user completes email activation.

#### Scenario: Inactive user cannot log in
- **WHEN** a user with `is_active=False` attempts to log in with valid credentials
- **THEN** the system SHALL reject the login and display an appropriate error message

### Requirement: Username auto-populated from email
The system SHALL set `User.username` equal to the submitted email address at registration time.

#### Scenario: Username matches email on creation
- **WHEN** a user registers with `user@example.com`
- **THEN** `User.username` SHALL equal `"user@example.com"` and `User.email` SHALL equal `"user@example.com"`

## MODIFIED Requirements

### Requirement: Register navigation link directs to the registration page
The system SHALL include a working "Register" navigation link in the site-wide top navigation that points to `/account/register/`. The link SHALL NOT use a placeholder `href` value such as `#`.

#### Scenario: Unauthenticated visitor clicks Register in the nav
- **WHEN** an unauthenticated visitor clicks the "Register" link in the top navigation bar
- **THEN** the browser SHALL navigate to the registration page at `/account/register/`

#### Scenario: Register link is visible to unauthenticated users
- **WHEN** an unauthenticated user views any page on the site
- **THEN** the "Register" link SHALL be visible and functional in the top navigation bar
