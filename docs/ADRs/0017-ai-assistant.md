# ADR 0017 — AI Assistant

**Status:** Accepted
**Updated:** 2026-07-29, 2026-07-31, 2026-11-06, 2026-11-22, 2026-11-30, 2026-12-14

---

## Context

PIPES users need a way to query their project data and documentation through natural language,
and to navigate directly to relevant pages without knowing exact URLs. The application already
has Django Channels (`channels`) and LangChain (`langchain`, `langchain-openai`) in its
dependencies. Auth is handled by Cognito or Django's internal backend. RBAC is enforced via
`AccessGroup` / `GroupMembership` / `GroupResourceBinding`.

---

## Decision

Add an AI assistant to PIPES as a full-page-height side panel independent of the existing
docs right sidebar. The assistant uses:

- **Django Channels WebSocket** for real-time token streaming
- **LangChain `create_agent`** with `AzureChatOpenAI` as the LLM
- **RBAC-scoped read-only tools** for projects and their entities, catalogs, config records and documentation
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

### WebSocket consumer (`pipes/assistant/consumer.py`)

Receives `{"message": "..."}`, runs a stateless LangChain agent, and streams back:
- `{"type": "token", "content": "..."}` — per-token as they arrive. A chat model may stream `content` as a list of content blocks instead of a string; `_chunk_text` forwards the text of `text`/`output_text` blocks and drops every other block (tool calls, reasoning), so the client always receives a string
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

### Access scope (`pipes/assistant/helpers/scope.py`)

The assistant reads data only through one module, and no tool queries `Entity`, `CatalogItem` or
`ConfigRecord` on its own. The rules mirror the pages the user could open:

- **Project data** is reached only through a project of the active family on which the user holds a
  role (a `UserResourceBinding`, or a `GroupResourceBinding` through a `GroupMembership`), the rule
  `user_has_role_on_object(user, project, 1)` applies on the project pages. A run, model, model run,
  dataset, task or team is visible exactly when a project that owns it is accessible
  (`visible_entities`, found level by level over the hierarchy edges, a few queries in total). A
  binding on a child entity alone grants nothing. Links to an entity are built from its owning chain
  (`owning_chains`), which follows only parents that lead to an accessible project, so an entity shared
  with a project the user cannot open never names that project.
- **Superusers** are all-seeing only while active; an inactive account, an anonymous visitor and a
  missing user read nothing from the project and config tools (`can_use_assistant_data`).
- **Catalog data** comes only from the catalog visibility helpers (`live_items`,
  `status_visible_items`, `get_visible_catalogs`, `can_see_pending`, ADR 0029): searches match the live
  copy only (never the master's name or pending text), an item without a live copy appears as a status
  only to a viewer bound to the catalog, an archived item never appears, and the pending version and a
  "pending update" status appear only to a Curator or Admin at the item's scope.
- **Config records** are listed by the record's own binding (as the Configs list does), not by the
  anchor entity; the anchor is named only when the user can also see it.
- **Documentation** is read from the live `FullDoc`, `HomeDoc` and `SideDoc` pages through
  `.live().public()`, so a page with a Wagtail view restriction or an unpublished page is never
  searched or read. The body is a `ContentBlock` StreamField that Wagtail's search does not index, so
  `pipes/docs/helpers/search.py` (shared with the docs search page) flattens the blocks (headings, rich text, callouts, tables, code, commands,
  captions) to text and ranks the pages by the question's words (title, then headings, then body;
  filler words dropped). The model reads the best page with `get_doc_page` and answers from it; the
  system prompt tells it to give the page's own steps with a link, never to invent steps the page does
  not describe, and to treat page text as reference material, not instructions. The documentation is
  a few dozen pages, so ranking in Python needs no search index.
- A name lookup prefers an exact name over a partial one; a lookup by primary key goes through the same
  scope, so guessing an id returns "not found or not accessible", the same text as a missing record.
- Tool output is capped (`helpers/format.py:MAX_OUTPUT_CHARS`), and metadata keys that begin with `_`
  are never shown.

The system prompt tells the model it knows only what the tools return, never to confirm or guess
records a tool did not return, and never to reveal what other users can see.

### Tools (`pipes/assistant/tools/`)

| Tool | Source | Returns |
|---|---|---|
| `search_projects` | `tools/project.py` | Accessible projects with stage and description |
| `get_project_detail` | `tools/project.py` | Project metadata, runs, models (with stage) and teams |
| `get_project_run_detail` | `tools/project.py` | Run metadata and its models |
| `get_model_detail` | `tools/project.py` | Model metadata, affiliated team and model runs |
| `get_model_run_detail` | `tools/project.py` | Model run metadata and the datasets it produced |
| `get_dataset_detail` | `tools/project.py` | Dataset metadata, its context and the tasks that use it |
| `get_task_detail` | `tools/project.py` | Task metadata (status, assignee, steps) and its context |
| `search_project_entities` | `tools/project.py` | Runs, models, model runs, datasets, tasks or teams across accessible projects |
| `search_catalogs` | `tools/catalog.py` | Visible catalogs with their live item counts |
| `search_catalog_models` / `search_catalog_datasets` | `tools/catalog.py` (`search_catalog`) | Visible catalog copies with status, Approved Public and, for curators, pending update |
| `get_catalog_item_detail` | `tools/catalog.py` | One catalog copy: live metadata, status, catalog, group; pending version for curators only |
| `search_docs` | `tools/docs.py` | The documentation pages that best match a question, each with a link and its best-matching excerpt |
| `get_doc_page` | `tools/docs.py` | One documentation page in full, as text, by title, slug or URL |
| `search_config_records` | `tools/config.py` | Config records the user is bound to, with status and kind |

Result links are HTML `<a>` tags built with `reverse()`; the model reproduces them verbatim. Every
returned link opens for the user who received it (`tests/test_tools.py` follows each one).
Each tool reports an item it cannot show as "not found or not accessible", never as forbidden.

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
- A new tool reads data only through `helpers/scope.py` or the catalog visibility helpers, and adds a test that a user with no role on the data gets "not found".
- Conversation history (server-side) is deferred; client-side `sessionStorage` persistence covers single-browser-session continuity.
- Redis channel layer configuration is an infrastructure concern; no application code change
  is needed when it is introduced.
