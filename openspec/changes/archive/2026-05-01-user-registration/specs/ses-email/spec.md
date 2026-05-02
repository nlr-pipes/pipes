## ADDED Requirements

### Requirement: Django SES v2 backend configured for transactional email
The system SHALL use `django-ses` with `SESv2EmailBackend` as the `EMAIL_BACKEND` for sending all transactional emails in production.

#### Scenario: Email backend is SESv2 in production settings
- **WHEN** the application runs with production settings
- **THEN** `EMAIL_BACKEND` SHALL equal `"django_ses.SESv2EmailBackend"`

#### Scenario: SES region and endpoint configured via environment variables
- **WHEN** the application starts
- **THEN** `AWS_SES_REGION_NAME` and `AWS_SES_REGION_ENDPOINT` SHALL be read from environment variables, with a sensible default region

#### Scenario: Console backend used in local development
- **WHEN** the application runs with local development settings (`settings/local.py`)
- **THEN** `EMAIL_BACKEND` SHALL be overridden to `"django.core.mail.backends.console.EmailBackend"` so that no real emails are sent during development

### Requirement: DEFAULT_FROM_EMAIL configured via environment
The system SHALL read `DEFAULT_FROM_EMAIL` from an environment variable so that the sender address is configurable per deployment without code changes.

#### Scenario: From address used in activation email
- **WHEN** an activation email is sent
- **THEN** the `From` header SHALL equal the value of `DEFAULT_FROM_EMAIL`

### Requirement: django-ses package present in requirements
The system SHALL list `django-ses` in `requirements.txt` to ensure the package is installed in all environments.

#### Scenario: Package importable
- **WHEN** the application starts
- **THEN** `import django_ses` SHALL succeed without `ImportError`
