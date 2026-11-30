# ADR 0017 — AI Assistant

**Status:** Accepted
**Updated:** 2026-07-29, 2026-07-31, 2026-11-06, 2026-11-22, 2026-11-30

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

### Panel (`base.html` + `assistant.css` + `assistant.js` + Alpine.js)

`#assistant-panel` is a fixed full-height drawer on the right edge, hidden off-screen by
default (`transform: translateX(100%)`). Alpine.js manages the `open` state. The panel
contains: header (`#dee2e6` bg, dark text, "AI Assistant" label + close button), scrollable
message list, and input row (textarea + Send).

The panel is toggled by a floating action button (`#assistant-fab`) fixed to the bottom-right
corner (outside the Alpine scope). The FAB hides when the panel opens and reappears on close.
FAB default position is `bottom: 16px`. When the page footer's `.footer-top` div scrolls into
view, `assistant.js` vertically centres the FAB within the visible portion of `.footer-top`,
tracking it on scroll and resize. The FAB is hidden when the panel is open.

The panel supports drag-resize from the top-left corner handle (`#assistant-resize-handle`);
width (300–1096 px) and top-offset are draggable. Panel geometry (width, top) is persisted to
`sessionStorage` key `assistant_geometry` and restored on the next page load. Height is never
persisted — it is always computed as `window.innerHeight - top` via `assistantClampPanelToViewport()`
called each time the panel opens, so it tracks the current viewport even after DevTools open/close,
window resize, or zoom changes between sessions.

Conversation messages are persisted to `sessionStorage` key `assistant_messages` and restored
when the panel re-opens on any page. Bot responses are rendered as HTML via `marked.js`
(breaks + GFM enabled in `base.js`). Navigation links in assistant responses are rendered as
`<a>` tags; clicking navigates the browser normally.

A "thinking" animation (three bouncing dots) appears while awaiting the first token from the
backend and is removed when the first token arrives or on error.

### WebSocket consumer (`pipes/assistant/consumers.py`)

Receives `{"message": "..."}`, runs a stateless LangChain agent, and streams back:
- `{"type": "token", "content": "..."}` — per-token as they arrive
- `{"type": "done"}` — end of response
- `{"type": "error", "content": "..."}` — on failure

Authentication is resolved from `self.scope["user"]` via Django Channels auth middleware.
Unauthenticated connections receive a 403 at the handshake.

### LLM backend factory (`pipes/assistant/llm/`)

The active LLM backend is selected by `PIPES_ASSISTANT_BACKEND` env var (default: `LITELLM_OPENAI`),
mirroring the `PIPES_AUTH_BACKEND` pattern. Each backend module exposes a single `get_llm()`
function returning a LangChain `BaseChatModel`. The consumer calls `get_llm()` without
knowing which provider is active. Adding a new backend (Anthropic, Gemini, etc.) requires
only a new module under `llm/` — the consumer and tools are unchanged.

`PIPES_ASSISTANT_BACKEND=LITELLM_OPENAI` (default) routes through a LiteLLM proxy using `ChatOpenAI`
with a custom `base_url`. Configured via: `LITELLM_OPENAI_BASE_URL` (default: `http://localhost:4000`),
`LITELLM_OPENAI_API_KEY`, `LITELLM_OPENAI_MODEL` (default: `gpt-4o`). The LiteLLM proxy exposes an
OpenAI-compatible API, enabling any model provider supported by LiteLLM without changing
the application code.

`PIPES_ASSISTANT_BACKEND=AZURE_OPENAI` uses `AzureChatOpenAI` configured via:
`AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT_NAME`,
`AZURE_OPENAI_API_VERSION`.

### LangChain agent

Agent built with `create_agent(model, tools, system_prompt)` from the backend factory. Stateless per message — no
`ConversationBufferMemory`.

### Tools (`pipes/assistant/tools/`)

| Tool | Source | RBAC filter |
|---|---|---|
| `search_projects` | `tools/project.py` — `Entity` ORM query; lists description from `EntityVersion.metadata` | User's access groups + family |
| `get_project_detail` | `tools/project.py` — loads full `EntityVersion.metadata` for project + runs + models; URLs via `reverse()` | Same as project RBAC |
| `get_project_run_detail` | `tools/project.py` — loads run metadata + models; walks up to parent project for URL | Same as project RBAC |
| `get_model_detail` | `tools/project.py` — loads model metadata + model runs; walks run→project for URL | Same as project RBAC |
| `search_catalog` | `tools/catalog.py` — `live_items(user, kind)` | Live copies only (ADR 0029 §10) |
| `search_docs` | `tools/docs.py` — Wagtail page query | Public pages only |
| `search_config_records` | `tools/config.py` — `ConfigRecord` ORM query | Anchor entity RBAC walk |

All tools return plain text or structured strings. Tool ORM errors are caught and returned as
descriptive strings so the agent can handle them gracefully.

### Channel layer

In-memory layer for local dev (single-process Uvicorn, zero config). Production switches to
Redis channel layer via `CHANNEL_LAYERS` Django setting — no code change required.

---

## Consequences

- The `pipes/assistant` app owns the WebSocket consumer, backend factory, tools, views, templates, and CSS.
- `PIPES_ASSISTANT_BACKEND`, `LITELLM_OPENAI_*`, and `AZURE_OPENAI_*` env vars must be added to `.env.example` and production config.
- Adding a new LLM provider requires only a new `llm/<name>.py` module exposing `get_llm()` — no consumer or tool changes.
- JavaScript is split into feature files loaded from `base.html`: `base.js` (HTMX `X-CSRFToken` header when the cookie is readable, marked init), `left-sidebar.js` (left sidebar toggle + sortable docs menu), `right-sidebar.js` (right sidebar toggle/resize/responsive collapse), `assistant.js` (FAB positioning + panel resize/geometry persistence). Alpine.js assistant logic remains inline in `base.html`.
- Write actions (entity creation, config submission) are deferred to a future iteration.
- Conversation history (server-side) is deferred; client-side `sessionStorage` persistence covers single-browser-session continuity.
- Redis channel layer configuration is an infrastructure concern; no application code change
  is needed when it is introduced.
