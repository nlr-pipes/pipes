import json
import logging

from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from langchain.agents import create_agent
from langchain.tools import tool

from pipes.assistant.backends.factory import get_llm_for_backend

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are the PIPES AI Assistant. PIPES is a pipeline management platform "
    "for integrated modeling teams. Help users find information about their "
    "projects, runs, models, datasets, catalog entries, docs, and config records. "
    "When tools return HTML <a> tags, reproduce them verbatim — do not reformat "
    "them as markdown links or plain text. Do not include (pk N) in your responses. "
    "Be concise."
)


def _get_agent_executor(user):
    """Build and return a LangChain agent for the given user (stateless, per-request)."""
    from pipes.assistant.tools.catalog import search_catalog as _search_catalog
    from pipes.assistant.tools.config import search_config_records as _search_config_records
    from pipes.assistant.tools.docs import search_docs as _search_docs
    from pipes.assistant.tools.myspace import get_project_detail as _get_project_detail
    from pipes.assistant.tools.myspace import search_projects as _search_projects

    llm = get_llm_for_backend(settings.PIPES_ASSISTANT_BACKEND)

    @tool
    def search_projects(query: str) -> str:
        """Search projects the user has access to by name or keyword."""
        return _search_projects(user, query)

    @tool
    def get_project_detail(project_name_or_pk: str) -> str:
        """Get full details and hierarchy of a project by name or pk."""
        return _get_project_detail(user, project_name_or_pk)

    @tool
    def search_catalog(query: str) -> str:
        """Search the curated model catalog by name or keyword."""
        return _search_catalog(user, query)

    @tool
    def search_docs(query: str) -> str:
        """Search PIPES documentation pages by keyword."""
        return _search_docs(user, query)

    @tool
    def search_config_records(query: str) -> str:
        """Search config records the user has access to by name."""
        return _search_config_records(user, query)

    return create_agent(
        model=llm,
        tools=[search_projects, get_project_detail, search_catalog, search_docs, search_config_records],
        system_prompt=SYSTEM_PROMPT,
    )


class ChatbotWebsocketConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4003)
            return
        await self.accept()

    async def disconnect(self, close_code):
        logger.info("AI assistant connection closed")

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
        try:
            agent = _get_agent_executor(user)
        except Exception as exc:
            logger.error("Assistant setup error: %s", exc)
            await self._send_error("The AI assistant is not available. Please contact the system admin.")
            return
        try:
            async for event in agent.astream_events(
                {"messages": [("human", message)]}, version="v2"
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
