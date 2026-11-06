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
    from pipes.assistant.tools.catalog import search_catalog as _search_catalog
    from pipes.assistant.tools.config import search_config_records as _search_config_records
    from pipes.assistant.tools.docs import search_docs as _search_docs
    from pipes.assistant.tools.project import get_model_detail as _get_model_detail
    from pipes.assistant.tools.project import get_project_detail as _get_project_detail
    from pipes.assistant.tools.project import get_project_run_detail as _get_project_run_detail
    from pipes.assistant.tools.project import search_projects as _search_projects

    llm = get_llm_for_backend(settings.PIPES_ASSISTANT_BACKEND)
    system_prompt = build_system_prompt(family_display, family_labels or {})

    project_label       = family_labels.get('project',          'Project')
    project_run_label   = family_labels.get('project_run',      'Project Run')
    model_label         = family_labels.get('model',            'Model')
    model_run_label     = family_labels.get('model_run',        'Model Run')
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
        "Search PIPES documentation pages by keyword. "
        "Use when the user asks how to do something, wants instructions or guidance, or asks "
        "about PIPES features (e.g. 'how do I submit a config', 'what is a catalog group', "
        "'how does access control work'). Pass the topic or question as the query."
    ))
    def search_docs(query: str) -> str:
        return _search_docs(user, query)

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
            search_catalog_models, search_catalog_datasets,
            search_docs, search_config_records,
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
