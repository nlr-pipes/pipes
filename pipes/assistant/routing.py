from django.urls import path

from pipes.assistant.consumer import ChatbotWebsocketConsumer

websocket_urlpatterns = [
    path("ws/chatbot/", ChatbotWebsocketConsumer.as_asgi()),
]
