"""
ASGI config for pipes project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os
import django

# Settings must be configured before django.setup() and any app imports.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pipes.settings.local")
django.setup(set_prefix=False)

# App-level imports come after setup() to avoid AppRegistryNotReady errors.
from asgiref.wsgi import WsgiToAsgi  # noqa: E402
from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from django.core.handlers.wsgi import WSGIHandler  # noqa: E402

from pipes.assistant.routing import websocket_urlpatterns  # noqa: E402


# HTTP is served via the WSGI stack wrapped in WsgiToAsgi.  This keeps
# sync-only middleware (e.g. debug_toolbar) in a thread pool rather than the
# event loop, preventing SynchronousOnlyOperation on ORM calls.
application = ProtocolTypeRouter(
    {
        "http": WsgiToAsgi(WSGIHandler()),
        "websocket": AuthMiddlewareStack(
            URLRouter(websocket_urlpatterns),
        ),
    }
)
