import json
import logging

from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from langchain.agents import create_agent
from langchain.tools import tool

from asgiref.sync import sync_to_async

from pipes.assistant.llm.factory import get_llm_for_backend
from pipes.assistant.prompt import build_system_prompt

logger = logging.getLogger(__name__)


def _chunk_text(content):
    """Return the plain text of a streamed chunk's content.

    Newer langchain-openai versions stream ``content`` as a list of content
    blocks (``{"type": "text", "text": ...}``) instead of a string. Only text
    blocks are forwarded; tool-call, reasoning and other blocks are skipped.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") in ("text", "output_text"):
                parts.append(block.get("text") or "")
        return "".join(parts)
    return ""


def _load_family_kind_labels():
    """Return a dict mapping family name → (display_name, labels_dict).

    Called once at WebSocket connect time; family labels are static config
    seeded by sync_families and never change without a server restart.
    """
    from pipes.family.models import Family
    result = {}
    for family in Family.objects.prefetch_related('kinds').all():
        labels = {fk.kind: fk.label or fk.kind for fk in family.kinds.all()}
        result[family.name] = (family.display_name or family.name.title(), labels)
    return result


def _get_agent_executor(user, family='default', family_display='Default', family_labels=None):
    """Build and return a LangChain agent for the given user and active family (stateless, per-request)."""
    from pipes.assistant.tools.catalog import get_catalog_item_detail as _get_catalog_item_detail
    from pipes.assistant.tools.catalog import search_catalog as _search_catalog
    from pipes.assistant.tools.catalog import search_catalogs as _search_catalogs
    from pipes.assistant.tools.config import search_config_records as _search_config_records
    from pipes.assistant.tools.docs import get_doc_page as _get_doc_page
    from pipes.assistant.tools.docs import search_docs as _search_docs
    from pipes.assistant.tools.project import get_dataset_detail as _get_dataset_detail
    from pipes.assistant.tools.project import get_model_detail as _get_model_detail
    from pipes.assistant.tools.project import get_model_run_detail as _get_model_run_detail
    from pipes.assistant.tools.project import get_project_detail as _get_project_detail
    from pipes.assistant.tools.project import get_project_run_detail as _get_project_run_detail
    from pipes.assistant.tools.project import get_task_detail as _get_task_detail
    from pipes.assistant.tools.project import search_project_entities as _search_project_entities
    from pipes.assistant.tools.project import search_projects as _search_projects

    family_labels = family_labels or {}
    llm = get_llm_for_backend(settings.PIPES_ASSISTANT_BACKEND)
    system_prompt = build_system_prompt(family_display, family_labels or {})

    project_label       = family_labels.get('project',          'Project')
    project_run_label   = family_labels.get('project_run',      'Project Run')
    model_label         = family_labels.get('model',            'Model')
    model_run_label     = family_labels.get('model_run',        'Model Run')
    dataset_label       = family_labels.get('dataset',          'Dataset')
    task_label          = family_labels.get('task',             'Task')
    team_label          = family_labels.get('team',             'Team')
    cat_model_label     = family_labels.get('catalog_model',    'Model')
    cat_dataset_label   = family_labels.get('catalog_dataset',  'Dataset')

    @tool(description=(
        f"List {project_label}s the user has access to, filtered by name or keyword. "
        f"Use when the user asks to list, find, or browse their {project_label}s (e.g. 'list my "
        f"{project_label}s', 'find {project_label}s about X', 'what {project_label}s do I have'). "
        f"Pass an empty string to list all accessible {project_label}s. "
        f"Returns a linked list; call get_project_detail for a specific {project_label}'s structure."
    ))
    def search_projects(query: str) -> str:
        return _search_projects(user, query, family=family)

    @tool(description=(
        f"Get the full details of a specific {project_label}: its metadata (owner, description, dates, "
        f"assumptions, requirements, scenarios, milestones) plus its {project_run_label}s and {model_label}s "
        f"with their own metadata. "
        f"Use whenever the user asks anything about a specific {project_label} — who owns it, what it is about, "
        f"its schedule, its structure, its {project_run_label}s, or its {model_label}s "
        f"(e.g. 'tell me about {project_label} X', 'who owns X', 'describe X', "
        f"'what {project_run_label}s does X have', 'what {model_label}s are in X'). "
        f"Pass the {project_label} name or its identifier."
    ))
    def get_project_detail(project_name_or_pk: str) -> str:
        return _get_project_detail(user, project_name_or_pk, family=family)

    @tool(description=(
        f"Get the full details of a specific {project_run_label}: its metadata (description, dates, "
        f"assumptions, requirements, scenarios, topology) plus its {model_label}s with their own metadata. "
        f"Use when the user asks anything about a specific {project_run_label} — what it is, its schedule, "
        f"its {model_label}s, or its configuration "
        f"(e.g. 'tell me about run X', 'what {model_label}s are in run X', 'describe run X'). "
        f"Pass the {project_run_label} name or its identifier."
    ))
    def get_project_run_detail(run_name_or_pk: str) -> str:
        return _get_project_run_detail(user, run_name_or_pk, family=family)

    @tool(description=(
        f"Get the full details of a specific {model_label}: its metadata (type, description, team, "
        f"dates, assumptions, requirements, scenarios) plus its {model_run_label}s with their metadata. "
        f"Use when the user asks anything about a specific {model_label} — what it does, who owns it, "
        f"its schedule, its {model_run_label}s, or its configuration "
        f"(e.g. 'tell me about model X', 'describe model X', 'what runs does model X have'). "
        f"Pass the {model_label} name or its identifier."
    ))
    def get_model_detail(model_name_or_pk: str) -> str:
        return _get_model_detail(user, model_name_or_pk, family=family)

    @tool(description=(
        f"Get the full details of a specific {model_run_label}: its metadata (version, source code, "
        f"configuration, environment) plus the {dataset_label}s it produced. "
        f"Use when the user asks about a specific {model_run_label} "
        f"(e.g. 'tell me about {model_run_label} X', 'what did {model_run_label} X produce'). "
        f"Pass the {model_run_label} name or its identifier."
    ))
    def get_model_run_detail(model_run_name_or_pk: str) -> str:
        return _get_model_run_detail(user, model_run_name_or_pk, family=family)

    @tool(description=(
        f"Get the full details of a specific {dataset_label}: its metadata plus the {model_run_label}, "
        f"{model_label} and {project_label} it belongs to and the {task_label}s that use it. "
        f"Use when the user asks about a specific {dataset_label} "
        f"(e.g. 'describe {dataset_label} X', 'which {task_label}s use {dataset_label} X'). "
        f"Pass the {dataset_label} name or its identifier."
    ))
    def get_dataset_detail(dataset_name_or_pk: str) -> str:
        return _get_dataset_detail(user, dataset_name_or_pk, family=family)

    @tool(description=(
        f"Get the full details of a specific {task_label}: status, assignee, steps, parameters and "
        f"the {dataset_label} and {project_label} it belongs to. "
        f"Use when the user asks about a specific {task_label} "
        f"(e.g. 'what is the status of {task_label} X', 'who is assigned to {task_label} X'). "
        f"Pass the {task_label} name or its identifier."
    ))
    def get_task_detail(task_name_or_pk: str) -> str:
        return _get_task_detail(user, task_name_or_pk, family=family)

    @tool(description=(
        f"List or search the {project_run_label}s, {model_label}s, {model_run_label}s, {dataset_label}s, "
        f"{task_label}s or {team_label}s the user can see, across all their {project_label}s, with each "
        f"one's stage and {project_label}. `kind` is one of: project_run, model, model_run, dataset, "
        f"task, team. Use when the user looks for one of these by name or keyword without naming its "
        f"{project_label} (e.g. 'find {dataset_label}s about wind', 'which {task_label}s do I have'). "
        f"Pass an empty query to list them all."
    ))
    def search_project_entities(kind: str, query: str) -> str:
        return _search_project_entities(user, kind, query, family=family)

    @tool(description=(
        f"Search the curated {cat_model_label} catalog by name or keyword. "
        f"Use when the user asks about catalog {cat_model_label}s, modeling tools, or published "
        f"{cat_model_label} entries (e.g. 'find {cat_model_label}s for X', 'what {cat_model_label}s "
        f"are in the catalog', 'search catalog for X'). "
        f"Pass an empty string to list all visible {cat_model_label} catalog entries."
    ))
    def search_catalog_models(query: str) -> str:
        return _search_catalog(user, query, kind='catalog_model', family=family)

    @tool(description=(
        f"Search the curated {cat_dataset_label} catalog by name or keyword. "
        f"Use when the user asks about catalog datasets or published data entries (e.g. "
        f"'find datasets for X', 'what datasets are available', 'search catalog datasets'). "
        f"Pass an empty string to list all visible {cat_dataset_label} catalog entries."
    ))
    def search_catalog_datasets(query: str) -> str:
        return _search_catalog(user, query, kind='catalog_dataset', family=family)

    @tool(description=(
        "List the catalogs the user can open (public catalogs and catalogs they hold a role on), "
        "with how many published models and datasets each holds. "
        "Use when the user asks which catalogs exist or wants to browse a catalog "
        "(e.g. 'what catalogs can I see', 'find the catalog about X'). Pass an empty string to list all."
    ))
    def search_catalogs(query: str) -> str:
        return _search_catalogs(user, query)

    @tool(description=(
        f"Get the details of one catalog entry: its published (live) metadata, status, catalog, group "
        f"and whether it is Approved Public. `kind` is catalog_model ({cat_model_label}) or "
        f"catalog_dataset ({cat_dataset_label}). Use when the user asks about a specific catalog entry "
        f"(e.g. 'tell me about X in the catalog', 'is X public'). Pass the entry name or its identifier."
    ))
    def get_catalog_item_detail(name_or_pk: str, kind: str) -> str:
        return _get_catalog_item_detail(user, name_or_pk, kind=kind, family=family)

    @tool(description=(
        "Find the PIPES documentation pages that answer a question and return each page's link with "
        "the best-matching excerpt. Use for any how-to, concept or feature question (e.g. 'how do I "
        "submit a config', 'what is a catalog group', 'how does access control work'). Pass the topic "
        "or question as the query. Then call get_doc_page on the best match to read it in full."
    ))
    def search_docs(query: str) -> str:
        return _search_docs(user, query)

    @tool(description=(
        "Read one PIPES documentation page in full, by its title or slug (from search_docs). "
        "Use it to answer from the page's actual steps instead of from memory."
    ))
    def get_doc_page(title_or_slug: str) -> str:
        return _get_doc_page(user, title_or_slug)

    @tool(description=(
        f"Search config records (TOML/JSON/YAML intake files) the user has access to. "
        f"Use when the user asks about config files or intake records (e.g. 'find my config for X', "
        f"'show configs for {project_label} Y', 'what configs do I have', 'config status for X'). "
        f"Returns each record's name, status (Draft/Validated/Submitted), target kind, and anchor "
        f"{project_label}. Pass an empty string to list all accessible config records."
    ))
    def search_config_records(query: str) -> str:
        return _search_config_records(user, query, family=family)

    return create_agent(
        model=llm,
        tools=[
            search_projects, get_project_detail,
            get_project_run_detail, get_model_detail,
            get_model_run_detail, get_dataset_detail, get_task_detail,
            search_project_entities,
            search_catalogs, search_catalog_models, search_catalog_datasets,
            get_catalog_item_detail,
            search_docs, get_doc_page, search_config_records,
        ],
        system_prompt=system_prompt,
    )


class ChatbotWebsocketConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4003)
            return
        self._family_labels = await sync_to_async(_load_family_kind_labels)()
        await self.accept()

    async def disconnect(self, close_code):
        logger.info("AI assistant connection closed")

    async def receive(self, text_data):
        user = self.scope["user"]
        family = self.scope["session"].get("active_family", "default")
        try:
            data = json.loads(text_data)
            message = data.get("message", "").strip()
            history = data.get("history", [])
        except (json.JSONDecodeError, AttributeError):
            await self._send_error("Invalid message format.")
            return
        if not message:
            return
        try:
            family_display, family_labels = self._family_labels.get(family, (family.title(), {}))
            agent = _get_agent_executor(
                user, family=family,
                family_display=family_display,
                family_labels=family_labels,
            )
        except Exception as exc:
            logger.error("Assistant setup error: %s", exc)
            await self._send_error("The AI assistant is not available. Please contact the system admin.")
            return
        # Build message list: prior turns (human/assistant) then current message.
        messages = [
            ("human" if h["role"] == "user" else "assistant", h["text"])
            for h in history
            if h.get("role") in ("user", "assistant") and h.get("text")
        ]
        messages.append(("human", message))
        try:
            async for event in agent.astream_events(
                {"messages": messages}, version="v2"
            ):
                if event["event"] == "on_chat_model_stream":
                    chunk = event["data"]["chunk"]
                    text = _chunk_text(chunk.content)
                    if text:
                        await self.send(text_data=json.dumps({
                            "type": "token",
                            "content": text,
                        }))
        except Exception as exc:
            logger.error("Assistant error: %s", exc)
            await self._send_error("Something went wrong. Please try again.")
            return
        await self.send(text_data=json.dumps({"type": "done"}))

    async def _send_error(self, message):
        await self.send(text_data=json.dumps({"type": "error", "content": message}))
