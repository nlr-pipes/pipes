"""Shared "never raises" contract of every notification sender (ADR 0042 §3)."""
import functools
import logging

logger = logging.getLogger(__name__)


def fail_safe(describe):
    """Decorate a sender returning bool: any exception is logged and becomes False.

    `describe(*args, **kwargs)` builds the log description from the sender's own
    arguments; if it raises, a generic description is logged instead.
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception:
                try:
                    description = describe(*args, **kwargs)
                except Exception:
                    description = func.__name__
                logger.exception('Failed to send %s', description)
                return False
        return wrapper
    return decorator
