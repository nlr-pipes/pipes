# PIPES

PIPES (Pipeline for Integrated Projects in Energy Systems) is a Python application built for project management,
data/metadata management, and workflow management among integrated modeling teams.

---

## 1. Dev Environment Setup


PIPES is a Python application built on top of Django, Wagtail, and PostgreSQL.

### Docker Compose

Prerequisites
 - Docker
 - Docker Compose

Add `.env` file into the root directory of this repo,

```bash
POSTGRES_DB=postgres
POSTGRES_USER=postgres
POSTGRES_PASSWORD=
POSTGRES_HOST=postgres
POSTGRES_PORT=5432

# Django
DJANGO_SECRET_KEY="django-sk-abcdefghijklmnopqrstuvwxyz0123456789"

# SES
DEFAULT_FROM_EMAIL=
PIPES_TEAM_EMAIL=

AWS_ACCESS_KEY_ID=$AWS_ACCESS_KEY_ID
AWS_SECRET_ACCESS_KEY=$AWS_SECRET_ACCESS_KEY
AWS_SESSION_TOKEN=$AWS_SESSION_TOKEN
AWS_SES_REGION_NAME=

# S3
AWS_STORAGE_BUCKET_NAME=

# PIPES
PIPES_AUTH_BACKEND=DJANGO

# AI Assistant
PIPES_ASSISTANT_BACKEND=

LITELLM_BASE_URL=
LITELLM_API_KEY=
LITELLM_MODEL_NAME=
```

**Production-only environment variables** (not needed for local dev):

| Variable | Description |
|----------|-------------|
| `AWS_STORAGE_BUCKET_NAME` | S3 bucket name for media file storage (see ADR 0014) |

Build docker image,

```bash
$ docker compose build
```

Run docker compose,

```bash
$ docker compose up
```

Then visit [`http://127.0.0.1:8000`](http://127.0.0.1:8000)

### Create Superuser

Enter into `app` container and create a superuser,

```bash
$ docker compose exec app bash

$ python manage.py createsuperuser
```

### Run Commands

Get into the `app` container

```bash
$ docker compose exec app bash
```

Then run these commands
```bash
# Init the database
$ python manage.py migrate

# Init the roles
$ python manage.py sync_roles

# Init the families
$ python manage.py sync_families

# Load the user docs (/docs/) from docs/wagtail/
$ python manage.py load_docs
```

### Local Emails

In development, emails are not sent. Each one is saved as an `.eml` file in `local-emails/` (git-ignored)
that you can open in Outlook, and the terminal shows one log line per email (file, recipients, subject).

### Wagtail Admin for Docs

Visit http://127.0.0.1:8000/docsadmin/


### Django Admin

Visit http://127.0.0.1:8000/djangoadmin/


### REST API (Swagger UI)

Vist http://localhost:8000/api/docs/


### CLI Commands

CLI usage, please refer to [cli/README](./cli/README.md)

### Production Deployment

To deploy PIPES on your own infrastructure (containers or virtual servers), see [deployment/README](./deployment/README.md).

---

## 2. AI Setup

This section provides guidance to setup AI coding agent and framework to assist the development of PIPES project.

### 2.1 Coding Assitant

There are many popular AI coding assistants, such as `Claude Code`, `GitHub Copilot`, `OpenAI Codex`,
`Gemini Coding Assistant` and so on. At NLR, we use Claude Code as coding assistant through Amazon Bedrock, please follow the steps below to setup.

**Install Claude Code**

https://code.claude.com/docs/en/quickstart

**Config Claude Code**

Export these env variables below in your terminal session:

```bash
export ANTHROPIC_BASE_URL=
export ANTHROPIC_AUTH_TOKEN=

# If using AI Gateway, e.g. LiteLLM
export CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1
```

At NLR, please request the LiteLLM key to setup these environment variables.

Test Claude Code
```bash
$ claude
```

Interact with `claude` for development now. And, you are free to switch the claude models by running the `/model` command in Claude Code:

```bash
/model
```

| Family | Best for | Relative cost |
|---|---|---|
| ⚡ **Haiku** | Simple coding, summarization, extraction, classification, high-volume/low-latency tasks | $ |
| ⚖️ **Sonnet** | General coding, Claude Code, analysis, writing, agents, everyday development | $$ |
| 🧠 **Opus** | Complex coding, architecture, deep reasoning, difficult research, long-running agents | $$$ |
| 🔬 **Fable** | Frontier-level reasoning and the most demanding knowledge/agentic work | $$$$ |
| 🛡️ **Mythos** | Specialized frontier cybersecurity / highly advanced tasks | $$$$ |


### 2.2 Agentic Skills/Frameworks

Install agentic skills and frameworks to enhance Claude Code coding capability.

Enter claude code, and install plugins

```bash
/plugin
```

The following skills and frameworks are recommended:

* `superpowers`
* `context7`

---

## 3. Coding Workflow

PIPES adopts a test-driven development workflow using [Superpowers](https://github.com/obra/superpowers) — a composable skill library for Claude Code that enforces TDD (RED-GREEN-REFACTOR), systematic debugging, and structured code review.

### Workflow Overview

```
Feature Request
      │
      ▼
 0. /grill-me               ← Superpowers: interview LLM to clarify requirements and write ADR
      │
      ▼
 1. /brainstorming          ← Superpowers: explore design options before committing to an approach
      │
      ▼
 2. /writing-plans          ← Superpowers: break tasks into TDD-ready steps
      │
      ▼
 3. /test-driven-development  ← Superpowers: implement each task RED→GREEN→REFACTOR
      │
      ▼
 4. /verification-before-completion  ← Superpowers: evidence-based sign-off
```

Please let Claude Code to main docs when necessary, so we main same project context within development team.


### Step-by-Step Guide

**Step 0 — Clarify requirements and write ADR (Superpowers)**

For any non-trivial feature, start by interviewing the LLM to surface unknowns and document decisions:

This runs a relentless Q&A session, resolving each branch of the decision tree one question at
a time. The output is used to write an ADR in `docs/ADRs/` before any code is written.

**Step 1 — Brainstorm the approach (Superpowers)**

Before writing a plan, explore the design space:

```
/brainstorming
```

This explores user intent, requirements, and constraints — helping you consider alternatives
and trade-offs before committing to a direction. Use the output to inform the plan in Step 2.

**Step 2 — Plan tasks (Superpowers)**

Activate TDD-style planning:

```
/writing-plans
```

This breaks each task into bite-sized steps following the pattern: write failing test → verify failure → implement minimally → verify passing → commit.

**Step 3 — Implement with TDD (Superpowers)**

For each task, enforce RED-GREEN-REFACTOR:

```
/test-driven-development
```

Key rules the skill enforces:
- **RED**: Write one failing test first. Run it. Confirm it fails for the right reason.
- **GREEN**: Write the minimum code to make it pass. No extras.
- **REFACTOR**: Improve clarity while keeping all tests green.
- Any production code written before a failing test exists must be deleted entirely.

Run `python manage.py test` after each task to confirm nothing is broken.

**Step 4 — Verify (Superpowers)**

Before marking work done, run:

```
/verification-before-completion
```

This blocks "I think it works" claims and requires evidence (test output, manual checks) before closing a task.

### Quick Reference

| Situation | Tool | Command |
|---|---|---|
| Clarify requirements and write ADR | Superpowers | `/grill-me` |
| Explore design options | Superpowers | `/brainstorming` |
| Break proposal into TDD steps | Superpowers | `/writing-plans` |
| Implement a task with TDD | Superpowers | `/test-driven-development` |
| Debug a failing test systematically | Superpowers | `/systematic-debugging` |
| Sign off on a completed task | Superpowers | `/verification-before-completion` |

---

Happy Coding!
