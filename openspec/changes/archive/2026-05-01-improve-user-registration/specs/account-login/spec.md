## MODIFIED Requirements

### Requirement: Login error messages are displayed in small red left-aligned text
The system SHALL display authentication failure messages as small red text below the form header, left-aligned within the card body. The messages SHALL NOT use a Bootstrap `alert` block.

#### Scenario: Wrong password shows red inline error
- **WHEN** a user submits an email and an incorrect password
- **THEN** the login page SHALL re-render with the error message displayed in small red left-aligned text (not a Bootstrap alert banner)

#### Scenario: Unknown email shows red inline error
- **WHEN** a user submits an email address that does not exist
- **THEN** the login page SHALL re-render with the error message displayed in small red left-aligned text

#### Scenario: Inactive account shows red inline error
- **WHEN** a user with `is_active=False` submits valid credentials
- **THEN** the login page SHALL re-render with the error message displayed in small red left-aligned text
