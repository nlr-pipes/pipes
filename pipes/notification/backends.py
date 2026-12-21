"""Local-development email backend: one `.eml` file per message (ADR 0042).

Each message is written to `settings.EMAIL_FILE_PATH` as an RFC 822 file that
Outlook (or any mail client) opens directly. Nothing is printed to the terminal;
one INFO log line per message names the file, the recipients and the subject,
never the body. Not for production, where `EMAIL_BACKEND` is the SES backend.
"""
import logging
import uuid
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.utils.text import slugify

logger = logging.getLogger(__name__)

_MAX_SLUG = 60


class LocalFileEmailBackend(BaseEmailBackend):
    """Write every outgoing message to its own `.eml` file."""

    def send_messages(self, email_messages):
        messages = list(email_messages or [])
        if not messages:
            return 0
        directory = Path(settings.EMAIL_FILE_PATH)
        directory.mkdir(parents=True, exist_ok=True)
        sent = 0
        for message in messages:
            path = directory / self._file_name(message)
            path.write_bytes(message.message().as_bytes())
            logger.info(
                'Email saved to %s (to=%s, subject=%s)',
                path, ', '.join(message.to), message.subject,
            )
            sent += 1
        return sent

    @staticmethod
    def _file_name(message):
        """`<timestamp>-<subject slug>-<random>.eml`; the slug has no path characters."""
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        slug = slugify(message.subject)[:_MAX_SLUG] or 'email'
        return f'{stamp}-{slug}-{uuid.uuid4().hex[:8]}.eml'
