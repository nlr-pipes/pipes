import json
from unittest.mock import AsyncMock, MagicMock, patch

from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser, User
from django.test import TransactionTestCase

from pipes.asgi import application


class ChatbotConsumerTest(TransactionTestCase):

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
