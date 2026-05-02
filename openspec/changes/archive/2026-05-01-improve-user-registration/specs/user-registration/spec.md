## MODIFIED Requirements

### Requirement: Register navigation link directs to the registration page
The system SHALL include a working "Register" navigation link in the site-wide top navigation that points to `/account/register/`. The link SHALL NOT use a placeholder `href` value such as `#`.

#### Scenario: Unauthenticated visitor clicks Register in the nav
- **WHEN** an unauthenticated visitor clicks the "Register" link in the top navigation bar
- **THEN** the browser SHALL navigate to the registration page at `/account/register/`

#### Scenario: Register link is visible to unauthenticated users
- **WHEN** an unauthenticated user views any page on the site
- **THEN** the "Register" link SHALL be visible and functional in the top navigation bar
