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
    from pipes.assistant.tools.myspace import get_project_detail as _get_project_detail
    from pipes.assistant.tools.myspace import search_projects as _search_projects

    llm = get_llm_for_backend(settings.PIPES_ASSISTANT_BACKEND)
    system_prompt = build_system_prompt(family_display, family_labels or {})

    @tool
    def search_projects(query: str) -> str:
        """Search projects the user has access to by name or keyword."""
        return _search_projects(user, query, family=family)

    @tool
    def get_project_detail(project_name_or_pk: str) -> str:
        """Get full details and hierarchy of a project by name or pk."""
        return _get_project_detail(user, project_name_or_pk, family=family)

    @tool
    def search_catalog(query: str) -> str:
        """Search the curated model and dataset catalog by name or keyword."""
        return _search_catalog(user, query, family=family)

    @tool
    def search_docs(query: str) -> str:
        """Search PIPES documentation pages by keyword."""
        return _search_docs(user, query)

    @tool
    def search_config_records(query: str) -> str:
        """Search config records the user has access to by name."""
        return _search_config_records(user, query, family=family)

    return create_agent(
        model=llm,
        tools=[search_projects, get_project_detail, search_catalog, search_docs, search_config_records],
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
