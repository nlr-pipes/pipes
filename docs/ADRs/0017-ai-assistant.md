# ADR 0017 — AI Assistant

**Status:** Accepted
**Updated:** 2026-07-28

---

## Context

PIPES users need a way to query their project data and documentation through natural language,
and to navigate directly to relevant pages without knowing exact URLs. The application already
has Django Channels (`channels==4.3.2`) and LangChain (`langchain==1.3.14`) in its
dependencies. Auth is handled by Cognito or Django's internal backend. RBAC is enforced via
`AccessGroup` / `GroupMembership` / `GroupResourceBinding`.

---

## Decision

Add an AI assistant to PIPES as a full-page-height side panel independent of the existing
docs right sidebar. The assistant uses:

- **Django Channels WebSocket** for real-time token streaming
- **LangChain `create_agent`** with `AzureChatOpenAI` as the LLM
- **Five RBAC-scoped read-only tools** (projects, catalog, docs, config records, project detail)
- **Alpine.js** for panel open/close state in `base.html`

The panel is toggled by a `fa-solid fa-robot` icon in the top navbar. It is a separate DOM
element (`#assistant-panel`) that does not affect `#right-sidebar` or its SideDoc content.

---

## Architecture

### Panel (`base.html` + `assistant.css` + Alpine.js)

`#assistant-panel` is a fixed full-height drawer on the right edge, hidden off-screen by
default (`transform: translateX(100%)`). Alpine.js manages the `open` state. The panel
contains: header ("AI Assistant" + close button), scrollable message list, and input row
(textarea + Send).

Navigation links in assistant responses are rendered as `<a>` tags; clicking navigates
the browser normally.

### WebSocket consumer (`pipes/assistant/consumers/ChatbotWebsocketConsumer.py`)

Receives `{"message": "..."}`, runs a stateless LangChain agent, and streams back:
- `{"type": "token", "content": "..."}` — per-token as they arrive
- `{"type": "done"}` — end of response
- `{"type": "error", "content": "..."}` — on failure

Authentication is resolved from `self.scope["user"]` via Django Channels auth middleware.
Unauthenticated connections receive a 403 at the handshake.

### LLM backend factory (`pipes/assistant/backends/`)

The active LLM backend is selected by `PIPES_ASSISTANT_BACKEND` env var (default: `AZURE_OPENAI`),
mirroring the `PIPES_AUTH_BACKEND` pattern. Each backend module exposes a single `get_llm()`
function returning a LangChain `BaseChatModel`. The consumer calls `get_llm()` without
knowing which provider is active. Adding a new backend (Anthropic, Gemini, etc.) requires
only a new module under `backends/` — the consumer and tools are unchanged.

`PIPES_ASSISTANT_BACKEND=AZURE_OPENAI` (the only supported backend currently) uses `AzureChatOpenAI`
configured via: `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`,
`AZURE_OPENAI_DEPLOYMENT_NAME`, `AZURE_OPENAI_API_VERSION`.

### LangChain agent

Agent built with `create_agent(model, tools, system_prompt)` from the backend factory. Stateless per message — no
`ConversationBufferMemory`.

### Tools (`pipes/assistant/tools/`)

| Tool | Source | RBAC filter |
|---|---|---|
| `search_projects` | `Entity` ORM query | User's access groups + family |
| `get_project_detail` | Entity hierarchy walk | Same as project RBAC |
| `search_catalog` | `get_visible_catalog_items(user)` | Existing catalog helper |
| `search_docs` | Wagtail page query | Public pages only |
| `search_config_records` | `ConfigRecord` ORM query | Anchor entity RBAC walk |

All tools return plain text or structured strings. Tool ORM errors are caught and returned as
descriptive strings so the agent can handle them gracefully.

### Channel layer

In-memory layer for local dev (single-process Uvicorn, zero config). Production switches to
Redis channel layer via `CHANNEL_LAYERS` Django setting — no code change required.

---

## Consequences

- The `pipes/assistant` app owns the WebSocket consumer, backend factory, tools, views, templates, and CSS.
- `PIPES_ASSISTANT_BACKEND` and `AZURE_OPENAI_*` env vars must be added to `.env.example` and production config.
- Adding a new LLM provider requires only a new `backends/<name>.py` module exposing `get_llm()` — no consumer or tool changes.
- Write actions (entity creation, config submission) are deferred to a future iteration.
- Conversation history is deferred to a future iteration.
- Redis channel layer configuration is an infrastructure concern; no application code change
  is needed when it is introduced.
