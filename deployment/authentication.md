# Authentication: Built-in Accounts or AWS Cognito

[← Deployment overview](./README.md)

PIPES supports two sign-in backends, selected with one environment variable. Authorization (who
can see and edit what) is always handled inside PIPES through access groups and roles, whichever
backend you choose. See ADR 0002 (authentication) and ADR 0003 (authorization).

| | |
|---|---|
| **Required** | Yes (pick one) |
| **Default integration** | Built-in accounts. AWS Cognito is the optional identity provider. |
| **Your options** | Built-in accounts (no extra service), or your own AWS Cognito user pool |

| | Built-in accounts (`DJANGO`) | AWS Cognito (`COGNITO`) |
|---|---|---|
| Where passwords live | PIPES database (hashed) | Your Cognito user pool |
| Extra service | None | A Cognito user pool and app client |
| Sign-up verification and password reset emails | Sent by PIPES through [email](./email.md) | Sent by Cognito |
| Choose it when | Most self-hosted deployments | You already manage users in Cognito, or want Cognito's password and MFA policies |

Either way, the sign-in page, registration, terms agreement, and invitations look the same to
users.

---

## Option A: built-in accounts (default)

```bash
PIPES_AUTH_BACKEND=DJANGO
```

- A user registers, agrees to the platform and AI assistant terms, and receives an activation
  email. **[Email](./email.md) must work**, or new accounts stay inactive.
- Password reset works the same way, by email link.
- `DJANGO_SECRET_KEY` signs activation and reset links. Changing it invalidates links already
  sent ([secrets.md](./secrets.md)).

## Option B: AWS Cognito

```bash
PIPES_AUTH_BACKEND=COGNITO
AWS_COGNITO_USER_POOL_ID=us-east-1_XXXXXXXXX
AWS_COGNITO_APP_CLIENT_ID=<app-client-id>
AWS_COGNITO_REGION_NAME=us-east-1
```

Set up the user pool:

1. **User pool:** sign-in with **email**, self-registration **enabled**, and accounts must be
   confirmed before sign-in.
2. **Custom attribute:** add `custom:organization` (String).
3. **App client:**
   - **No client secret.** PIPES signs users in server-side with their email and password
     (`USER_PASSWORD_AUTH`), and that flow doesn't work with a client secret.
   - Enable the `ALLOW_USER_PASSWORD_AUTH` and `ALLOW_REFRESH_TOKEN_AUTH` flows.
   - Writable attributes must include `given_name`, `family_name`, and `custom:organization`.
4. **IAM permissions** for the app's AWS credentials on the user pool:
   `cognito-idp:InitiateAuth`, `cognito-idp:ChangePassword`, `cognito-idp:GlobalSignOut`, and
   `cognito-idp:AdminGetUser`. Sign-up and confirmation are public Cognito operations and need no
   IAM permission.

The full requirements are in ADR 0002, § "Cognito User Pool requirements". Users sign in on the
PIPES login page; PIPES doesn't redirect to the Cognito hosted UI, and MFA isn't supported yet.

All three `AWS_COGNITO_*` variables are required when `PIPES_AUTH_BACKEND=COGNITO`. The app
refuses to start without them.

A user who signs in through Cognito but has no PIPES account yet gets one automatically, and any
pending invitations for that email are applied.

---

## Administrators

Whichever backend you choose, create the first administrator from the command line after the
first start ([overview § 5, step 5](./README.md#step-5-run-first-time-setup)):

```bash
python manage.py createsuperuser --settings pipes.settings.production
```

Superusers manage users at `/djangoadmin/` and the docs CMS at `/wagtailadmin/`. Everyone else
gets access through access groups and invitations inside PIPES.

## API and CLI access

The REST API and the `pipes` CLI authenticate with personal API keys that users create in the
web UI (ADR 0018). Service accounts use the same mechanism. No extra setup is needed for either
backend.
