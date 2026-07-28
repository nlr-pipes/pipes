# AI Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a full-page-height AI assistant side panel to PIPES that streams answers from a pluggable LLM backend via LangChain, with five RBAC-scoped read-only tools (projects, catalog, docs, config records) and client-side navigation links.

**Architecture:** Django Channels WebSocket consumer receives a user message, builds a stateless LangChain `AgentExecutor` using a backend factory selected by `PIPES_ASSISTANT_BACKEND`, and streams tokens back as `{"type": "token", "content": "..."}` frames. Only `AZURE_OPENAI` is implemented in v1. The panel is a fixed drawer in `base.html` toggled by a robot icon in the navbar; Alpine.js manages open/close state.

**Tech Stack:** Django Channels 4.3, LangChain 1.3, `langchain-openai` (AzureChatOpenAI), Alpine.js, vanilla JS WebSocket API.

## Global Constraints

- Run all tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- No virtual environment — do not use `.venv` or `pyenv`
- All new app code lives under `pipes/assistant/`
- All tools receive `user` (Django `User` instance) and apply RBAC — no superuser bypass unless explicitly required
- `PIPES_ASSISTANT_BACKEND` defaults to `AZURE_OPENAI`; `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT_NAME`, `AZURE_OPENAI_API_VERSION` loaded from env via `os.environ.get()`
- Follow existing test patterns: `django.test.TestCase`, `make_entity()` helpers, `AccessRole`/`GroupResourceBinding` for RBAC fixtures
- Commit after every task

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `pipes/assistant/backends/__init__.py` | Create | Package marker |
| `pipes/assistant/backends/azure_openai.py` | Create | `get_llm()` → `AzureChatOpenAI` |
| `pipes/assistant/backends/factory.py` | Create | `get_llm_for_backend(backend_name)` dispatcher |
| `pipes/assistant/tools/__init__.py` | Create | Package marker |
| `pipes/assistant/tools/projects.py` | Create | `search_projects`, `get_project_detail` tools |
| `pipes/assistant/tools/catalog.py` | Create | `search_catalog` tool |
| `pipes/assistant/tools/docs.py` | Create | `search_docs` tool |
| `pipes/assistant/tools/config_records.py` | Create | `search_config_records` tool |
| `pipes/assistant/consumers/ChatbotWebsocketConsumer.py` | Modify | Full streaming agent consumer (calls factory) |
| `pipes/assistant/tests/__init__.py` | Create | Package marker |
| `pipes/assistant/tests/test_tools.py` | Create | Unit tests for all five tools |
| `pipes/assistant/tests/test_consumer.py` | Create | WebSocket consumer framing tests |
| `pipes/home/templates/base.html` | Modify | Robot icon toggle + `#assistant-panel` drawer |
| `pipes/assistant/static/assistant.css` | Modify | Panel styles |
| `pipes/settings/base.py` | Modify | `PIPES_ASSISTANT_BACKEND` + Azure OpenAI env vars + in-memory channel layer |
| `requirements/base.txt` | Modify | Add `langchain-openai` |
| `.env.example` | Modify | Document `PIPES_ASSISTANT_BACKEND` + four Azure OpenAI env vars |

---

## Task 1: Add `langchain-openai` dependency and settings

**Files:**
- Modify: `requirements/base.txt`
- Modify: `pipes/settings/base.py`
- Modify: `.env.example`

**Interfaces:**
- Produces: `AzureChatOpenAI` importable; `settings.PIPES_ASSISTANT_BACKEND` and `settings.AZURE_OPENAI_*` available to the backend factory

- [ ] **Step 1: Add `langchain-openai` to requirements**

  Open `requirements/base.txt`. After the `langchain==1.3.14` line, add:

  ```
  langchain-openai==0.3.27
  ```

- [ ] **Step 2: Install inside the Docker container**

  ```bash
  docker compose exec app pip install langchain-openai==0.3.27
  ```

  Expected: installs without error.

- [ ] **Step 3: Add assistant settings to `pipes/settings/base.py`**

  Add these lines near the bottom of `base.py`, after the AWS/SES block:

  ```python
  # AI Assistant
  PIPES_ASSISTANT_BACKEND = os.environ.get("PIPES_ASSISTANT_BACKEND", "AZURE_OPENAI")

  # Azure OpenAI backend (used when PIPES_ASSISTANT_BACKEND=AZURE_OPENAI)
  AZURE_OPENAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
  AZURE_OPENAI_API_KEY = os.environ.get("AZURE_OPENAI_API_KEY", "")
  AZURE_OPENAI_DEPLOYMENT_NAME = os.environ.get("AZURE_OPENAI_DEPLOYMENT_NAME", "")
  AZURE_OPENAI_API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-02-01")
  ```

- [ ] **Step 4: Add in-memory channel layer to `pipes/settings/base.py`**

  Add after the Azure block:

  ```python
  # Django Channels — in-memory layer for dev; swap for Redis in production
  CHANNEL_LAYERS = {
      "default": {
          "BACKEND": "channels.layers.InMemoryChannelLayer",
      }
  }
  ```

- [ ] **Step 5: Document env vars in `.env.example`**

  Open `.env.example` and add a section:

  ```
  # AI Assistant
  PIPES_ASSISTANT_BACKEND=AZURE_OPENAI

  # Azure OpenAI backend (required when PIPES_ASSISTANT_BACKEND=AZURE_OPENAI)
  AZURE_OPENAI_ENDPOINT=
  AZURE_OPENAI_API_KEY=
  AZURE_OPENAI_DEPLOYMENT_NAME=
  AZURE_OPENAI_API_VERSION=2024-02-01
  ```

- [ ] **Step 6: Verify import works**

  ```bash
  docker compose exec app python -c "from langchain_openai import AzureChatOpenAI; print('ok')"
  ```

  Expected: prints `ok`.

- [ ] **Step 7: Commit**

  ```bash
  git add requirements/base.txt pipes/settings/base.py .env.example
  git commit -m "feat: add langchain-openai dependency and assistant backend settings"
  ```

---

## Task 2: LLM backend factory

**Files:**
- Create: `pipes/assistant/backends/__init__.py`
- Create: `pipes/assistant/backends/azure_openai.py`
- Create: `pipes/assistant/backends/factory.py`

**Interfaces:**
- Consumes: `settings.PIPES_ASSISTANT_BACKEND`, `settings.AZURE_OPENAI_*` from Task 1
- Produces:
  - `get_llm_for_backend(backend_name: str) -> BaseChatModel` — used by the consumer in Task 5
  - Adding a new provider = add `backends/<name>.py` with `get_llm() -> BaseChatModel` and a branch in `factory.py`

- [ ] **Step 1: Create `pipes/assistant/backends/__init__.py`** (empty file)

- [ ] **Step 2: Write a failing test for the factory**

  Add a new file `pipes/assistant/tests/test_backends.py`:

  ```python
  from unittest.mock import patch

  from django.test import TestCase, override_settings


  class BackendFactoryTest(TestCase):

      @override_settings(
          PIPES_ASSISTANT_BACKEND='AZURE_OPENAI',
          AZURE_OPENAI_ENDPOINT='https://fake.openai.azure.com/',
          AZURE_OPENAI_API_KEY='fake-key',
          AZURE_OPENAI_DEPLOYMENT_NAME='gpt-4o',
          AZURE_OPENAI_API_VERSION='2024-02-01',
      )
      def test_azure_openai_backend_returns_llm(self):
          from pipes.assistant.backends.factory import get_llm_for_backend
          llm = get_llm_for_backend('AZURE_OPENAI')
          # AzureChatOpenAI is a BaseChatModel subclass
          from langchain_core.language_models import BaseChatModel
          self.assertIsInstance(llm, BaseChatModel)

      def test_unknown_backend_raises(self):
          from pipes.assistant.backends.factory import get_llm_for_backend
          with self.assertRaises(ValueError):
              get_llm_for_backend('UNKNOWN_BACKEND')
  ```

- [ ] **Step 3: Run tests to verify they fail**

  ```bash
  docker compose exec app python manage.py test pipes.assistant.tests.test_backends --settings pipes.settings.local
  ```

  Expected: `ImportError` — factory module does not exist yet.

- [ ] **Step 4: Implement `pipes/assistant/backends/azure_openai.py`**

  ```python
  from django.conf import settings
  from langchain_openai import AzureChatOpenAI


  def get_llm():
      return AzureChatOpenAI(
          azure_endpoint=settings.AZURE_OPENAI_ENDPOINT,
          api_key=settings.AZURE_OPENAI_API_KEY,
          azure_deployment=settings.AZURE_OPENAI_DEPLOYMENT_NAME,
          api_version=settings.AZURE_OPENAI_API_VERSION,
          streaming=True,
      )
  ```

- [ ] **Step 5: Implement `pipes/assistant/backends/factory.py`**

  ```python
  from langchain_core.language_models import BaseChatModel


  def get_llm_for_backend(backend_name: str) -> BaseChatModel:
      """Return a configured LangChain LLM for the given backend name.

      To add a new backend, create pipes/assistant/backends/<name>.py
      exposing get_llm() -> BaseChatModel, then add a branch here.
      """
      if backend_name == 'AZURE_OPENAI':
          from pipes.assistant.backends.azure_openai import get_llm
          return get_llm()
      raise ValueError(
          f"Unknown PIPES_ASSISTANT_BACKEND: '{backend_name}'. "
          "Supported: AZURE_OPENAI"
      )
  ```

- [ ] **Step 6: Run tests to verify they pass**

  ```bash
  docker compose exec app python manage.py test pipes.assistant.tests.test_backends --settings pipes.settings.local
  ```

  Expected: all pass.

- [ ] **Step 7: Commit**

  ```bash
  git add pipes/assistant/backends/ pipes/assistant/tests/test_backends.py
  git commit -m "feat: add LLM backend factory with PIPES_ASSISTANT_BACKEND dispatch"
  ```

---

## Task 3: `search_projects` and `get_project_detail` tools

**Files:**
- Create: `pipes/assistant/tools/__init__.py`
- Create: `pipes/assistant/tools/projects.py`
- Create: `pipes/assistant/tests/__init__.py`
- Create: `pipes/assistant/tests/test_tools.py` (projects section only)

**Interfaces:**
- Consumes: `Entity`, `EntityVersion`, `EntityRelationship` from `pipes.domain.models`; `GroupResourceBinding`, `UserResourceBinding` from `pipes.access.models`; `ContentType` from `django.contrib.contenttypes.models`
- Produces:
  - `search_projects(user, query="") -> str` — returns newline-separated list of accessible project summaries
  - `get_project_detail(user, project_name_or_pk) -> str` — returns structured project hierarchy text

- [ ] **Step 1: Create `pipes/assistant/tools/__init__.py`** (empty file)

- [ ] **Step 2: Create `pipes/assistant/tests/__init__.py`** (empty file)

- [ ] **Step 3: Write failing tests for `search_projects` and `get_project_detail`**

  Create `pipes/assistant/tests/test_tools.py`:

  ```python
  from django.contrib.auth.models import User
  from django.contrib.contenttypes.models import ContentType
  from django.test import TestCase

  from pipes.access.models import (
      AccessGroup, AccessRole, GroupMembership,
      GroupResourceBinding, UserResourceBinding,
  )
  from pipes.domain.models import Entity, EntityRelationship, EntityVersion
  from pipes.family.models import Family


  def make_role(name, level):
      role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
      return role


  def make_entity(family, kind, name, user=None):
      e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
      EntityVersion.objects.create(
          entity=e, version=1, is_current=True,
          metadata={'name': name, 'title': name + ' title'},
      )
      return e


  def bind_user(user, entity):
      ct = ContentType.objects.get_for_model(Entity)
      role = make_role('Viewer', 1)
      UserResourceBinding.objects.create(user=user, content_type=ct, object_id=entity.pk, role=role)


  class SearchProjectsToolTest(TestCase):
      def setUp(self):
          Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
          self.user = User.objects.create_user(username='u1', password='pass')
          self.other = User.objects.create_user(username='u2', password='pass')
          self.project = make_entity('default', 'project', 'Alpha Project', self.user)

      def test_returns_accessible_project(self):
          from pipes.assistant.tools.projects import search_projects
          bind_user(self.user, self.project)
          result = search_projects(self.user, 'Alpha')
          self.assertIn('Alpha Project', result)

      def test_excludes_inaccessible_project(self):
          from pipes.assistant.tools.projects import search_projects
          result = search_projects(self.user, '')
          self.assertNotIn('Alpha Project', result)

      def test_superuser_sees_all(self):
          from pipes.assistant.tools.projects import search_projects
          su = User.objects.create_superuser(username='su', password='pass')
          result = search_projects(su, '')
          self.assertIn('Alpha Project', result)


  class GetProjectDetailToolTest(TestCase):
      def setUp(self):
          Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
          self.user = User.objects.create_user(username='u1', password='pass')
          self.project = make_entity('default', 'project', 'Beta Project', self.user)
          bind_user(self.user, self.project)

      def test_returns_project_detail(self):
          from pipes.assistant.tools.projects import get_project_detail
          result = get_project_detail(self.user, 'Beta Project')
          self.assertIn('Beta Project', result)

      def test_returns_not_found_for_inaccessible(self):
          from pipes.assistant.tools.projects import get_project_detail
          other = User.objects.create_user(username='u2', password='pass')
          result = get_project_detail(other, 'Beta Project')
          self.assertIn('not found', result.lower())

      def test_includes_run_count(self):
          from pipes.assistant.tools.projects import get_project_detail
          run = make_entity('default', 'project_run', 'Run 1', self.user)
          EntityRelationship.objects.create(source=self.project, target=run, label='runs')
          result = get_project_detail(self.user, 'Beta Project')
          self.assertIn('Run 1', result)
  ```

- [ ] **Step 4: Run tests to verify they fail**

  ```bash
  docker compose exec app python manage.py test pipes.assistant.tests.test_tools.SearchProjectsToolTest pipes.assistant.tests.test_tools.GetProjectDetailToolTest --settings pipes.settings.local
  ```

  Expected: `ImportError` — `pipes.assistant.tools.projects` does not exist yet.

- [ ] **Step 5: Implement `pipes/assistant/tools/projects.py`**

  ```python
  from django.contrib.contenttypes.models import ContentType
  from django.db.models import Q

  from pipes.access.models import GroupResourceBinding, UserResourceBinding
  from pipes.domain.models import Entity, EntityRelationship


  def _accessible_projects(user):
      family = 'default'  # tools operate across all families for the user
      if user.is_superuser:
          return Entity.objects.filter(kind='project')
      ct = ContentType.objects.get_for_model(Entity)
      direct_ids = UserResourceBinding.objects.filter(
          user=user, content_type=ct,
      ).values_list('object_id', flat=True)
      group_ids = GroupResourceBinding.objects.filter(
          content_type=ct,
          group__memberships__user=user,
      ).values_list('object_id', flat=True)
      return Entity.objects.filter(kind='project').filter(
          Q(pk__in=direct_ids) | Q(pk__in=group_ids)
      ).distinct()


  def search_projects(user, query=""):
      """Return a text list of projects accessible to user, optionally filtered by query."""
      qs = _accessible_projects(user)
      if query:
          qs = qs.filter(
              Q(name__icontains=query) | Q(versions__metadata__title__icontains=query)
          ).distinct()
      if not qs.exists():
          return "No accessible projects found."
      lines = []
      for p in qs[:20]:
          lines.append(f"- {p.name} (pk={p.pk}, created={p.created_at.date()})")
      return "\n".join(lines)


  def get_project_detail(user, project_name_or_pk):
      """Return a structured summary of a project and its hierarchy."""
      qs = _accessible_projects(user)
      try:
          pk = int(project_name_or_pk)
          project = qs.filter(pk=pk).first()
      except (ValueError, TypeError):
          project = qs.filter(name__icontains=project_name_or_pk).first()
      if not project:
          return f"Project '{project_name_or_pk}' not found or not accessible."
      lines = [f"Project: {project.name} (pk={project.pk})"]
      runs = EntityRelationship.objects.filter(
          source=project, label='runs'
      ).select_related('target')
      for rel in runs[:10]:
          run = rel.target
          lines.append(f"  Run: {run.name} (pk={run.pk})")
          models_ = EntityRelationship.objects.filter(
              source=run, label='requires'
          ).select_related('target')
          for mrel in models_[:5]:
              lines.append(f"    Model: {mrel.target.name} (pk={mrel.target.pk})")
      url = f"/project/{project.pk}/overview/"
      lines.append(f"URL: {url}")
      return "\n".join(lines)
  ```

- [ ] **Step 6: Run tests to verify they pass**

  ```bash
  docker compose exec app python manage.py test pipes.assistant.tests.test_tools.SearchProjectsToolTest pipes.assistant.tests.test_tools.GetProjectDetailToolTest --settings pipes.settings.local
  ```

  Expected: all pass.

- [ ] **Step 7: Commit**

  ```bash
  git add pipes/assistant/tools/ pipes/assistant/tests/
  git commit -m "feat: add search_projects and get_project_detail tools"
  ```

---

## Task 4: `search_catalog`, `search_docs`, `search_config_records` tools

**Files:**
- Create: `pipes/assistant/tools/catalog.py`
- Create: `pipes/assistant/tools/docs.py`
- Create: `pipes/assistant/tools/config_records.py`
- Modify: `pipes/assistant/tests/test_tools.py` (add three new test classes)

**Interfaces:**
- Consumes:
  - `get_visible_catalog_items(user, kind, curated_only=True)` from `pipes.catalog.utils`
  - `FullDoc`, `SideDoc` Wagtail page models from `pipes.docs.models`
  - `ConfigRecord` from `pipes.config.models`; `GroupResourceBinding`, `UserResourceBinding` from `pipes.access.models`
- Produces:
  - `search_catalog(user, query="", kind="catalog_model") -> str`
  - `search_docs(user, query) -> str`
  - `search_config_records(user, query="") -> str`

- [ ] **Step 1: Write failing tests — append to `pipes/assistant/tests/test_tools.py`**

  ```python
  from pipes.catalog.models import Catalog, CatalogItem


  class SearchCatalogToolTest(TestCase):
      def setUp(self):
          Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
          self.user = User.objects.create_user(username='cu', password='pass')
          self.entity = make_entity('default', 'catalog_model', 'ToolA', self.user)
          self.catalog = Catalog.objects.create(name='Main', is_public=True)
          self.item = CatalogItem.objects.create(
              entity_version=self.entity.current_version,
              status='curated',
          )
          self.catalog.items.add(self.item)

      def test_returns_curated_item(self):
          from pipes.assistant.tools.catalog import search_catalog
          result = search_catalog(self.user, 'ToolA', kind='catalog_model')
          self.assertIn('ToolA', result)

      def test_empty_when_no_results(self):
          from pipes.assistant.tools.catalog import search_catalog
          result = search_catalog(self.user, 'NoSuchTool', kind='catalog_model')
          self.assertIn('No', result)


  class SearchDocsToolTest(TestCase):
      def test_empty_when_no_pages(self):
          from pipes.assistant.tools.docs import search_docs
          user = User.objects.create_user(username='du', password='pass')
          result = search_docs(user, 'nonexistent topic xyz')
          self.assertIn('No', result)


  class SearchConfigRecordsToolTest(TestCase):
      def setUp(self):
          Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
          self.user = User.objects.create_user(username='cr_user', password='pass')
          self.project = make_entity('default', 'project', 'Config Project', self.user)
          bind_user(self.user, self.project)

      def test_returns_accessible_config(self):
          from pipes.assistant.tools.config_records import search_config_records
          from pipes.config.models import ConfigRecord
          cfg = ConfigRecord.objects.create(
              family='default', name='my-config',
              status='DRAFT', format='TOML', anchor=self.project,
          )
          result = search_config_records(self.user, 'my-config')
          self.assertIn('my-config', result)

      def test_excludes_inaccessible_config(self):
          from pipes.assistant.tools.config_records import search_config_records
          from pipes.config.models import ConfigRecord
          other_project = make_entity('default', 'project', 'Other Project')
          ConfigRecord.objects.create(
              family='default', name='other-config',
              status='DRAFT', format='TOML', anchor=other_project,
          )
          other_user = User.objects.create_user(username='nobody', password='pass')
          result = search_config_records(other_user, 'other-config')
          self.assertIn('No', result)
  ```

- [ ] **Step 2: Run tests to verify they fail**

  ```bash
  docker compose exec app python manage.py test pipes.assistant.tests.test_tools.SearchCatalogToolTest pipes.assistant.tests.test_tools.SearchDocsToolTest pipes.assistant.tests.test_tools.SearchConfigRecordsToolTest --settings pipes.settings.local
  ```

  Expected: `ImportError` for the three tool modules.

- [ ] **Step 3: Implement `pipes/assistant/tools/catalog.py`**

  ```python
  from pipes.catalog.utils import get_visible_catalog_items


  def search_catalog(user, query="", kind="catalog_model"):
      """Return curated catalog items of the given kind accessible to user."""
      items = get_visible_catalog_items(user, kind, curated_only=True)
      if query:
          items = [
              i for i in items
              if query.lower() in (i.entity_version.entity.name or '').lower()
              or query.lower() in str(i.entity_version.metadata).lower()
          ]
      if not items:
          return f"No {kind.replace('_', ' ')} catalog items found."
      lines = []
      for item in items[:20]:
          e = item.entity_version.entity
          url = f"/catalog/{'models' if kind == 'catalog_model' else 'datasets'}/{item.pk}/"
          lines.append(f"- {e.name} (status={item.status}, pk={item.pk}) — {url}")
      return "\n".join(lines)
  ```

- [ ] **Step 4: Implement `pipes/assistant/tools/docs.py`**

  ```python
  from wagtail.models import Page


  def search_docs(user, query):
      """Search Wagtail FullDoc and SideDoc pages by keyword."""
      if not query:
          return "Please provide a search term."
      results = Page.objects.live().search(query)[:10]
      if not results:
          return "No documentation pages found for that query."
      lines = []
      for page in results:
          specific = page.specific
          lines.append(f"- {page.title} — /docs/{page.slug}/")
      return "\n".join(lines)
  ```

- [ ] **Step 5: Implement `pipes/assistant/tools/config_records.py`**

  ```python
  from django.contrib.contenttypes.models import ContentType
  from django.db.models import Q

  from pipes.access.models import GroupResourceBinding, UserResourceBinding
  from pipes.config.models import ConfigRecord
  from pipes.domain.models import Entity


  def _accessible_anchor_pks(user):
      if user.is_superuser:
          return Entity.objects.values_list('pk', flat=True)
      ct = ContentType.objects.get_for_model(Entity)
      direct = UserResourceBinding.objects.filter(
          user=user, content_type=ct,
      ).values_list('object_id', flat=True)
      via_group = GroupResourceBinding.objects.filter(
          content_type=ct,
          group__memberships__user=user,
      ).values_list('object_id', flat=True)
      return list(set(list(direct) + list(via_group)))


  def search_config_records(user, query=""):
      """Return ConfigRecords whose anchor entity the user can access."""
      anchor_pks = _accessible_anchor_pks(user)
      qs = ConfigRecord.objects.filter(anchor_id__in=anchor_pks)
      if query:
          qs = qs.filter(name__icontains=query)
      if not qs.exists():
          return "No accessible config records found."
      lines = []
      for cfg in qs[:20]:
          anchor_name = cfg.anchor.name if cfg.anchor_id else '—'
          lines.append(
              f"- {cfg.name} (status={cfg.status}, kind={cfg.effective_context_kind}, anchor={anchor_name})"
          )
      return "\n".join(lines)
  ```

- [ ] **Step 6: Run tests to verify they pass**

  ```bash
  docker compose exec app python manage.py test pipes.assistant.tests.test_tools --settings pipes.settings.local
  ```

  Expected: all pass.

- [ ] **Step 7: Commit**

  ```bash
  git add pipes/assistant/tools/ pipes/assistant/tests/test_tools.py
  git commit -m "feat: add search_catalog, search_docs, search_config_records tools"
  ```

---

## Task 5: WebSocket consumer with streaming LangChain agent

**Files:**
- Modify: `pipes/assistant/consumers/ChatbotWebsocketConsumer.py`
- Create: `pipes/assistant/tests/test_consumer.py`

**Interfaces:**
- Consumes: all five tool functions from Tasks 3–4; `get_llm_for_backend` from `pipes.assistant.backends.factory` (Task 2); `settings.PIPES_ASSISTANT_BACKEND`
- Produces: WebSocket frames `{"type": "token", "content": "..."}`, `{"type": "done"}`, `{"type": "error", "content": "..."}`

- [ ] **Step 1: Write failing consumer tests**

  Create `pipes/assistant/tests/test_consumer.py`:

  ```python
  import json
  from unittest.mock import AsyncMock, MagicMock, patch

  from channels.testing import WebsocketCommunicator
  from django.contrib.auth.models import AnonymousUser, User
  from django.test import TestCase

  from pipes.asgi import application


  class ChatbotConsumerTest(TestCase):

      async def _make_communicator(self, user=None):
          communicator = WebsocketCommunicator(application, "/ws/chatbot/")
          if user:
              communicator.scope["user"] = user
          else:
              communicator.scope["user"] = AnonymousUser()
          return communicator

      async def test_anonymous_user_rejected(self):
          communicator = await self._make_communicator(user=None)
          connected, _ = await communicator.connect()
          self.assertFalse(connected)

      async def test_sends_token_and_done_frames(self):
          user = await User.objects.acreate(username='ws_user', password='pass')
          communicator = await self._make_communicator(user=user)

          async def fake_astream_events(input_, config=None, version=None):
              yield {"event": "on_chat_model_stream", "data": {"chunk": MagicMock(content="Hello")}}

          with patch(
              'pipes.assistant.consumers.ChatbotWebsocketConsumer._get_executor',
          ) as mock_get:
              mock_executor = MagicMock()
              mock_executor.astream_events = fake_astream_events
              mock_get.return_value = mock_executor
              connected, _ = await communicator.connect()
              self.assertTrue(connected)
              await communicator.send_json_to({"message": "hi"})
              token_frame = await communicator.receive_json_from()
              self.assertEqual(token_frame["type"], "token")
              self.assertEqual(token_frame["content"], "Hello")
              done_frame = await communicator.receive_json_from()
              self.assertEqual(done_frame["type"], "done")
          await communicator.disconnect()

      async def test_sends_error_frame_on_exception(self):
          user = await User.objects.acreate(username='ws_err_user', password='pass')
          communicator = await self._make_communicator(user=user)

          async def failing_astream_events(input_, config=None, version=None):
              raise RuntimeError("LLM unavailable")
              yield  # make it a generator

          with patch(
              'pipes.assistant.consumers.ChatbotWebsocketConsumer._get_executor',
          ) as mock_get:
              mock_executor = MagicMock()
              mock_executor.astream_events = failing_astream_events
              mock_get.return_value = mock_executor
              connected, _ = await communicator.connect()
              await communicator.send_json_to({"message": "hi"})
              frame = await communicator.receive_json_from()
              self.assertEqual(frame["type"], "error")
          await communicator.disconnect()
  ```

- [ ] **Step 2: Run tests to verify they fail**

  ```bash
  docker compose exec app python manage.py test pipes.assistant.tests.test_consumer --settings pipes.settings.local
  ```

  Expected: tests fail (consumer is empty, `_get_executor` doesn't exist).

- [ ] **Step 3: Implement `ChatbotWebsocketConsumer`**

  Replace the contents of `pipes/assistant/consumers/ChatbotWebsocketConsumer.py`:

  ```python
  import json
  import logging

  from channels.generic.websocket import AsyncWebsocketConsumer
  from django.conf import settings
  from langchain.agents import AgentExecutor, create_tool_calling_agent
  from langchain.tools import Tool
  from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

  from pipes.assistant.backends.factory import get_llm_for_backend
  from pipes.assistant.tools.catalog import search_catalog
  from pipes.assistant.tools.config_records import search_config_records
  from pipes.assistant.tools.docs import search_docs
  from pipes.assistant.tools.projects import get_project_detail, search_projects

  logger = logging.getLogger(__name__)


  class ChatbotWebsocketConsumer(AsyncWebsocketConsumer):

      async def connect(self):
          user = self.scope.get("user")
          if not user or not user.is_authenticated:
              await self.close(code=4003)
              return
          await self.accept()

      async def disconnect(self, close_code):
          pass

      async def receive(self, text_data):
          user = self.scope["user"]
          try:
              data = json.loads(text_data)
              message = data.get("message", "").strip()
          except (json.JSONDecodeError, AttributeError):
              await self._send_error("Invalid message format.")
              return
          if not message:
              return
          executor = self._get_executor(user)
          try:
              async for event in executor.astream_events(
                  {"input": message}, version="v1"
              ):
                  if event["event"] == "on_chat_model_stream":
                      chunk = event["data"]["chunk"]
                      if chunk.content:
                          await self.send(text_data=json.dumps({
                              "type": "token",
                              "content": chunk.content,
                          }))
          except Exception as exc:
              logger.error("Assistant error: %s", exc)
              await self._send_error("Something went wrong. Please try again.")
              return
          await self.send(text_data=json.dumps({"type": "done"}))

      async def _send_error(self, message):
          await self.send(text_data=json.dumps({"type": "error", "content": message}))

      def _get_executor(self, user):
          llm = get_llm_for_backend(settings.PIPES_ASSISTANT_BACKEND)
          tools = [
              Tool(
                  name="search_projects",
                  func=lambda q: search_projects(user, q),
                  description="Search projects the user has access to. Input: search query string.",
              ),
              Tool(
                  name="get_project_detail",
                  func=lambda name_or_pk: get_project_detail(user, name_or_pk),
                  description="Get full details and hierarchy of a project. Input: project name or pk.",
              ),
              Tool(
                  name="search_catalog",
                  func=lambda q: search_catalog(user, q),
                  description="Search the curated model catalog. Input: search query string.",
              ),
              Tool(
                  name="search_docs",
                  func=lambda q: search_docs(user, q),
                  description="Search PIPES documentation pages. Input: search query string.",
              ),
              Tool(
                  name="search_config_records",
                  func=lambda q: search_config_records(user, q),
                  description="Search config records the user has access to. Input: search query string.",
              ),
          ]
          prompt = ChatPromptTemplate.from_messages([
              ("system", (
                  "You are the PIPES AI Assistant. PIPES is a pipeline management platform "
                  "for integrated modeling teams. Help users find information about their "
                  "projects, runs, models, datasets, catalog entries, docs, and config records. "
                  "When you reference a page, include its relative URL (e.g. /project/42/overview/) "
                  "so users can click through. Be concise."
              )),
              ("human", "{input}"),
              MessagesPlaceholder(variable_name="agent_scratchpad"),
          ])
          agent = create_tool_calling_agent(llm, tools, prompt)
          return AgentExecutor(agent=agent, tools=tools, verbose=False)
  ```

- [ ] **Step 4: Run consumer tests**

  ```bash
  docker compose exec app python manage.py test pipes.assistant.tests.test_consumer --settings pipes.settings.local
  ```

  Expected: all pass.

- [ ] **Step 5: Commit**

  ```bash
  git add pipes/assistant/consumers/ChatbotWebsocketConsumer.py pipes/assistant/tests/test_consumer.py
  git commit -m "feat: implement streaming WebSocket consumer with LangChain agent"
  ```

---

## Task 6: Run all assistant tests together

**Files:** (no new files)

- [ ] **Step 1: Run the full assistant test suite**

  ```bash
  docker compose exec app python manage.py test pipes.assistant --settings pipes.settings.local
  ```

  Expected: all tests pass (tools, backends, consumer).

- [ ] **Step 2: Run existing myspace tests to catch regressions**

  ```bash
  docker compose exec app python manage.py test pipes.myspace --settings pipes.settings.local
  ```

  Expected: all pass.

---

## Task 7: Assistant panel UI in `base.html` and `assistant.css`

**Files:**
- Modify: `pipes/home/templates/base.html`
- Modify: `pipes/assistant/static/assistant.css`

**Interfaces:**
- Consumes: existing Alpine.js setup in `base.html`; `#assistant-panel` must not conflict with `#right-sidebar` z-index or layout
- Produces: `#assistant-panel` drawer in DOM; `fa-robot` toggle button in navbar; Alpine.js `assistantOpen` state; `assistant.css` loaded globally

- [ ] **Step 1: Add `assistant.css` to base.html**

  In `base.html`, find the block that loads per-app CSS (near `<head>`) and add:

  ```html
  <link rel="stylesheet" href="{% static 'assistant.css' %}">
  ```

- [ ] **Step 2: Add robot toggle button to navbar**

  In `base.html`, locate the family selector button in the subnav (the `fa-people-roof` button). Immediately after it, add:

  ```html
  <button
    id="assistant-toggle"
    aria-label="Toggle AI Assistant"
    @click="assistantOpen = !assistantOpen"
    x-data
    title="AI Assistant">
    <i class="fa-solid fa-robot"></i>
  </button>
  ```

- [ ] **Step 3: Add `#assistant-panel` drawer to base.html**

  Immediately before the closing `</body>` tag, add the panel. It uses an Alpine.js component with its own `x-data` scope keyed to `window.assistantOpen`:

  ```html
  <!-- AI Assistant Panel -->
  <div
    id="assistant-panel"
    x-data="{
      open: false,
      messages: [],
      input: '',
      ws: null,
      currentBuffer: '',
      init() {
        window.addEventListener('assistant:toggle', () => { this.open = !this.open; if (this.open) this.$nextTick(() => this.connect()); });
      },
      connect() {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) return;
        const proto = location.protocol === 'https:' ? 'wss' : 'ws';
        this.ws = new WebSocket(proto + '://' + location.host + '/ws/chatbot/');
        this.ws.onmessage = (e) => {
          const frame = JSON.parse(e.data);
          if (frame.type === 'token') {
            this.currentBuffer += frame.content;
            if (this.messages.length && this.messages[this.messages.length-1].role === 'assistant') {
              this.messages[this.messages.length-1].text = this.currentBuffer;
            } else {
              this.messages.push({ role: 'assistant', text: this.currentBuffer });
            }
          } else if (frame.type === 'done') {
            this.currentBuffer = '';
          } else if (frame.type === 'error') {
            this.messages.push({ role: 'error', text: frame.content });
            this.currentBuffer = '';
          }
        };
      },
      send() {
        const msg = this.input.trim();
        if (!msg) return;
        this.messages.push({ role: 'user', text: msg });
        this.input = '';
        this.connect();
        this.ws.send(JSON.stringify({ message: msg }));
      }
    }"
    :class="{ 'assistant-panel-open': open }"
    x-show="true">
    <div id="assistant-panel-inner">
      <div id="assistant-header">
        <span>AI Assistant</span>
        <button @click="open = false" aria-label="Close AI Assistant">
          <i class="fa-solid fa-xmark"></i>
        </button>
      </div>
      <div id="assistant-messages" x-ref="messages">
        <template x-for="(msg, idx) in messages" :key="idx">
          <div :class="'assistant-msg assistant-msg--' + msg.role">
            <span x-html="msg.text.replace(/(\/[\w\-\/]+\/)/g, '<a href=&quot;$1&quot;>$1</a>')"></span>
          </div>
        </template>
        <div x-show="messages.length === 0" class="assistant-empty">
          Ask me anything about your projects, catalog, or docs.
        </div>
      </div>
      <div id="assistant-input-row">
        <textarea
          id="assistant-input"
          x-model="input"
          placeholder="Ask a question..."
          rows="2"
          @keydown.enter.prevent="$event.shiftKey ? input += '\n' : send()">
        </textarea>
        <button id="assistant-send" @click="send()">
          <i class="fa-solid fa-paper-plane"></i>
        </button>
      </div>
    </div>
  </div>
  ```

  Also wire the toggle button to dispatch the event. Replace the toggle button from Step 2 with:

  ```html
  <button
    id="assistant-toggle"
    aria-label="Toggle AI Assistant"
    @click="$dispatch('assistant:toggle')"
    title="AI Assistant">
    <i class="fa-solid fa-robot"></i>
  </button>
  ```

- [ ] **Step 4: Write `assistant.css`**

  Replace the contents of `pipes/assistant/static/assistant.css`:

  ```css
  #assistant-toggle {
    background: none;
    border: none;
    cursor: pointer;
    padding: 4px 8px;
    color: inherit;
    font-size: 1rem;
  }

  #assistant-panel {
    position: fixed;
    top: 0;
    right: 0;
    height: 100vh;
    width: 380px;
    background: #fff;
    border-left: 1px solid #dee2e6;
    box-shadow: -2px 0 12px rgba(0,0,0,0.12);
    z-index: 1050;
    display: flex;
    flex-direction: column;
    transform: translateX(100%);
    transition: transform 0.25s ease;
  }

  #assistant-panel.assistant-panel-open {
    transform: translateX(0);
  }

  #assistant-panel-inner {
    display: flex;
    flex-direction: column;
    height: 100%;
    overflow: hidden;
  }

  #assistant-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 16px;
    border-bottom: 1px solid #dee2e6;
    font-weight: 600;
    font-size: 0.95rem;
    background: #f8f9fa;
    flex-shrink: 0;
  }

  #assistant-header button {
    background: none;
    border: none;
    cursor: pointer;
    color: #6c757d;
    font-size: 1rem;
    padding: 2px 4px;
  }

  #assistant-messages {
    flex: 1;
    overflow-y: auto;
    padding: 12px 16px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .assistant-empty {
    color: #adb5bd;
    font-size: 0.875rem;
    text-align: center;
    margin-top: 2rem;
  }

  .assistant-msg {
    max-width: 90%;
    padding: 8px 12px;
    border-radius: 8px;
    font-size: 0.875rem;
    line-height: 1.5;
    white-space: pre-wrap;
    word-break: break-word;
  }

  .assistant-msg--user {
    align-self: flex-end;
    background: #0d6efd;
    color: #fff;
  }

  .assistant-msg--assistant {
    align-self: flex-start;
    background: #f1f3f5;
    color: #212529;
  }

  .assistant-msg--error {
    align-self: flex-start;
    background: #fff3cd;
    color: #856404;
    border: 1px solid #ffc107;
  }

  .assistant-msg a {
    color: #0d6efd;
    text-decoration: underline;
  }

  .assistant-msg--user a {
    color: #cfe2ff;
  }

  #assistant-input-row {
    display: flex;
    gap: 8px;
    padding: 10px 12px;
    border-top: 1px solid #dee2e6;
    background: #f8f9fa;
    flex-shrink: 0;
  }

  #assistant-input {
    flex: 1;
    resize: none;
    border: 1px solid #ced4da;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 0.875rem;
    line-height: 1.4;
  }

  #assistant-input:focus {
    outline: none;
    border-color: #86b7fe;
    box-shadow: 0 0 0 0.2rem rgba(13, 110, 253, 0.25);
  }

  #assistant-send {
    background: #0d6efd;
    color: #fff;
    border: none;
    border-radius: 6px;
    padding: 6px 12px;
    cursor: pointer;
    font-size: 0.875rem;
    align-self: flex-end;
  }

  #assistant-send:hover {
    background: #0b5ed7;
  }
  ```

- [ ] **Step 5: Start the dev server and visually verify the panel**

  ```bash
  docker compose up
  ```

  Open the app in a browser. Verify:
  - Robot icon appears in the navbar (right side, near family selector)
  - Clicking it slides the panel in from the right
  - The existing docs right sidebar is unaffected
  - Closing with `×` slides the panel back out
  - The panel shows the empty state message
  - Entering a message and pressing Enter sends it (check browser DevTools → Network → WS for the frame)

  > Note: the LLM will not respond until Azure OpenAI env vars are configured. The WebSocket frame flow can still be verified.

- [ ] **Step 6: Commit**

  ```bash
  git add pipes/home/templates/base.html pipes/assistant/static/assistant.css
  git commit -m "feat: add AI assistant panel drawer to base.html"
  ```

---

## Task 8: Final integration smoke test

**Files:** (no new files)

- [ ] **Step 1: Run the full test suite for touched apps**

  ```bash
  docker compose exec app python manage.py test pipes.assistant pipes.myspace pipes.catalog pipes.config --settings pipes.settings.local
  ```

  Expected: all pass.

- [ ] **Step 2: Verify `chatbot.html` template is unused and clean it up**

  The `ChatbotView` at `/chatbot/` is now superseded by the panel in `base.html`. The view and URL can remain as a stub (useful for future standalone testing). No action required unless you want to remove it.

- [ ] **Step 3: Commit docs update**

  Update `CLAUDE.md` under `pipes/assistant` to document the app:

  In the project structure section of `CLAUDE.md`, update the `assistant/` line to:

  ```
  ├── assistant/              # AI assistant chatbot; ChatbotWebsocketConsumer streams LangChain AgentExecutor tokens over WebSocket (/ws/chatbot/); five RBAC-scoped read-only tools in tools/; panel UI injected via base.html (#assistant-panel drawer, fa-robot navbar toggle, Alpine.js); AzureChatOpenAI configured via AZURE_OPENAI_* env vars; stateless per message
  ```

  ```bash
  git add CLAUDE.md
  git commit -m "docs: document pipes.assistant app in CLAUDE.md"
  ```
