import json
from unittest.mock import AsyncMock, MagicMock, patch

from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase


def make_consumer(user):
    from pipes.assistant.consumers.ChatbotWebsocketConsumer import ChatbotWebsocketConsumer
    consumer = ChatbotWebsocketConsumer()
    consumer.scope = {"user": user}
    consumer.send = AsyncMock()
    consumer.accept = AsyncMock()
    consumer.close = AsyncMock()
    return consumer


class ChatbotConsumerTest(TestCase):

    async def test_anonymous_user_rejected(self):
        consumer = make_consumer(AnonymousUser())
        await consumer.connect()
        consumer.close.assert_awaited_once_with(code=4003)
        consumer.accept.assert_not_awaited()

    async def test_authenticated_user_accepted(self):
        user = await User.objects.acreate(username='ws_user', password='pass')
        consumer = make_consumer(user)
        await consumer.connect()
        consumer.accept.assert_awaited_once()

    async def test_sends_token_and_done_frames(self):
        user = await User.objects.acreate(username='ws_user2', password='pass')
        consumer = make_consumer(user)
        await consumer.connect()

        async def fake_astream_events(input_, version=None):
            chunk = MagicMock()
            chunk.content = "Hello"
            yield {"event": "on_chat_model_stream", "data": {"chunk": chunk}}

        mock_agent = MagicMock()
        mock_agent.astream_events = fake_astream_events

        with patch('pipes.assistant.consumers.ChatbotWebsocketConsumer._get_executor', return_value=mock_agent):
            await consumer.receive(text_data=json.dumps({"message": "hi"}))

        sent = [json.loads(call.kwargs['text_data']) for call in consumer.send.call_args_list]
        self.assertEqual(sent[0], {"type": "token", "content": "Hello"})
        self.assertEqual(sent[1], {"type": "done"})

    async def test_sends_error_frame_on_exception(self):
        user = await User.objects.acreate(username='ws_err_user', password='pass')
        consumer = make_consumer(user)
        await consumer.connect()

        async def failing_astream_events(input_, version=None):
            raise RuntimeError("LLM unavailable")
            yield

        mock_agent = MagicMock()
        mock_agent.astream_events = failing_astream_events

        with patch('pipes.assistant.consumers.ChatbotWebsocketConsumer._get_executor', return_value=mock_agent):
            await consumer.receive(text_data=json.dumps({"message": "hi"}))

        sent = [json.loads(call.kwargs['text_data']) for call in consumer.send.call_args_list]
        self.assertEqual(sent[0]["type"], "error")
