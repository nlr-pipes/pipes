# Email: Amazon SES

[← Deployment overview](./README.md)

PIPES sends transactional email. With built-in accounts, users can't activate their accounts or
reset their passwords without it.

| | |
|---|---|
| **Required** | Yes |
| **Default integration** | Amazon SES |
| **Your options** | Amazon SES, used from any host. SMTP isn't supported yet (see below). |

## What PIPES sends

| Email | When | Needed for |
|-------|------|-----------|
| Account activation | A user registers with built-in accounts | Activating new accounts |
| Password reset | A user asks for a reset with built-in accounts | Recovering accounts |
| Access invitation | An admin invites an email address to a group (ADR 0027) | Onboarding people before they have an account |
| Curation reminder | A catalog admin clicks "Send curation reminder email" (ADR 0024) | Catalog curation |
| Public-approval confirmation | A curator approves a catalog item for public view (ADR 0023) | Catalog publishing |

With [Cognito](./authentication.md), Cognito itself sends the sign-up verification and
password-reset messages. PIPES still sends the invitation, curation, and approval emails.

---

## Set up SES

1. **Pick a region**, e.g. `us-east-1`. It doesn't have to match where the app runs.
2. **Verify a sender identity.** Verify a whole domain (recommended; add the DKIM records SES
   gives you to DNS) or a single address such as `pipes@example.org`.
3. **Request production access.** New SES accounts are in *sandbox* mode and can only email
   verified addresses. Request production access before go-live, or real users won't receive
   mail.
4. **Grant send permission** to the app through an IAM role (on AWS) or an IAM user's access
   keys (elsewhere):

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       { "Effect": "Allow", "Action": ["ses:SendEmail", "ses:SendRawEmail"], "Resource": "*" }
     ]
   }
   ```

   Scope `Resource` down to your identity ARN if your policy requires it. If you use access keys,
   one IAM user can hold both this policy and the [storage](./storage.md) policy.

---

## Configuration

| Variable | Example | Notes |
|----------|---------|-------|
| `DEFAULT_FROM_EMAIL` | `PIPES <pipes@example.org>` | Must belong to a verified identity |
| `AWS_SES_REGION_NAME` | `us-east-1` | Defaults to `us-west-2` |
| `PIPES_TEAM_EMAIL` | `pipes-admins@example.org` | Blind-copied on curation reminder and public-approval emails. **It defaults to the PIPES development team's address. Set it to your own team's address**, or those emails will be copied to the PIPES development team. |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | *(secret)* | Only when there's no IAM role. See [secrets.md](./secrets.md). |

To test, register a test user, or send an invitation from a group page, and confirm the email
arrives. Sending errors are logged by the app. Invitation, curation, and approval sends never
block the action that triggered them.

---

## SMTP and other providers

`pipes/settings/base.py` sets the email backend to SES (`django_ses.SESBackend`), and no
environment variable overrides it today. Organizations without AWS that need SMTP (Microsoft 365,
Google Workspace, Postfix, SendGrid, ...) need a small settings change: an environment-selected
`EMAIL_BACKEND` plus `EMAIL_HOST`/`EMAIL_PORT`/`EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD`/`EMAIL_USE_TLS`.
This is on the list of remaining work in the [overview](./README.md#current-aws-dependencies).
Raise it with the PIPES team.
