from django.urls import path

from pipes.assistant.consumers import ChatbotWebsocketConsumer

websocket_urlpatterns = [
    path("ws/chatbot/", ChatbotWebsocketConsumer.as_asgi()),
]
