# AI Assistant Design Spec

**Date:** 2026-07-28
**Status:** Approved

---

## Overview

Add a persistent AI assistant to PIPES that lets authenticated users ask questions about their
projects, catalog items, docs, and config records — and navigate directly to relevant pages.
The assistant is a full-page-height side panel independent of the existing docs right sidebar.
It uses Django Channels WebSockets for streaming, LangChain with Azure OpenAI as the LLM,
and five RBAC-scoped read-only tools against the Django ORM.

---

## UI / Panel

A new `#assistant-panel` element is injected into `base.html` alongside (but independent of)
`#right-sidebar`. It is a full-page-height drawer fixed to the right edge, initially off-screen
(`transform: translateX(100%)`), sliding in on toggle via CSS transition. The existing docs
right sidebar is completely unaffected.

**Toggle:** A `fa-solid fa-robot` icon button in the top navbar (right side, near the family
selector) opens/closes the panel. Alpine.js manages `open` state and the transition class.

**Panel structure:**
- **Header bar:** "AI Assistant" title + close (`×`) button
- **Message list:** scrollable `div`; user messages right-aligned, assistant messages
  left-aligned; assistant tokens append in real time as they stream in
- **Input row:** `<textarea>` + Send button; Enter submits, Shift+Enter inserts a newline

**Navigation links:** When the assistant includes a relative URL in a response (e.g.
`/project/42/overview/`), the frontend renders it as a clickable `<a>` tag. Clicking
navigates the page normally — no special route required.

---

## Backend Architecture

### WebSocket consumer (`ChatbotWebsocketConsumer`)

- Receives `{"message": "..."}` JSON from the client.
- Instantiates a LangChain `AgentExecutor` (stateless — no memory, no session state).
- Streams tokens back as `{"type": "token", "content": "..."}` frames.
- Sends `{"type": "done"}` at end of response.
- Sends `{"type": "error", "content": "..."}` on failure.

### Channel layer

- **Local dev:** in-memory channel layer (single-process Uvicorn, zero config).
- **Production:** Redis channel layer via `CHANNEL_LAYERS` Django setting — no code change,
  config only.

### LangChain agent

`AgentExecutor` built by a **backend factory** (`pipes/assistant/backends/`). The active
backend is selected via the `PIPES_ASSISTANT_BACKEND` env var (default: `AZURE_OPENAI`).
Only `AZURE_OPENAI` is implemented initially; the pattern mirrors `PIPES_AUTH_BACKEND`.

`PIPES_ASSISTANT_BACKEND=AZURE_OPENAI` requires:

| Variable | Purpose |
|---|---|
| `AZURE_OPENAI_ENDPOINT` | Azure resource endpoint |
| `AZURE_OPENAI_API_KEY` | API key |
| `AZURE_OPENAI_DEPLOYMENT_NAME` | Model deployment name |
| `AZURE_OPENAI_API_VERSION` | API version |

The consumer calls `get_llm()` from the active backend module to obtain a configured
`BaseChatModel`. Future backends (Anthropic, Gemini) add a new module under `backends/`
and a new branch in the factory — no changes to the consumer or tools.

Stateless per message — each WebSocket message is an independent agent invocation.

### RBAC enforcement

`self.scope["user"]` is resolved from the WebSocket handshake via Django Channels auth
middleware. The authenticated user object is passed into every tool and applies the same
access filters used elsewhere in the codebase.

---

## LangChain Tools

All tools are read-only and RBAC-scoped to the authenticated user.

### `search_projects`
Queries `Entity` objects with `kind='project'` filtered by the user's accessible families
and access groups. Returns: name, kind, status, created date.

### `get_project_detail`
Given a project name or pk, walks the entity hierarchy (runs → models → datasets) and
returns a structured summary. Uses the same ancestry logic as `ProjectOverviewView`.

### `search_catalog`
Calls the existing `get_visible_catalog_items(user, kind, curated_only=True)` helper for
`catalog_model` and `catalog_dataset`. Returns: name, kind, curation status, metadata excerpt.

### `search_docs`
Queries Wagtail `FullDoc` and `SideDoc` pages by title/body keyword. Returns: title,
excerpt, URL path.

### `search_config_records`
Queries `ConfigRecord` objects the user can access (filtered via anchor entity RBAC walk).
Returns: kind, state, anchor name, created date.

---

## Error Handling

| Scenario | Behavior |
|---|---|
| WebSocket disconnect mid-stream | Consumer catches `StopAsyncIteration` / `asyncio.CancelledError`, closes cleanly |
| Azure OpenAI error (timeout, rate limit) | Sends `{"type": "error", "content": "Something went wrong. Please try again."}` |
| Unauthenticated WebSocket | 403 at handshake via ASGI auth middleware — never reaches consumer |
| Tool ORM error | Tool wraps query in try/except, returns descriptive string; agent handles gracefully |

---

## Testing

- **Tool unit tests:** mock the ORM, assert RBAC filters are applied correctly. Same
  `APITestCase` pattern as existing tests.
- **Consumer tests:** `channels.testing.WebsocketCommunicator` to assert `token`, `done`,
  and `error` message framing.
- No LLM mocking required for tool tests — tools are plain Django/ORM functions.

---

## Out of Scope (initial release)

- Conversation history / memory
- Write actions (create/update entities, submit configs)
- Unauthenticated access
- Redis channel layer configuration (infra concern, no code change needed)
